# Same package and fraud artifact are used offline, by the API, and by each worker.
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml ./
COPY src src
RUN pip install --no-cache-dir .
COPY data data
COPY artifacts artifacts
COPY web web
RUN mkdir runtime && chown 10001:10001 runtime
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn","dispute_evals.api:app","--host","0.0.0.0","--port","8000"]
