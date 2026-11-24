FROM node:22-alpine AS charts
WORKDIR /charts
RUN npm pack chart.js@4.4.3 --ignore-scripts && tar -xzf chart.js-4.4.3.tgz && cp package/dist/chart.umd.js /charts/chart.umd.js
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-writer libreoffice-calc libreoffice-impress fonts-liberation && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
COPY --from=charts /charts/chart.umd.js /app/static/chart.umd.js
CMD ["sh","-c","python -m desk init && exec gunicorn --workers 2 --threads 4 --bind 0.0.0.0:${PORT:-8000} desk:application"]
