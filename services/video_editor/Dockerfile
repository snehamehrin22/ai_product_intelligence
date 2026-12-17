FROM python:3.13-slim

WORKDIR /app

# Install FFmpeg, Node.js 22, fonts, and Chromium runtime libraries required by Remotion
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        curl \
        ca-certificates \
        ffmpeg \
        fonts-dejavu-core \
        fonts-liberation \
        libnss3 \
        libatk1.0-0 \
        libatk-bridge2.0-0 \
        libcups2 \
        libdrm2 \
        libxkbcommon0 \
        libxcomposite1 \
        libxdamage1 \
        libxfixes3 \
        libxrandr2 \
        libgbm1 \
        libasound2 \
        libpango-1.0-0 \
        libcairo2 \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml requirements.txt README.md ./
COPY src ./src
RUN pip install --no-cache-dir .

COPY renderer ./renderer
RUN cd renderer \
    && npm install --omit=dev \
    && npx remotion browser ensure

ENV PYTHONUNBUFFERED=1
ENV DROPBOX_MODE=api
ENV RENDER_BACKEND=remotion
EXPOSE 8080

CMD ["sh", "-c", "uvicorn video_editor.api:app --host 0.0.0.0 --port ${PORT:-8080}"]
