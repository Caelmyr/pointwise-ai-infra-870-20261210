FROM python:3.11-slim
WORKDIR /app
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 SERVICE_DB=/data/desk.sqlite3
COPY . .
RUN mkdir -p /data
EXPOSE 8080
CMD ["python3", "-m", "charge_midnight", "serve", "--host", "0.0.0.0", "--port", "8080"]
