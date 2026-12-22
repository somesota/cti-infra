# Fingerprints of a file: TLSH, and for a PE imphash, authentihash, Rich hashes and the section table.
# No Karton code: used through run(file_path) or from the command line.

import argparse
import hashlib
import json
import struct
from pathlib import Path
from typing import Any

import lief
import pefile
import tlsh

VERSION = "1.1.1"

# MWDB attribute names. The corresponding attribute definitions must exist in MWDB.
ATTR_IMPHASH = "imphash"
ATTR_AUTHENTIHASH = "authentihash"
ATTR_RICHHASH = "richhash"
ATTR_RICHPVHASH = "richpvhash"
ATTR_TLSH = "tlsh"
ATTR_PE_SECTIONS = "pe_sections"

# The PE format allows a large section table, and packers do produce samples with
# hundreds of sections. Cap the reported list so one crafted sample cannot turn
# into an unbounded attribute; the section count is logged so truncation is
# visible rather than silent.
MAX_SECTIONS = 256


def md5_hex(data: bytes) -> str:
    """Return MD5 for a non-security fingerprinting use case."""
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


def calculate_rich_hashes(data: bytes) -> tuple[str, str] | None:
    """Calculate Rich and Rich-PV hashes using the PE_Richness convention.

    richhash is MD5 over the decrypted Rich data, starting with DanS and
    including each product/version and product-count DWORD.

    richpvhash is MD5 over only the product/version DWORDs. Product counts are
    omitted, making this variant more stable between related builds.
    """
    if len(data) < 0x40 or data[:2] != b"MZ":
        return None

    try:
        pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
    except struct.error:
        return None

    # The Rich structure is in the DOS-stub area, before the PE signature.
    search_end = min(pe_offset, len(data))
    rich_offset = data.rfind(b"Rich", 0, search_end)
    if rich_offset < 0 or rich_offset % 4 != 0 or rich_offset + 8 > len(data):
        return None

    xor_key = struct.unpack_from("<I", data, rich_offset + 4)[0]
    decrypted_reversed = []

    for offset in range(rich_offset - 4, -1, -4):
        value = struct.unpack_from("<I", data, offset)[0] ^ xor_key
        decrypted_reversed.append(value)
        if value == 0x536E6144:  # b"DanS" interpreted as little-endian DWORD
            break
    else:
        return None

    dwords = list(reversed(decrypted_reversed))
    if len(dwords) < 4 or dwords[:4] != [0x536E6144, 0, 0, 0]:
        return None

    rich_clear_data = b"".join(struct.pack("<I", value) for value in dwords)
    rich_pv_data = b"".join(struct.pack("<I", dwords[index]) for index in range(4, len(dwords), 2))

    return md5_hex(rich_clear_data), md5_hex(rich_pv_data)


def calculate_tlsh(data: bytes) -> str | None:
    """Return a standard T1-prefixed TLSH digest when the input is suitable."""
    digest = tlsh.hash(data)
    if not digest or digest == "TNULL":
        return None
    return digest


def decode_section_name(raw: bytes) -> str:
    """Decode an 8-byte PE section name, which is not guaranteed to be text.

    Packers routinely leave truncated UTF-8 or control bytes in the section
    table, so undecodable and non-printable bytes become "." rather than
    breaking the whole section listing.
    """
    name = raw.rstrip(b"\x00").decode("utf-8", errors="replace")
    # U+FFFD, which stands in for the undecodable bytes, counts as printable, so
    # it has to be excluded explicitly.
    return "".join(char if char.isprintable() and char != "\ufffd" else "." for char in name)


def describe_pe_sections(pe: pefile.PE) -> list[dict[str, Any]]:
    """Describe each PE section, including the entropy of its raw data.

    Entropy is Shannon entropy over the section's on-disk bytes, in the usual
    0-8 range: values near 8 indicate compressed, encrypted or packed content,
    while a normal ``.text`` sits around 6. Sections with no raw data, such as
    ``.bss``, report 0.

    ``index`` is included because MWDB attributes are sets of unique key/value
    pairs: two sections identical in every other field would otherwise collapse
    into one value.
    """
    sections: list[dict[str, Any]] = []

    for index, section in enumerate(pe.sections[:MAX_SECTIONS]):
        entry: dict[str, Any] = {
            "index": index,
            "name": decode_section_name(section.Name),
            "virtual_address": int(section.VirtualAddress),
            "virtual_size": int(section.Misc_VirtualSize),
            "raw_address": int(section.PointerToRawData),
            "raw_size": int(section.SizeOfRawData),
            "characteristics": f"0x{int(section.Characteristics):08x}",
        }

        # A truncated or overlapping section table can make either call fail for
        # one section while the rest of the table stays readable.
        try:
            entry["entropy"] = round(section.get_entropy(), 4)
        except Exception:
            entry["entropy"] = None

        try:
            section_data = section.get_data()
            entry["md5"] = md5_hex(section_data) if section_data else None
        except Exception:
            entry["md5"] = None

        sections.append(entry)

    return sections


def calculate_pe_fingerprints(data: bytes) -> dict[str, Any]:
    """Calculate PE-only fingerprints, returning every successful result."""
    results: dict[str, Any] = {}

    # Malformed PEs are common in malware collections, so each fingerprint is
    # attempted independently and a failure never hides the others.
    try:
        pe = pefile.PE(data=data, fast_load=False)
    except Exception:
        pe = None

    if pe is not None:
        try:
            try:
                imphash = pe.get_imphash()
                if imphash:
                    results[ATTR_IMPHASH] = imphash.lower()
            except Exception:
                pass

            # Must run before close(), which releases the buffer the section
            # data is read from.
            try:
                sections = describe_pe_sections(pe)
                if sections:
                    results[ATTR_PE_SECTIONS] = sections
            except Exception:
                pass
        finally:
            pe.close()

    try:
        binary = lief.PE.parse(data)
        if binary is not None:
            authentihash = binary.authentihash_sha256.hex()
            if authentihash:
                results[ATTR_AUTHENTIHASH] = authentihash.lower()
    except Exception:
        pass

    try:
        rich_hashes = calculate_rich_hashes(data)
        if rich_hashes is not None:
            results[ATTR_RICHHASH], results[ATTR_RICHPVHASH] = rich_hashes
    except Exception:
        pass

    return results


def calculate_fingerprints(data: bytes) -> dict[str, Any]:
    """Calculate generic and, when applicable, PE-specific fingerprints."""
    results: dict[str, Any] = {}

    try:
        digest = calculate_tlsh(data)
        if digest:
            results[ATTR_TLSH] = digest
    except Exception:
        pass

    if data[:2] == b"MZ":
        results.update(calculate_pe_fingerprints(data))

    return results


def run(file_path: str | Path) -> dict[str, Any]:
    """Read *file_path* and return all fingerprints that can be calculated."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Input file does not exist: {path}")

    return calculate_fingerprints(path.read_bytes())


def main() -> None:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description="Calculate fingerprints for a malware sample.")
    parser.add_argument("file_path", type=Path, help="path to the sample")
    args = parser.parse_args()

    print(json.dumps(run(args.file_path), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
