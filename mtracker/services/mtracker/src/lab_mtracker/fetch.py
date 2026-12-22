"""One run of a module on one configuration, outside the web interface: no tracker, no bot, no saved state.

The configuration (JSON) is read from stdin; `make fetch` gets it from MWDB in the web container, because this
container has no route to MWDB. The results are printed and saved nowhere: use it to develop and test a module.
"""
import argparse
import json
import logging
import random
import sys

TEXT_LIMIT = 2000


def describe(node: dict, depth: int = 0) -> list[str]:
    """Lines describing a result tree (analysis_results.to_dict_recursive)."""
    pad = "  " * depth
    kind = node["object"]
    lines = []
    if kind == "config":
        lines.append(f"{pad}config ({node['config_type']}) tags={node['tags']}")
        lines.append(pad + "  " + json.dumps(node["config"], sort_keys=True)[:TEXT_LIMIT])
    elif kind == "binary":
        lines.append(f"{pad}binary {node['name']!r} {len(node['data']) * 3 // 4} bytes tags={node['tags']}")
    elif kind == "blob":
        lines.append(f"{pad}blob {node['name']!r} ({node['blob_type']}) {len(node['content'])} characters tags={node['tags']}")
        lines.extend(pad + "  | " + line for line in node["content"][:TEXT_LIMIT].splitlines())
    for child in node["children"]:
        lines.extend(describe(child, depth + (kind != "object")))
    return lines


def main(mode: str, arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="lab_mtracker fetch")
    parser.add_argument("--proxy", required=True, help="country code of a proxy of the proxy file")
    options = parser.parse_args(arguments)
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)

    from lab_mtracker.modules import load_trackers, module_name

    trackers = load_trackers()
    from mtracker import utils
    from mtracker.model import STATUS_DB, Proxy

    try:
        config = json.load(sys.stdin)
    except ValueError as error:
        print(f"error: stdin is not a JSON configuration ({error})", file=sys.stderr)
        return 2
    family = module_name(config.get("type"), trackers)
    if family is None:
        print(f"error: no module for the configuration type {config.get('type')!r} (modules: {', '.join(sorted(trackers)) or 'none'})", file=sys.stderr)
        return 1
    module_class = trackers[family]
    missing = [name for name in module_class.CRITICAL_PARAMS if name not in config]
    if missing:
        print(f"error: the configuration lacks the fields {missing} required by the module", file=sys.stderr)
        return 1
    candidates = [proxy for proxy in utils.get_proxies() if proxy["country"] == options.proxy]
    if not candidates:
        print(f"error: no proxy with the country {options.proxy!r} in the proxy file", file=sys.stderr)
        return 1
    proxy = Proxy.deserialize(random.choice(candidates))
    config.setdefault("_id", utils.config_dhash(config))
    config["type"] = family

    result = module_class(config=config, used_proxy=proxy.connection_string, state={}).execute_task()
    tree = result.results.to_dict_recursive()
    print(f"status   {STATUS_DB[result.status]}")
    print(f"state    {json.dumps(result.state, sort_keys=True)}")
    lines = describe(tree)
    print(f"results  {len(tree['children'])} at top level" + ("" if lines else " (nothing was pushed)"))
    print("\n".join(lines))
    return 0
