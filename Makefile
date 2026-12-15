# Shortcuts for working on the weather service. `make help` lists them; `make -n <target>`
# prints the real commands without running them. The commands are explained in README.md.
# The whole system (Docker Compose, kind, AKS) has its own Makefile in ../hiking-platform.

SHELL := /bin/bash
.DEFAULT_GOAL := help

# ---- settings; override on the command line, e.g. make run PORT=8015 ----
PORT         := 8005
IMAGE        := hiking-weather:dev
# Local PostgreSQL container from README -> Database (user, password and DB are all "weather").
# Port 5434, so it can run next to catalog-db (5432) and profiles-db (5433).
DB_CONTAINER := weather-db
DB_URL_HOST  := postgresql+psycopg://weather:weather@host.docker.internal:5434/weather
TEST_DB_URL  := postgresql+psycopg://weather:weather@localhost:5434/weather_test

.PHONY: help
help: ## list all targets
	@# Prints "##@ Section" lines as headings and "target: ## text" lines as the list.
	@awk 'BEGIN {FS = ":.*## "} \
		/^##@/ {printf "\n%s\n", substr($$0, 5)} \
		/^[a-zA-Z0-9_-]+:.*## / {printf "  %-16s %s\n", $$1, $$2}' $(firstword $(MAKEFILE_LIST))

##@ Develop
.PHONY: install run
install: ## install dependencies exactly as in uv.lock
	uv sync
run: ## start the API with auto-reload on http://localhost:8005/docs (uses .env)
	uv run uvicorn app.main:app --reload --port $(PORT)

##@ Checks
.PHONY: check lint format test test-db
check: lint test helm-lint ## the same checks as CI: run before pushing
lint: ## ruff lint + formatting check (changes nothing)
	uv run ruff check .
	uv run ruff format --check .
format: ## format the code with ruff
	uv run ruff format .
test: ## unit tests (database tests are skipped)
	uv run pytest
# createdb fails if weather_test already exists; "|| true" ignores that.
test-db: ## all tests, including the database tests on weather_test (needs db-start)
	docker exec $(DB_CONTAINER) createdb -U weather weather_test 2>/dev/null || true
	TEST_DATABASE_URL=$(TEST_DB_URL) uv run pytest

##@ API documentation
.PHONY: openapi
openapi: ## write the OpenAPI document to openapi.json (same as /openapi.json)
	uv run python -m scripts.export_openapi openapi.json

##@ Database (local container weather-db on port 5434)
.PHONY: db-start db-stop migrate migration migrate-check psql
# "docker start" works once the container exists; the first time it fails, so we create it.
db-start: ## start weather-db (creates it the first time)
	docker start $(DB_CONTAINER) 2>/dev/null || docker run -d --name $(DB_CONTAINER) \
		-e POSTGRES_USER=weather -e POSTGRES_PASSWORD=weather -e POSTGRES_DB=weather \
		-p 5434:5432 postgres:16
db-stop: ## stop weather-db (data is kept)
	docker stop $(DB_CONTAINER)
migrate: ## apply all migrations (alembic upgrade head)
	uv run alembic upgrade head
migration: ## new migration from models.py: make migration MSG="add x"; read the file it creates!
	$(if $(MSG),,$(error Describe the change: make migration MSG="add humidity column"))
	uv run alembic revision --autogenerate -m "$(MSG)"
migrate-check: ## do the models still match the database?
	uv run alembic check
psql: ## SQL shell in the local weather database
	docker exec -it $(DB_CONTAINER) psql -U weather -d weather

##@ Docker and Helm
.PHONY: docker-build docker-run helm-lint helm-template
docker-build: ## build the image hiking-weather:dev
	docker build -t $(IMAGE) .
# Inside a container "localhost" is the container itself, so the laptop's port 5434 is
# reached through host.docker.internal.
docker-run: docker-build ## build and run the image on http://localhost:8005 against weather-db
	docker run --rm -p $(PORT):8000 -e DATABASE_URL=$(DB_URL_HOST) \
		--add-host=host.docker.internal:host-gateway $(IMAGE)
# The password is a placeholder: the chart requires one when postgresql.enabled is true.
helm-lint: ## lint the chart with the dev and the prod values (like CI)
	helm lint helm -f helm/values-dev.yaml --set postgresql.auth.password=lint
	helm lint helm -f helm/values-prod.yaml --set postgresql.auth.password=lint
helm-template: ## print the final Kubernetes YAML (ENV=dev or ENV=prod)
	helm template weather helm -f helm/values-$(or $(ENV),dev).yaml --set postgresql.auth.password=x
