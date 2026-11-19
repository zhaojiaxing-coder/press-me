FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY scripts ./scripts
COPY data/samples ./data/samples

RUN pip install --no-cache-dir . && python scripts/seed_samples.py

ENV PRESSME_DB_PATH=/data/pressme.db
VOLUME ["/data"]

EXPOSE 8000

CMD ["uvicorn", "pressme.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
