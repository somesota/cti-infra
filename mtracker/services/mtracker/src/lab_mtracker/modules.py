"""Load the tracker modules of the content folder (MTRACKER_MODULES_DIR, mounted read-only)."""
import os

MODULES_DIR = os.environ.get("MTRACKER_MODULES_DIR", "/modules")


def load_trackers() -> dict:
    """Return {family: module class}. Must run before mtracker.track is imported: it reads the result at import."""
    from mtracker.loader import ModuleManager

    return ModuleManager.load(MODULES_DIR)
