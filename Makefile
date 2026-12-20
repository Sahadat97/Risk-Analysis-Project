.PHONY: setup test check-de
setup:
	python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
test:
	python -m pytest
check-de:
	python -m src.pipeline.run --country DE
