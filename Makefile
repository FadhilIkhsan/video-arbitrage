VENV := .venv/bin
PYTHONPATH := src

.PHONY: test lint lint-fix check-yaml check clean

test:
	PYTHONPATH=$(PYTHONPATH) $(VENV)/python -m pytest -v

lint:
	$(VENV)/ruff check .

lint-fix:
	$(VENV)/ruff check --fix .

check-yaml:
	$(VENV)/python -c 'import glob, yaml; [yaml.safe_load(open(f)) for f in glob.glob(".github/workflows/*.yml")]; print("YAML OK!")'

check: lint check-yaml test

clean:
	rm -rf __pycache__ src/video_arbitrage/__pycache__ tests/__pycache__ .pytest_cache .ruff_cache
