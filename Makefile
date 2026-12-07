.PHONY: data test run eval stress web docker selfcheck docs docs-check

PYTHON ?= .venv/bin/python

data:
	PYTHONPATH=code:code/src $(PYTHON) code/scripts/generate_datasets.py
	PYTHONPATH=code/src $(PYTHON) -m datagen.validate_data code/data/synthetic

test:
	$(PYTHON) -m pytest -q -p no:cacheprovider

run:
	PYTHONPATH=code/src $(PYTHON) -m uvicorn riskweave.main:app --reload --host 0.0.0.0 --port 8080

eval:
	PYTHONPATH=code/src $(PYTHON) code/scripts/run_evaluation.py --out artifacts/test-results

stress:
	PYTHONPATH=code:code/src $(PYTHON) code/scripts/run_stress.py

docs:
	PYTHONPATH=code/src $(PYTHON) code/scripts/build_docs.py

docs-check:
	PYTHONPATH=code/src $(PYTHON) code/scripts/build_docs.py --check

web:
	cd code/web && npm ci && npm run build

docker:
	docker build -t riskweave .

selfcheck:
	bash .github/scripts/self-check.sh
