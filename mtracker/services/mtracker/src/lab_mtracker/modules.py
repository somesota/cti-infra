"""Load the tracker modules of the content folder (MTRACKER_MODULES_DIR, mounted read-only), and find the module of a
configuration.

Upstream finds the module with the MWDB family when a configuration is registered and with the JSON field "type" when
it runs, and expects both to be the key of the module. The configurations of the MWDB stack are MACO models: their
MWDB family carries a prefix (config:VidarStealer) and they have no "type". `module_name` bridges the two.
"""
import os

MODULES_DIR = os.environ.get("MTRACKER_MODULES_DIR", "/modules")
FAMILY_PREFIX = os.environ.get("MTRACKER_FAMILY_PREFIX", "config:")


def load_trackers() -> dict:
    """Return {family: module class}. Must run before mtracker.track is imported: it reads the result at import."""
    from mtracker.loader import ModuleManager

    return ModuleManager.load(MODULES_DIR)


def module_name(family, names, prefix: str = FAMILY_PREFIX):
    """Return the key of `names` for an MWDB family or a "type" value, or None.

    The exact text wins. Otherwise the prefix is dropped and the case ignored: config:VidarStealer -> vidarstealer.
    None when no key matches, or when two keys differ only by case.
    """
    if not isinstance(family, str) or not family:
        return None
    if family in names:
        return family
    bare = family[len(prefix):] if prefix and family.startswith(prefix) else family
    matches = [name for name in names if name.casefold() == bare.casefold()]
    return matches[0] if len(matches) == 1 else None


class FamilyMap(dict):
    """{module key: value} that also answers for the MWDB families `module_name` maps to a key."""

    def __contains__(self, family) -> bool:
        return module_name(family, self.keys()) is not None

    def __missing__(self, family):
        name = module_name(family, self.keys())
        if name is None:
            raise KeyError(family)
        return self[name]
