# Operator commands of the mtracker stack. Run `make` for the list. Nothing here deletes data.
# No target contacts a C2 except `run`, `fetch` and, while armed, the runs queued from the web interface.
SHELL := /usr/bin/env bash
.DEFAULT_GOAL := help
COMPOSE := docker compose
# The tracker worker is in the profile "armed": only the targets below that name it start it.
ARMED := $(COMPOSE) --profile armed
CTL := $(COMPOSE) exec -T mtracker-web python -m lab_mtracker ctl
ONE_RUN := $(COMPOSE) run --rm --no-deps -T mtracker-tracker
HARDENED := docker run --rm --read-only --user 65534:65534 --cap-drop ALL --security-opt no-new-privileges:true
IMAGE = $(shell $(COMPOSE) config --format json | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["services"]["mtracker-web"]["image"])')

# Targets run in the order written, also under make -j: install depends on it.
.NOTPARALLEL:
.PHONY: help install env check build modules up reload-modules proxies track bots run fetch arm disarm ps logs test lab-test stop

help: ## this list
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  make %-16s %s\n", $$1, $$2}'

install: env check build up ps ## full setup, in order; safe to run again after a failure

env: ## create .env from the example and the secret files (never overwrites)
	@[ -f .env ] && echo "kept     .env" || { cp .env.example .env && echo "created  .env"; }
	@python3 -I scripts/generate_env.py

check: ## validate the compose file with your settings; report a missing MWDB network, key or proxy
	@bash scripts/check.sh

build: ## build the image (upstream mtracker at its pinned commit, the lab entry point, module-requirements.txt)
	$(COMPOSE) build mtracker-web

modules: ## create the content folder and its empty module list (only what is missing)
	@bash scripts/ensure-modules.sh

up: modules ## start the web interface, the reporter and the gate; the tracker stays off
	$(COMPOSE) up -d --wait
	@$(CTL) proxies

reload-modules: modules ## make the modules of MODULES_DIR live (restarts the web interface and an armed tracker), list them
	@$(COMPOSE) up -d --wait --force-recreate --no-deps mtracker-web
	@[ -z "$$($(ARMED) ps -q mtracker-tracker)" ] || $(ARMED) up -d --wait --force-recreate --no-deps mtracker-tracker
	@$(CTL) modules

proxies: ## apply secrets/proxies.env: restart the gate, load its list into mtracker, print the proxies
	@$(COMPOSE) up -d --wait --force-recreate --no-deps mtracker-gate
	@$(CTL) proxies

track: ## register a configuration of MWDB, contacts nothing: make track CONFIG=<config hash>
	@test -n "$(CONFIG)" || { echo "usage: make track CONFIG=<hash of a configuration in MWDB>" >&2; exit 2; }
	@$(CTL) track $(CONFIG)

bots: ## list the bots (one per registered configuration and proxy country)
	@$(CTL) bots

run: ## ONE run of one bot against its C2, then the worker exits: make run BOT=<bot>
	@test -n "$(BOT)" || { echo "usage: make run BOT=<bot number>   (make bots lists them)" >&2; exit 2; }
	@$(CTL) drop
	@$(CTL) enqueue $(BOT)
	@$(ONE_RUN) tracker --burst --max-jobs 1
	@$(CTL) result $(BOT)

fetch: ## ONE run of a module on a configuration of MWDB, prints the results, saves nothing: make fetch CONFIG=<hash> PROXY=<cc>
	@test -n "$(CONFIG)" -a -n "$(PROXY)" || { echo "usage: make fetch CONFIG=<config hash> PROXY=<country of a proxy>" >&2; exit 2; }
	@config=$$($(CTL) config $(CONFIG)) && printf '%s' "$$config" | $(ONE_RUN) fetch --proxy $(PROXY)

arm: ## start the tracker worker: runs queued from the web interface execute, until make disarm
	@$(CTL) drop
	@$(ARMED) up -d --wait --no-deps mtracker-tracker
	@echo "ARMED    a run queued in the web interface (rerun) now contacts its C2. make disarm stops it."

disarm: ## stop the tracker worker and remove the runs that wait (a run in progress is cut after 10 s)
	@$(ARMED) rm --stop --force mtracker-tracker
	@$(CTL) drop
	@echo "disarmed no run can start"

ps: ## state of every service, and whether the tracker is armed
	@$(ARMED) ps
	@[ -n "$$($(ARMED) ps -q mtracker-tracker)" ] && echo "tracker  ARMED (make disarm stops it)" || echo "tracker  off: no run can start"

logs: ## last lines of the web interface, the reporter, the gate and the tracker
	@$(ARMED) logs --tail 30 mtracker-web mtracker-reporter mtracker-gate mtracker-tracker

test: ## run the tests of the image inside it, without network
	$(HARDENED) --network none --tmpfs /tmp -v $(CURDIR)/services/mtracker/tests:/t:ro --entrypoint python $(call IMAGE) -B /t/test_lab_mtracker.py

lab-test: env ## prove the chain tracker -> gate -> proxy -> C2 and the tracker's confinement with a local fake C2 (no MWDB needed)
	@bash scripts/lab-test.sh

stop: ## stop the containers, the tracker included (data volumes are kept)
	$(ARMED) stop
