.PHONY: install seed bootstrap api web test demo-env ci emit-datahub

install:
	python3 -m venv .venv
	.venv/bin/pip install -U pip
	.venv/bin/pip install -r backend/requirements.txt
	cd web && npm install

demo-env:
	cp -n .env.example .env || true
	cp -n .demo.local.env.example .demo.local.env || true

seed: demo-env
	PYTHONPATH=backend .venv/bin/python scripts/seed_enrichment.py

emit-datahub: demo-env
	PYTHONPATH=backend .venv/bin/python scripts/emit_enrichment_to_datahub.py

bootstrap: seed
	PYTHONPATH=backend .venv/bin/python scripts/bootstrap_release_demo.py

api:
	PYTHONPATH=backend .venv/bin/uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

web:
	cd web && npm run dev

test:
	PYTHONPATH=backend .venv/bin/pytest -q

ci: demo-env seed bootstrap test
