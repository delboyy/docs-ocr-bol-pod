

up:
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f worker

migrate:
	docker compose exec api alembic upgrade head

test:
	docker compose exec api pytest

shell-api:
	docker compose exec api bash

shell-worker:
	docker compose exec worker bash
