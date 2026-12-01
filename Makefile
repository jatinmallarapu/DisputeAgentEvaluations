.PHONY: setup train eval gate test lint up replay
setup:
	python -m dispute_evals.cli setup
train:
	python -m dispute_evals.cli train
eval:
	python -m dispute_evals.cli evaluate --variant v3 --out runs/v3
gate: eval
	python -m dispute_evals.cli gate runs/v3/summary.json
test:
	python -m pytest -q
lint:
	python -m ruff check .
	python -m mypy src/dispute_evals
up:
	docker compose up --build
replay:
	python -m dispute_evals.replay --offline runs/v3/summary.json
