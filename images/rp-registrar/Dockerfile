FROM python:3.9.22-slim-bullseye
ARG VERSION=v0.2.2
RUN apt-get update && apt-get install -y --no-install-recommends wget unzip \
    && rm -rf /var/lib/apt/lists/* \
    && wget -q "https://github.com/eu-digital-identity-wallet/eudi-srv-web-relyingparty-registration-py/archive/refs/tags/${VERSION}.zip" -O /tmp/app.zip \
    && unzip -q /tmp/app.zip -d /tmp \
    && mv /tmp/eudi-srv-web-relyingparty-registration-py-* /app \
    && rm /tmp/app.zip
WORKDIR /app
RUN python -m pip install --upgrade pip \
    && pip install --no-cache-dir -r app/requirements.txt
EXPOSE 5000
CMD ["flask", "--app", "app", "run", "--host=0.0.0.0", "--port=5000"]
