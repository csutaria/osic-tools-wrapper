.PHONY: all test test-unit test-e2e lint format

all: test

test: test-unit test-e2e

test-unit:
	PYTHONPATH=src pytest tests/ -v

test-e2e:
	bash tests/test_e2e.sh

lint:
	flake8 src tests
	mypy src tests

format:
	black src tests
	isort src tests
