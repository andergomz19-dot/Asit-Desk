FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["sh","-c","python -m desk init && exec gunicorn --workers 2 --threads 4 --bind 0.0.0.0:${PORT:-8000} desk:application"]
