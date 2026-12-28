FROM python:3.15.3-alpine3.25
WORKDIR /app
COPY server.py /app/server.py
COPY openapi.json /app/openapi.json
USER 10001
EXPOSE 8080
ENTRYPOINT ["python", "/app/server.py"]
