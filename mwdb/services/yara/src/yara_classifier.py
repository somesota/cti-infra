# YARA rule tool: downloads rules from Malpedia, compiles a rules folder into one file, scans files with it.
# Used as a library (YaraManager) and from the command line.
import argparse
import csv
import hashlib
import json
import logging
import time
from collections import Counter
from configparser import ConfigParser, ExtendedInterpolation
from pathlib import Path

import requests
import yara

PROCESSING_NAME = Path(__file__).stem
VERSION = 1
DESCRIPTION = "Yara Classifier"

CONFIG_PATH = Path(__file__).resolve().parent / "config.ini"
RULE_SUFFIXES = (".yar", ".yara", ".txt")
DEFAULT_TLP_FILTER = ("tlp_white", "tlp_green", "tlp_amber")
MALPEDIA_DELAY_SECONDS = 1  # the API allows 60 requests per minute
MALPEDIA_RATE_LIMIT_DELAY_SECONDS = 3600
MALPEDIA_TIMEOUT_SECONDS = 60


def get_processing_name() -> str:
    return PROCESSING_NAME


def get_version() -> int:
    return VERSION


def malpedia_settings() -> tuple[str, dict[str, str]]:
    """The API URL and the request headers, from the [malpedia] section of config.ini next to this file."""
    if not CONFIG_PATH.is_file():
        raise FileNotFoundError(f"config file {CONFIG_PATH} does not exist")
    config = ConfigParser(interpolation=ExtendedInterpolation())
    config.read(CONFIG_PATH)
    section = config["malpedia"]
    return section["malpedia_api"], {"Authorization": f"apitoken {section['malpedia_token']}"}


def sha256_of(path: Path) -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


