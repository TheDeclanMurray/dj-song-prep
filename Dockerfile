# The prep app: Python plus ffmpeg for reading audio. See docker-compose.yml for the folders.
FROM python:3.13-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Installed before the code is copied, so code changes don't reinstall packages.
COPY requirements-app.txt .
RUN pip install --no-cache-dir -r requirements-app.txt

COPY src ./src
COPY settings.toml .

EXPOSE 8000
CMD ["uvicorn", "src.web.app:createApp", "--factory", "--host", "0.0.0.0", "--port", "8000"]
