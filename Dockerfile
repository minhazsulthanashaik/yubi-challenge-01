# FROM python:3.11.11-slim
# WORKDIR /app
# COPY . .
# RUN pip install --no-cache-dir -e ".[dev]"
# CMD ["python", "-m", "bond_engine.cli", "--input", "data/sample/bonds_sample.json", "--market", "data/sample/market_sample.json"]

FROM python:3.11.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY pyproject.toml Makefile README.md SUBMISSION.md ./
COPY src ./src
COPY tests ./tests
COPY data ./data
COPY benchmarks ./benchmarks

RUN pip install --upgrade pip==24.3.1 setuptools==75.6.0 wheel==0.45.1 \
    && pip install -e ".[dev]"

CMD ["python", "-m", "bond_engine.cli", "--input", "data/sample/bonds_sample.json", "--market", "data/sample/market_sample.json"]