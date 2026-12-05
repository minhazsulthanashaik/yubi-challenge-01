# PYTHON ?= python
# PIP ?= pip

# .PHONY: install test run

# install:
# 	$(PIP) install --no-cache-dir -e ".[dev]"

# test:
# 	$(PYTHON) -m pytest

# run:
# 	$(PYTHON) -m bond_engine.cli --input data/sample/bonds_sample.json --market data/sample/market_sample.json

PYTHON ?= python
PIP ?= pip

.PHONY: install test run clean

install:
	$(PIP) install --no-cache-dir --upgrade pip==24.3.1 setuptools==75.6.0 wheel==0.45.1
	$(PIP) install --no-cache-dir -e ".[dev]"

test:
	$(PYTHON) -m pytest

run:
	$(PYTHON) -m bond_engine.cli --input data/sample/bonds_sample.json --market data/sample/market_sample.json

clean:
	$(PYTHON) -c "import shutil; [shutil.rmtree(p, ignore_errors=True) for p in ['.pytest_cache', 'build', 'dist', 'src/yubi_bond_pricing_engine.egg-info']]"