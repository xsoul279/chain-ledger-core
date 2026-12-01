FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml README.md ./
COPY src ./src
COPY proto ./proto
COPY scripts/generate_proto.py ./scripts/generate_proto.py
RUN pip install --no-cache-dir '.[proto]' \
    && python scripts/generate_proto.py \
    && pip install --no-cache-dir . \
    && useradd --create-home --uid 10001 ledger \
    && mkdir -p /app/data \
    && chown ledger:ledger /app/data
USER ledger
EXPOSE 8000 50051
CMD ["python", "-m", "chainledger"]
