# Production Dockerfile for High-Load Backend Service
FROM python:3.12-slim

WORKDIR /app

# Тәуелділіктерді орнату
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Бастапқы кодты көшіру
COPY backend/ /app/

# Портты ашу
EXPOSE 8000

ENV SERVER_ID="Cloud-Backend-Node"
ENV SERVER_PORT="8000"
ENV SERVER_WEIGHT="1"

CMD ["python", "app.py"]
