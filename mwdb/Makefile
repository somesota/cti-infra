# Operator commands of the MWDB + Karton stack. Run `make` for the list. Nothing here deletes data.
SHELL := /usr/bin/env bash
.DEFAULT_GOAL := help
COMPOSE := docker compose
WORKERS := $(COMPOSE) --profile reporter
# The image a service runs, read from the compose file: $(call IMAGE,karton-yara)
IMAGE = $(shell $(WORKERS) config --format json | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["services"]["$(1)"]["image"])')
SERVICES := fingerprint yara config-extractor
HARDENED := docker run --rm --read-only --user 65534:65534 --cap-drop ALL --security-opt no-new-privileges:true
TESTS = -v $(CURDIR)/services/$(1)/tests:/t:ro --entrypoint python

# Targets run in the order written, also under make -j: install depends on it.
.NOTPARALLEL:
.PHONY: help install env check build up modules reporter-key analyst-key up-workers ps logs test lint lock yara yara-check reload-modules stop

help: ## this list
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  make %-16s %s\n", $$1, $$2}'

install: env check build up yara up-workers analyst-key ps ## full setup, in order; safe to run again after a failure

env: ## create .env from the example and the secret files (never overwrites)
	@[ -f .env ] && echo "kept     .env" || { cp .env.example .env && echo "created  .env"; }
	@python3 -I scripts/generate_env.py

check: ## validate the compose file with your settings
	@$(WORKERS) config --quiet && echo "compose file valid"

build: ## build the four lab images
	$(WORKERS) build karton-fingerprint karton-yara karton-unpacker karton-config-extractor

up: ## step 1: MWDB, broker, classifier
	$(COMPOSE) up -d --wait

modules: ## create the folders the services expect in MODULES_DIR (only what is missing)
	@bash scripts/ensure-modules.sh

reporter-key: ## create the reporter's MWDB user, API key and attributes if secrets/reporter.env has no key (ARGS=--renew replaces it)
	@python3 -I scripts/reporter_key.py $(ARGS)

analyst-key: ## create a non-admin MWDB user for the analyst's tools and its API key in secrets/analyst.env (ARGS=--renew replaces it)
	@python3 -I scripts/analyst_key.py $(ARGS)

up-workers: modules reporter-key ## step 2: reporter and lab services
	$(WORKERS) up -d --wait

ps: ## state of every service
	@$(WORKERS) ps

logs: ## last lines of the lab services
	@$(WORKERS) logs --tail 30 karton-fingerprint karton-yara karton-unpacker karton-config-extractor

test: ## run the tests of the three build folders inside their images (the extraction tests need the package index)
	$(HARDENED) --network none --tmpfs /tmp $(call TESTS,fingerprint) $(call IMAGE,karton-fingerprint) -B /t/test_karton_fingerprint.py
	$(HARDENED) --network none --tmpfs /tmp $(call TESTS,yara) $(call IMAGE,karton-yara) -B /t/test_karton_yara.py
	@# The library builds module environments in /work, as the services do: network on, /work writable and executable.
	$(HARDENED) --init --memory 2g --tmpfs /tmp:size=192m,mode=1777 --tmpfs /work:size=2g,exec,uid=65534,gid=65534 \
	  -e UV_CACHE_DIR=/work/uv-cache $(call TESTS,config-extractor) $(call IMAGE,karton-config-extractor) -B /t/test_service.py

lint: ## check the services' Python code with ruff (needs uv; settings in each pyproject.toml); FIX=1 applies the fixes
	@for service in $(SERVICES); do \
	  ruff="uv run --project services/$$service --only-group dev ruff"; \
	  $$ruff check $(if $(FIX),--fix) services/$$service && $$ruff format $(if $(FIX),,--check) services/$$service || exit 1; \
	done

lock: ## resolve the dependencies of each pyproject.toml again and rewrite its uv.lock (needs uv)
	@for service in $(SERVICES); do uv lock --project services/$$service || exit 1; done

yara-check: modules ## compile the rules and check them, install nothing
	@scripts/compile-yara.sh --dry-run

yara: modules ## compile the rules, install them, restart karton-yara (rolls back if unhealthy)
	@scripts/compile-yara.sh

reload-modules: modules ## make the extractors and unpackers of MODULES_DIR live, report what loaded
	@scripts/reload-modules.sh

stop: ## stop the containers (data volumes are kept)
	$(WORKERS) stop
