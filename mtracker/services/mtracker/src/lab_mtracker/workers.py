"""The two workers. Upstream runs one worker for both queues; here they are separate services.

tracker   queue "track": runs a module against a C2 through a proxy. No MWDB key, no route but the gate.
          Off by default. --burst --max-jobs 1 (make run) takes one queued run and exits.
reporter  queue "report": uploads to MWDB what a run returned. Never loads a module, never contacts a C2.
"""
import argparse
import os

from redis import Redis
from rq import Worker


def main(mode: str, arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(prog=f"lab_mtracker {mode}")
    parser.add_argument("--burst", action="store_true", help="exit when the queue is empty")
    parser.add_argument("--max-jobs", type=int, default=None, help="exit after this number of jobs")
    options = parser.parse_args(arguments)

    if mode == "tracker":
        from lab_mtracker.modules import load_trackers

        load_trackers()
    from mtracker import error_handler

    connection = Redis(host=os.environ.get("REDIS_HOST", "localhost"), port=int(os.environ.get("REDIS_PORT", "6379")))
    worker = Worker(
        ["track" if mode == "tracker" else "report"],
        connection=connection,
        exception_handlers=[error_handler.report_crashed],
        log_job_description=False,
    )
    worker.work(burst=options.burst, max_jobs=options.max_jobs)
    return 0
