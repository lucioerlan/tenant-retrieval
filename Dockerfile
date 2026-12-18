FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY retrieval/ retrieval/
USER 10001:10001
EXPOSE 8080 9090
CMD ["uvicorn","retrieval.api:app","--host","0.0.0.0","--port","8080","--no-access-log","--no-proxy-headers","--limit-concurrency","48","--timeout-graceful-shutdown","12"]
