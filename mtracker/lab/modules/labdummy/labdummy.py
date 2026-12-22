"""Dummy tracker module: one HTTP check-in to the fake C2 of `make lab-test`, through the proxy it is given.

It is also the smallest example of a module that follows the rules of this stack:
  - every connection goes through self.proxy_dict (the tracker has no other route anyway);
  - it stops after the first C2 that answers (BotResult.WORKING without CONTINUE);
  - it only reads what the C2 sends: it executes nothing.
"""
from typing import Any, Dict, Iterator

import requests

from mtracker.bot import CNC, BotModule, BotResult


class LabDummy(BotModule):
    # The key in trackers: the family of the configuration in MWDB, without its prefix (mtracker/README.md, 2.3).
    FAMILY = "labdummy"
    CRITICAL_PARAMS = ["c2"]

    @classmethod
    def get_cnc_servers(cls, config: Dict[str, Any], state: Dict[str, Any]) -> Iterator[CNC]:
        yield from config["c2"]

    def run(self, c2: CNC) -> BotResult:
        response = requests.get(f"{c2}/checkin", proxies=self.proxy_dict, timeout=10)
        response.raise_for_status()
        self.log.info("the C2 %s answered %d bytes", c2, len(response.content))
        self.push_blob(content=response.text, name="labdummy_command", blob_type="dyn_cfg", tags=["dynamic:labdummy"])
        self.state["runs"] = self.state.get("runs", 0) + 1
        return BotResult.WORKING
