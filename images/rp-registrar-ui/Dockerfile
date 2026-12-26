FROM python:3.15.3-alpine3.25
RUN apk add --no-cache openssl \
 && pip install --no-cache-dir "segno==1.6.6"
WORKDIR /app
COPY server.py /app/server.py
COPY static/ /app/static/
USER 10001
EXPOSE 8080
ENTRYPOINT ["python", "/app/server.py"]
