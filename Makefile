# DuiPata. Needs: docker, uv, pnpm, python 3.12+. Run `make check` before every push.
# compose reads .env from the compose file's folder (infra/), so hand it the repo-root .env explicitly when it exists
ENVF = $(if $(wildcard .env),--env-file .env,)
COMPOSE = docker compose $(ENVF) -f infra/docker-compose.yml

.PHONY: up up-core down migrate seed test arch lint check e2e demo-reset freeze

up:
	$(COMPOSE) --profile full up -d --build
up-core:
	$(COMPOSE) --profile core up -d --build
down:
	$(COMPOSE) --profile full --profile faults --profile exemplars down
migrate:
	$(COMPOSE) --profile core run --rm migrate
seed:
	uv --directory backend run python -m cli seed-roles
test:
	uv --directory backend run pytest -q
arch:
	uv --directory backend run lint-imports --config importlinter.ini
lint:
	uv --directory backend run ruff check .
	uv --directory backend run ruff format --check .
check: lint test arch
	pnpm -C frontend lint
	pnpm -C frontend typecheck
	python hackathon-materials/tools/check_fixtures.py
	python hackathon-materials/tests/check_cases.py
e2e:
	pnpm -C frontend e2e
demo-reset:
	uv --directory backend run python ../scripts/demo_reset.py
freeze:
	git tag frozen-$$(date +%Y%m%d-%H%M)
	git rev-parse HEAD
