COMPOSE := docker compose -f containers/docker-compose.yml

.PHONY: up down build migrate rls seed reset test test-boundary shell status schema-diagram help

help:  ## Show this help message
	@echo "Usage: make [target]"
	@echo ""
	@echo "Targets:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-30s\033[0m %s\n", $$1, $$2}'

up:  ## bring up docker postgres container
	$(COMPOSE) up -d postgres

down:  ## bring down docker containers
	$(COMPOSE) down

build:  ## build python container
	$(COMPOSE) build python

migrate: up  ## Run infra migration script
	$(COMPOSE) run --rm python bash infra/migrate.sh

rls: migrate  ## Run agent db rls sql command
	$(COMPOSE) exec -T postgres psql -U agenterp -d agent_erp -f /db/rls.sql

seed: rls  ## Seed fixture data the tests need (idempotent)
	$(COMPOSE) run --rm python python containers/seed.py

reset: up  ## Drop all schema and rebuild from migrations + fixtures
	$(COMPOSE) exec -T postgres psql -U agenterp -d agent_erp -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
	$(MAKE) seed

test: reset  ## Run python tests (hermetic: rebuilds a pristine database)
	$(COMPOSE) run --rm python python -m tests.test_commands
	$(COMPOSE) run --rm python python -m tests.test_rls
	$(COMPOSE) run --rm python python -m tests.test_ontology_drift

test-boundary: seed  ## Run the open-core boundary test (needs the ai/ layer)
	$(COMPOSE) run --rm python python -m tests.test_layer_boundary

shell: up  ## Enter python container with shell
	$(COMPOSE) run --rm python bash

status: up  ## Run python migration status
	$(COMPOSE) run --rm python bash infra/migrate.sh --status

schema-diagram: seed  ## (Re)generate the SchemaSpy ERD docs into docs/schema-spy/ and stage the artifact
	rm -rf docs/schema-spy
	$(COMPOSE) run --rm schemaspy
	git add docs/schema-spy
