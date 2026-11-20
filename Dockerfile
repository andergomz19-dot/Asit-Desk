FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-writer libreoffice-calc libreoffice-impress fonts-liberation && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["sh","-c","python -m desk init && exec gunicorn --workers 2 --threads 4 --bind 0.0.0.0:${PORT:-8000} desk:application"]
