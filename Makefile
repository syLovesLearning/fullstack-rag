.PHONY: dev prod test verify migrate

dev:
	python3 run.py

prod:
	python3 run.py --prod

migrate:
	cd backend && PYTHONPATH=. .venv/bin/python src/infra/migrate.py

test:
	cd backend && PYTHONPATH=. .venv/bin/pytest -q

verify:
	python3 scripts/verify.py
