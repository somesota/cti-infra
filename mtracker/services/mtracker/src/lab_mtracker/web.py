"""mtracker web interface, started without a worker.

Upstream asks a worker for the list of modules at start and waits for the answer, so the web interface cannot start
while no worker runs. Here the worker that contacts C2 servers is off by default, so the list is read from the
content folder directly. Importing a module runs its top-level code only: no module method is called here.
The list is read once: restart the service after a module change (`make reload-modules`).
"""
import logging

from lab_mtracker.modules import FamilyMap, load_trackers


def main(mode: str, arguments: list[str]) -> int:
    logging.basicConfig(level=logging.INFO)
    trackers = load_trackers()

    from mtracker import model, server

    # FamilyMap: upstream looks a configuration's MWDB family up here when it is registered (config:VidarStealer).
    server.AVAILABLE_MODULES = FamilyMap(
        (family, model.TrackerModule(family=family, critical_params=tracker.CRITICAL_PARAMS, proxy_whitelist=tracker.PROXY_WHITELIST))
        for family, tracker in trackers.items()
    )
    logging.info("modules: %s", ", ".join(sorted(server.AVAILABLE_MODULES)) or "none")
    server.app.run(host="0.0.0.0", port=5000, debug=False)
    return 0
