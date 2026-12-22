"""The two workers. Upstream runs one worker for both queues; here they are separate services.

tracker   queue "track": runs a module against a C2 through a proxy. No MWDB key, no route but the gate.
          Off by default. --burst --max-jobs 1 (make run) takes one queued run and exits.
reporter  queue "report": uploads to MWDB what a run returned. Never loads a module, never contacts a C2.
"""
import argparse
import os

from redis import Redis
from rq import Worker


def name_the_module(trackers: dict) -> None:
    """Make upstream's run find the module of a configuration that has no "type" (a MACO model of the MWDB stack).

    Upstream reads static_config["type"]. Here it is set, in the worker's memory only, to the key of the module:
    from "type" when the configuration has one, else from the family the bot was registered with. The configuration
    stored by mtracker and the one in MWDB are not changed; results are attached with the stored hash.
    """
    import functools

    from mtracker import model, track

    from lab_mtracker.modules import module_name

    upstream_execute = track.execute

    @functools.wraps(upstream_execute)
    def execute(static_config, saved_state, proxy, task_id, bot_id):
        family = static_config.get("type")
        if not family:
            with model.database_connection() as database:
                bot = model.Bot.get_by_id(database.cursor(), bot_id)
            family = bot.family if bot else None
        # No module: upstream gets the family as it is, logs "No module for ..." and marks the run crashed.
        static_config = {**static_config, "type": module_name(family, trackers) or family or "unknown"}
        return upstream_execute(static_config, saved_state, proxy, task_id, bot_id)

    # rq finds the job's function by name (mtracker.track.execute) when the job starts: it gets this one.
    track.execute = execute


def main(mode: str, arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(prog=f"lab_mtracker {mode}")
    parser.add_argument("--burst", action="store_true", help="exit when the queue is empty")
    parser.add_argument("--max-jobs", type=int, default=None, help="exit after this number of jobs")
    options = parser.parse_args(arguments)

    if mode == "tracker":
        from lab_mtracker.modules import load_trackers

        name_the_module(load_trackers())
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
