# Operator commands of the OpenCTI stack. Run `make` for the list. Nothing here deletes a volume.
SHELL := /usr/bin/env bash
.DEFAULT_GOAL := help
# Secrets first, settings second: a setting in .env wins over the same name in the secrets file.
COMPOSE := docker compose --env-file secrets/opencti.env --env-file .env

# Targets run in the order written, also under make -j: install depends on it.
.NOTPARALLEL:
.PHONY: help install env check up analyst-key ps logs queues counts attack stop

help: ## this list
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  make %-16s %s\n", $$1, $$2}'

install: env check up analyst-key ps ## full setup, in order; safe to run again after a failure

env: ## create .env from the example and the secrets file (never overwrites)
	@[ -f .env ] && echo "kept     .env" || { cp .env.example .env && echo "created  .env"; }
	@python3 -I scripts/generate_env.py

check: ## host prerequisites, then validate the compose file with your settings
	@map=$$(cat /proc/sys/vm/max_map_count); [ "$$map" -ge 262144 ] && echo "vm.max_map_count $$map ok" \
	  || { echo "vm.max_map_count is $$map, Elasticsearch needs 262144: sudo sysctl -w vm.max_map_count=262144" >&2; exit 1; }
	@$(COMPOSE) config --quiet && echo "compose file valid"

up: ## start everything and wait until healthy (first start: several minutes)
	$(COMPOSE) up -d --wait --wait-timeout 400

analyst-key: ## create a read-only OpenCTI account for the analyst's tools and its API token in secrets/analyst.env (ARGS=--renew replaces it)
	@python3 -I scripts/analyst_key.py $(ARGS)

ps: ## state of every service
	@$(COMPOSE) ps

logs: ## last lines of the platform, the worker and the connectors
	@$(COMPOSE) logs --tail 30 opencti-platform opencti-worker connector-mitre connector-import-file-stix

queues: ## messages waiting in RabbitMQ (an import is finished when they are at 0)
	@$(COMPOSE) exec -T opencti-rabbitmq rabbitmqctl list_queues name consumers messages -q

counts: ## number of objects per type in the knowledge base (read from Elasticsearch, no token)
	@$(COMPOSE) exec -T opencti-elasticsearch curl -s -XPOST -H 'Content-Type: application/json' \
	  'localhost:9200/opencti_stix_domain_objects*/_search?size=0' \
	  -d '{"aggs":{"t":{"terms":{"field":"entity_type.keyword","size":30}}}}' \
	  | python3 -I -c 'import json,sys; [print(str(b["doc_count"]).rjust(7), b["key"]) for b in json.load(sys.stdin)["aggregations"]["t"]["buckets"]]'

attack: ## apply MITRE_ATTACK_VERSION from .env (recreates the MITRE connector)
	$(COMPOSE) up -d connector-mitre

stop: ## stop the containers (data volumes are kept)
	$(COMPOSE) stop
