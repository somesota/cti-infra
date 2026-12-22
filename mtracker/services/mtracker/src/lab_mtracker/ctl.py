"""Operator commands. The Makefile runs them inside the web container: docker compose exec mtracker-web ... ctl <command>.

    modules           the families of the content folder and the fields each module requires
    proxies           load the gate's proxy list into mtracker, print the proxies (never a password)
    config HASH       print the configuration HASH of MWDB as JSON, with its module as "type" (input of `fetch`)
    track HASH        check the configuration HASH of MWDB, then register it: one tracker, one bot per proxy country
    bots              list the bots
    enqueue BOT       queue one run of the bot BOT (nothing runs until a tracker worker takes it)
    drop              remove every queued run that has not started
    result BOT        wait for the end of the bot's run, print its state, its log and its results

Nothing here contacts a C2: only the tracker worker does.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

WEB = "http://127.0.0.1:5000"


def call(method: str, path: str, body=None):
    """Return (status, decoded JSON or None)."""
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    request = urllib.request.Request(WEB + path, method=method, data=data, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read()
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, None


def fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 1


def load_families() -> dict:
    from lab_mtracker.modules import load_trackers

    return load_trackers()


def mwdb_config(config_hash: str):
    """Return the MWDB configuration object, or None when MWDB has none the key can read. Exits when MWDB refuses."""
    from mtracker import utils

    try:
        return utils.get_mwdb().query_config(hash=config_hash, raise_not_found=False)
    except Exception as error:  # mwdblib and requests errors: no key, wrong key, MWDB not reachable
        sys.exit(f"error: MWDB did not answer the request ({type(error).__name__}: {error}). "
                 "Check the key of secrets/mwdb.env and that the MWDB stack runs (make check).")


def check_config(config, families: dict) -> list[str]:
    """Reasons why mtracker could not run this MWDB configuration. Empty list: it can."""
    from lab_mtracker.modules import module_name

    problems = []
    content = config.config_dict
    module = module_name(config.family, families)
    if config.type != "static":
        problems.append(f"its MWDB type is {config.type!r}: mtracker only tracks 'static' configurations")
    if module is None:
        problems.append(f"no module for its family {config.family!r} (modules: {', '.join(sorted(families)) or 'none'}); "
                        "a module matches a family without its prefix, case ignored")
    elif content.get("type") and module_name(content["type"], families) != module:
        problems.append(f"its JSON field \"type\" is {content['type']!r}, its MWDB family is {config.family!r}: "
                        f"the worker would not run the module {module!r}")
    else:
        missing = [name for name in families[module].CRITICAL_PARAMS if name not in content]
        if missing:
            problems.append(f"it lacks the fields {missing} required by the module")
    return problems


def command_modules(options) -> int:
    families = load_families()
    for family in sorted(families):
        module = families[family]
        countries = "all" if module.PROXY_WHITELIST is None else ",".join(module.PROXY_WHITELIST)
        print(f"{family:24} requires {module.CRITICAL_PARAMS or 'no field'}; proxy countries: {countries}")
    print(f"{len(families)} module(s)")
    return 0


def command_proxies(options) -> int:
    status, changes = call("POST", "/api/proxies/update")
    if status != 200:
        return fail(f"mtracker could not read the gate's proxy list (HTTP {status}): is the gate running?")
    status, proxies = call("GET", "/api/proxies/")
    for proxy in proxies or []:
        print(f"{proxy['country']}  {proxy['host']}:{proxy['port']}")
    print(f"{len(proxies or [])} proxy(ies); added {len(changes['added'])}, removed {len(changes['deleted'])}")
    return 0


def command_config(options) -> int:
    config = mwdb_config(options.hash)
    if config is None:
        return fail(f"MWDB has no configuration {options.hash} that this key can read")
    from lab_mtracker.modules import module_name

    families = load_families()
    for problem in check_config(config, families):
        print(f"warning: {problem}", file=sys.stderr)
    # What a bot of this configuration would get: its MWDB hash, and the module to run when it names none.
    content = {**config.config_dict, "_id": options.hash}
    content.setdefault("type", module_name(config.family, families) or config.family)
    json.dump(content, sys.stdout)
    return 0


def command_track(options) -> int:
    config = mwdb_config(options.hash)
    if config is None:
        return fail(f"MWDB has no configuration {options.hash} that this key can read")
    from lab_mtracker.modules import module_name

    families = load_families()
    problems = check_config(config, families)
    if problems:
        print(f"configuration {options.hash} was not registered:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    status, answer = call("POST", f"/track/{options.hash}")
    if status != 200 or not isinstance(answer, dict) or "trackerId" not in answer:
        reason = answer.get("error") if isinstance(answer, dict) else answer
        return fail(f"mtracker refused the configuration (HTTP {status}): {reason}")
    status, bots = call("GET", f"/api/trackers/{answer['trackerId']}/bots")
    print(f"tracker {answer['trackerId']} ({'new' if answer['new'] else 'already registered'}), family {config.family}, "
          f"module {module_name(config.family, families)}")
    for bot in bots or []:
        print(f"  bot {bot['botId']}  proxy country {bot['proxyCountry']}")
    print("nothing has run: start one run with `make run BOT=<bot>`")
    return 0


def command_bots(options) -> int:
    status, bots = call("GET", "/api/bots/?count=500")
    if status != 200:
        return fail(f"the web interface answered HTTP {status}")
    print(f"{'bot':>5}  {'tracker':>7}  {'family':20}  country  status")
    for bot in bots:
        print(f"{bot['botId']:>5}  {bot['trackerId']:>7}  {bot['family']:20}  {bot['proxyCountry']:7}  {bot['status']}")
    return 0


def command_enqueue(options) -> int:
    status, bot = call("GET", f"/api/bots/{options.bot}")
    if status != 200:
        return fail(f"no bot {options.bot}: `make bots` lists them")
    status, _ = call("POST", f"/api/bots/{options.bot}", {"action": "rerun"})
    if status != 200:
        return fail(f"the run of bot {options.bot} could not be queued (HTTP {status})")
    print(f"queued   one run of bot {options.bot} ({bot['name']})")
    return 0


def command_drop(options) -> int:
    from redis import Redis
    from rq import Queue
    from rq.job import Job

    from mtracker import model

    connection = Redis(host=os.environ.get("REDIS_HOST", "localhost"), port=int(os.environ.get("REDIS_PORT", "6379")))
    queue = Queue("track", connection=connection)
    dropped = 0
    for job_id in queue.job_ids:
        try:
            job = Job.fetch(job_id, connection=connection)
        except Exception:  # the job data is gone: the queue entry is removed below
            continue
        bot_id, task_id = job.kwargs.get("bot_id"), job.kwargs.get("task_id")
        if bot_id is not None and task_id is not None:
            # The web interface marked them "in progress" when it queued the run: undo it.
            with model.database_connection() as database:
                cursor = database.cursor()
                model.Task.update_after_run(cursor, task_id, model.Status.ARCHIVED)
                model.Bot.set_statuses(cur=cursor, bot_ids=[bot_id], status=model.Status.NEW)
            with model.Task.get_log_path(task_id).open("a") as handle:
                handle.write("Dropped from the queue before it started: no C2 was contacted.\n")
        job.delete(delete_dependents=True)
        dropped += 1
    queue.empty()
    print(f"dropped  {dropped} queued run(s)")
    return 0


def command_result(options) -> int:
    # The API gives the status as text: crashed, inprogress, working, failing, new, archived.
    deadline = time.monotonic() + options.timeout
    while True:
        status, bot = call("GET", f"/api/bots/{options.bot}")
        if status != 200:
            return fail(f"no bot {options.bot}")
        running = bot["status"] == "inprogress"
        if not running or time.monotonic() > deadline:
            break
        time.sleep(1)
    _, log = call("GET", f"/api/bots/{options.bot}/log")
    _, results = call("GET", f"/api/bots/{options.bot}/results?count=50")
    print(f"bot {options.bot} ({bot['name']}): {bot['status']}")
    if running:
        print(f"still marked in progress after {options.timeout} s: the run or the upload to MWDB did not finish")
    if bot.get("lastError"):
        print(f"last error: {bot['lastError'].strip()}")
    print("--- log of the last run")
    print((log or {}).get("data", "").rstrip())
    print(f"--- results in MWDB ({len(results or [])}, newest first)")
    for result in results or []:
        print(f"{result['uploadTime'][:19]}  {result['resultType']:6}  {result['sha256']}  {result['name']}")
    return 0 if bot["status"] in ("working", "archived") else 1


def main(mode: str, arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="lab_mtracker ctl", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("modules", "proxies", "bots", "drop"):
        commands.add_parser(name)
    for name in ("config", "track"):
        commands.add_parser(name).add_argument("hash", type=hash_argument)
    commands.add_parser("enqueue").add_argument("bot", type=int)
    result = commands.add_parser("result")
    result.add_argument("bot", type=int)
    result.add_argument("--timeout", type=int, default=120, help="seconds to wait for the end of the run")
    options = parser.parse_args(arguments)
    return globals()["command_" + options.command](options)


def hash_argument(value: str) -> str:
    value = value.strip().lower()
    if len(value) != 64 or any(character not in "0123456789abcdef" for character in value):
        raise argparse.ArgumentTypeError("a configuration hash is 64 hexadecimal characters")
    return value
