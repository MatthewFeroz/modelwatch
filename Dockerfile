FROM python:3.13-slim

WORKDIR /app
COPY pyproject.toml README.md ./
COPY modelwatch ./modelwatch
RUN pip install --no-cache-dir .

ENV MODELWATCH_DATABASE_PATH=/data/modelwatch.db \
    MODELWATCH_AUTO_POLL=true \
    MODELWATCH_POLL_SECONDS=300
VOLUME ["/data"]
EXPOSE 8000
CMD ["python", "-m", "modelwatch", "serve", "--host", "0.0.0.0", "--port", "8000"]

