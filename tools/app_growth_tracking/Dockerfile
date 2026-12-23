FROM mcr.microsoft.com/playwright/python:v1.50.0-noble

WORKDIR /app

COPY requirements-server.txt ./
RUN pip install --no-cache-dir -r requirements-server.txt

COPY core ./core
COPY web ./web
COPY webapp ./webapp
COPY ios ./ios
COPY mobbin ./mobbin
COPY server ./server
COPY skills ./skills

ENV PYTHONUNBUFFERED=1
EXPOSE 8080

CMD ["sh", "-c", "uvicorn server.api:app --host 0.0.0.0 --port ${PORT:-8080}"]
