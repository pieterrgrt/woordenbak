FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY config.toml .
ENV WOORDENBAK_DATA=/data WOORDENBAK_CONFIG=/app/config.toml PYTHONUNBUFFERED=1
VOLUME /data
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
