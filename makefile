.PHONY: install test run build clean

PYTHON := python3

install:
	$(PYTHON) -m pip install -e ".[dev]"
	$(PYTHON) -m playwright install chromium

test:
	$(PYTHON) -m pytest -q

run:
	PYTHONPATH=src $(PYTHON) -m scroller.app

build:
	./scripts/build_windows.bat

clean:
	rm -rf build dist dist-installer .pytest_cache