class YaraManager:
    def download_malpedia_rules(
        self,
        categories: list[str],
        tlp_filter: tuple[str, ...] = DEFAULT_TLP_FILTER,
        exclude_auto_generated_rules: bool = True,
        download_directory: str = "",
    ) -> None:
        """Write the rule files of every Malpedia family whose identifier starts with one of the categories."""
        directory = Path(download_directory)
        if not directory.is_dir():
            raise NotADirectoryError(f"The provided path is missing or is not a directory: '{directory.absolute()}'")
        base_url, headers = malpedia_settings()

        def get(url: str) -> requests.Response:
            while True:
                response = requests.get(url, headers=headers, timeout=MALPEDIA_TIMEOUT_SECONDS)
                if response.status_code != 429:
                    return response
                logging.warning("Rate limited (429) on %s, waiting %d s", url, MALPEDIA_RATE_LIMIT_DELAY_SECONDS)
                time.sleep(MALPEDIA_RATE_LIMIT_DELAY_SECONDS)

        families = get(f"{base_url}/get/families")
        families.raise_for_status()
        for family_id in families.json():
            if not family_id.startswith(tuple(categories)):
                continue
            logging.info("Downloading %s rules", family_id)
            try:
                response = get(f"{base_url}/get/yara/{family_id}")
                rules_by_tlp = response.json() if response.status_code == 200 else {}
            except requests.exceptions.RequestException as error:
                logging.error("Request error: %s", error)
                continue
            for tlp_level, files in (rules_by_tlp or {}).items():
                if tlp_level not in tlp_filter:
                    continue
                for file_name, file_content in files.items():
                    if exclude_auto_generated_rules and "_auto" in file_name:
                        continue
                    (directory / file_name).write_text(file_content)
            time.sleep(MALPEDIA_DELAY_SECONDS)

    @staticmethod
    def load_excluded_files(exclude_file_path: str, yara_root_directory: str) -> set[str]:
        """Rule files to leave out: one path relative to the rules folder per line, '#' starts a comment."""
        if not exclude_file_path or not Path(exclude_file_path).is_file():
            return set()
        excluded = set()
        for line in Path(exclude_file_path).read_text(encoding="utf-8").splitlines():
            entry = line.split("#", 1)[0].strip()
            if entry:
                excluded.add(str(Path(yara_root_directory) / entry))
        return excluded

    def compiler(self, yara_root_directory: str, compiled_path: str, exclude_file_path: str = "") -> str:
        """Compile every rule file under the folder into one file. The namespace of a rule file is its relative path.

        A file that does not compile is logged and skipped. The exclusion list defaults to excluded-rules.txt next to
        the output file.
        """
        base = Path(yara_root_directory)
        if not base.is_dir():
            raise NotADirectoryError(f"The provided path is missing or is not a directory: {yara_root_directory}")
        if not exclude_file_path:
            exclude_file_path = str(Path(compiled_path).parent / "excluded-rules.txt")
        excluded_files = self.load_excluded_files(exclude_file_path, yara_root_directory)

        rule_files = {}
        for file_path in base.rglob("*"):
            if file_path.suffix not in RULE_SUFFIXES:
                continue
            relative = file_path.relative_to(base)
            if str(file_path) in excluded_files:
                logging.info("Excluded by list: %s", file_path)
                print(f"Excluded by list: {relative}")
                continue
            try:
                yara.compile(filepath=str(file_path), includes=True)
            except yara.SyntaxError as error:
                logging.warning("Skipping broken file %s: %s", file_path.name, error)
                continue
            rule_files[str(relative.with_suffix("")).replace("/", "_")] = str(file_path)

        yara.compile(filepaths=rule_files, includes=True).save(compiled_path)
        return compiled_path

    def scanner(self, yara_file_path: str = "compiled.yarc", sample_path: str = "") -> list:
        """The matches of one file. A scan error is logged and gives no match; an unloadable rules file raises."""
        rules = yara.load(yara_file_path)
        try:
            return rules.match(str(sample_path))
        except Exception as error:
            logging.error("YaraManager scanner error %s", error)
            return []

    def scan_samples_directory(
        self, yara_file_path: str = "compiled.yarc", samples_dir: str = "", limit: int = 0
    ) -> list[dict]:
        """One entry per match for the files under the folder; limit is the number of files to scan, 0 for all."""
        rules = yara.load(yara_file_path)
        match_list = []
        scanned = 0
        for file_path in Path(samples_dir).rglob("*"):
            if not file_path.is_file():
                continue
            if limit and scanned >= limit:
                break
            scanned += 1
            try:
                matches = rules.match(str(file_path))
                file_hash = sha256_of(file_path) if matches else ""
            except Exception as error:
                logging.error("%s: %s", file_path, error)
                continue
            for match in matches:
                match_list.append(
                    {
                        "file_path": str(file_path),
                        "file_hash": file_hash,
                        "rule": match.rule,
                        "namespace": match.namespace,
                    }
                )
        return match_list

    def statistics(self, match_list: list[dict], output_csv_path: str = "yara_matches_stats.csv") -> None:
        """Write a CSV summary of a match list: totals, then match counts per rule and per namespace."""
        if not match_list:
            logging.warning("The match list is empty. No statistics to calculate.")
            return
        unique_files_count = len({match.get("file_hash") for match in match_list})
        rule_counts = Counter(match.get("rule") for match in match_list)
        namespace_counts = Counter(match.get("namespace") or "default" for match in match_list)

        try:
            with open(output_csv_path, mode="w", newline="", encoding="utf-8") as csv_file:
                writer = csv.writer(csv_file)
                writer.writerow(["=== GLOBAL OVERVIEW ==="])
                writer.writerow(["Metric", "Value"])
                writer.writerow(["Total Rule Matches Triggered", len(match_list)])
                writer.writerow(["Unique Affected Files (by Hash)", unique_files_count])
                for title, label, counts in (
                    ("=== TOP TRIGGERED RULES ===", "YARA Rule Name", rule_counts),
                    ("=== NAMESPACE DISTRIBUTION ===", "Namespace", namespace_counts),
                ):
                    writer.writerow([])
                    writer.writerow([title])
                    writer.writerow([label, "Match Count", "Percentage of Total Matches"])
                    for name, count in counts.most_common():
                        writer.writerow([name, count, f"{count / unique_files_count * 100:.2f}%"])
            logging.info("Statistics saved to: %s", Path(output_csv_path).absolute())
        except OSError as error:
            logging.error("Failed to write CSV file due to an I/O error: %s", error)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Rules Engine CLI")
    subparsers = parser.add_subparsers(dest="command", required=True, help="Available commands")

    malpedia = subparsers.add_parser("malpedia", help="Download Rules from Malpedia")
    malpedia.add_argument(
        "--families",
        type=lambda value: value.split(","),
        default=["win", "elf"],
        help="Malpedia categories comma separated. Default: win,elf",
    )
    malpedia.add_argument(
        "--exclude-auto",
        action="store_true",
        help="Exclude Malpedia autogenerated rules (default: include them)",
    )
    malpedia.add_argument("--download-dir", required=True, help="Download Directory")

    compiler = subparsers.add_parser("compiler", help="Compile rule files")
    compiler.add_argument("--rules-dir", required=True, help="Rules root folder")
    compiler.add_argument("--output-path", required=True, help="Compiled file destination path")
    compiler.add_argument(
        "--exclude-file",
        default="",
        help="Text file of rule files to leave out (paths relative to --rules-dir, one per line, '#' comments). "
        "Default: excluded-rules.txt in the output folder, if present",
    )

    scanner = subparsers.add_parser("scanner", help="Scan directories with Yara compiled file")
    scanner.add_argument("--yara", required=True, help="Compiled Yara file")
    scanner.add_argument("--target", required=True, help="Can be a single file or a directory")
    scanner.add_argument("--limit", type=int, default=0, help="Number of samples to process (0 for unlimited)")
    scanner.add_argument("--save", default="", help="Save scanner result to a json file")
    return parser.parse_args()


def main() -> None:
    args = parse_arguments()
    logging.basicConfig(
        filename="yara_classifier.log",
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    manager = YaraManager()

    if args.command == "malpedia":
        manager.download_malpedia_rules(
            categories=args.families,
            exclude_auto_generated_rules=args.exclude_auto,
            download_directory=args.download_dir,
        )
    elif args.command == "compiler":
        manager.compiler(args.rules_dir, args.output_path, args.exclude_file)
    elif args.command == "scanner":
        target = Path(args.target)
        if target.is_file():
            matches = manager.scanner(yara_file_path=args.yara, sample_path=args.target)
            results = [{"rule": match.rule, "namespace": match.namespace} for match in matches]
            print(results)
        elif target.is_dir():
            results = manager.scan_samples_directory(
                yara_file_path=args.yara, samples_dir=args.target, limit=args.limit
            )
        else:
            raise SystemExit(f"target not found: {target}")
        if args.save:
            with open(args.save, "w", encoding="utf-8") as json_file:
                json.dump(results, json_file, indent=4, ensure_ascii=False)


if __name__ == "__main__":
    main()
