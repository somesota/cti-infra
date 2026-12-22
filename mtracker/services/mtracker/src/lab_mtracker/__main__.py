"""Entry point of the somesota/mtracker image: python -m lab_mtracker <mode> [arguments].

One image, several roles. The compose file gives each service one mode:
    migrate    apply the upstream SQL migrations that are missing, then exit
    web        mtracker web interface and API (upstream), modules read from MTRACKER_MODULES_DIR
    reporter   worker of the "report" queue: uploads the results of a run to MWDB
    tracker    worker of the "track" queue: the only role that runs a module, so the only one that contacts a C2
    fetch      one run of a module on a configuration read from stdin; prints the results, saves nothing
    gate       TCP forwarder to the SOCKS5 proxies of the proxy file: the tracker's only way out
    ctl        operator commands, run inside the web container by the Makefile
    lab-socks, lab-c2   local SOCKS5 proxy and fake C2 of `make lab-test`
"""
import importlib
import sys

MODES = {
    "migrate": "lab_mtracker.migrate",
    "web": "lab_mtracker.web",
    "reporter": "lab_mtracker.workers",
    "tracker": "lab_mtracker.workers",
    "fetch": "lab_mtracker.fetch",
    "gate": "lab_mtracker.gate",
    "ctl": "lab_mtracker.ctl",
    "lab-socks": "lab_mtracker.labnet",
    "lab-c2": "lab_mtracker.labnet",
}


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in MODES:
        print(f"usage: python -m lab_mtracker {{{'|'.join(MODES)}}} [arguments]", file=sys.stderr)
        return 2
    mode = sys.argv[1]
    # Imported late: gate, lab-socks and lab-c2 use the standard library only and must not need mtracker's settings.
    module = importlib.import_module(MODES[mode])
    return int(module.main(mode, sys.argv[2:]) or 0)


if __name__ == "__main__":
    sys.exit(main())
