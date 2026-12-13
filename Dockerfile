FROM python:3.12-slim

ARG VERSION=1.0
LABEL org.opencontainers.image.title="IPMS" \
      org.opencontainers.image.description="Integrated Product Management System" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.authors="0+3 代码库"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends default-libmysqlclient-dev build-essential pkg-config && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN python manage.py collectstatic --noinput
EXPOSE 8080
CMD ["sh", "-c", "python manage.py migrate --database default && exec gunicorn ppsms_V01.wsgi:application --bind 0.0.0.0:8080 --workers 3 --timeout 120"]
