.PHONY: help up-backend up-frontend up-db up-all down e2e-local-all e2e-release

PLAYWRIGHT_INSTALL_ARGS ?= chromium

help:
	@echo "make up-all          Build and start the full stack"
	@echo "make up-backend      Build and start the API and database"
	@echo "make up-frontend     Build and start the frontend"
	@echo "make up-db           Start PostgreSQL"
	@echo "make down            Stop the stack and keep the database volume"
	@echo "make e2e-local-all   Build, run smoke tests, then remove the test stack"
	@echo "make e2e-release     Test prebuilt images with the deployment Compose file"

up-backend:
	docker compose up --build api

up-frontend:
	docker compose up --build client

up-db:
	docker compose up database

up-all:
	docker compose up --build

down:
	docker compose down

e2e-local-all: UP_FLAGS = --build
e2e-local-all: DOWN_FLAGS = --rmi local
e2e-release: COMPOSE_ARGS = --env-file .env.staging.example -f docker-compose.staging.yml -f tests/e2e/compose.yml
e2e-release: UP_FLAGS = --no-build

e2e-local-all e2e-release:
	@set -eu; \
	project=fullstack-e2e-$$$$; \
	export API_PORT=$${API_PORT:-18080} CLIENT_PORT=$${CLIENT_PORT:-13000}; \
	export BASE_URL_API=http://127.0.0.1:$$API_PORT BASE_URL_CLIENT=http://127.0.0.1:$$CLIENT_PORT; \
	if [ "$@" = e2e-release ]; then \
		unset POSTGRES_USER POSTGRES_PASSWORD POSTGRES_DB POSTGRES__CONNEXIONSTRING ASPNETCORE_ENVIRONMENT APP_API_URL; \
	fi; \
	compose() { docker compose -p "$$project" $(COMPOSE_ARGS) "$$@"; }; \
	compose config --quiet; \
	npm --prefix tests/e2e ci; \
	PLAYWRIGHT_SKIP_BROWSER_GC=1 npm --prefix tests/e2e exec -- playwright install $(PLAYWRIGHT_INSTALL_ARGS); \
	trap 'compose down $(DOWN_FLAGS) -v' EXIT; \
	compose up -d $(UP_FLAGS) --wait --wait-timeout 120; \
	npm --prefix tests/e2e test
