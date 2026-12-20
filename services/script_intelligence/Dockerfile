FROM python:3.13-slim

WORKDIR /app

COPY pyproject.toml requirements.txt README.md ./
COPY src ./src

RUN pip install --no-cache-dir .

ENV PYTHONUNBUFFERED=1
EXPOSE 8080

CMD ["sh", "-c", "uvicorn script_intelligence.api:app --host 0.0.0.0 --port ${PORT:-8080}"]
