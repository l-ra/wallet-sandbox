FROM python:3.15.3-alpine3.25
WORKDIR /app
RUN pip install --no-cache-dir "cryptography==51.0.1"
COPY server.py /app/server.py
USER 10001
EXPOSE 8080
ENTRYPOINT ["python", "/app/server.py"]
