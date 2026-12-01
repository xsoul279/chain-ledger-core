.PHONY: install proto run test test-network lint format up down check
PYTHON ?= python

install:
	$(PYTHON) -m pip install -e '.[dev]'
	$(MAKE) proto

proto:
	$(PYTHON) scripts/generate_proto.py

run:
	$(PYTHON) -m chainledger

test:
	$(PYTHON) -m pytest

test-network:
	$(PYTHON) -m pytest --run-network

lint:
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .

format:
	$(PYTHON) -m ruff check --fix .
	$(PYTHON) -m ruff format .

up:
	docker compose up --build -d

down:
	docker compose down

check:
	$(PYTHON) scripts/check_network.py --recovery
