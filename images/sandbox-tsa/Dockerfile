FROM python:3.15.3-alpine3.25
RUN apk add --no-cache openssl
WORKDIR /app
COPY server.py /app/server.py
COPY tsa.cnf /etc/sandbox-tsa/tsa.cnf
RUN mkdir -p /var/lib/sandbox-tsa && chown 10001:10001 /var/lib/sandbox-tsa
USER 10001
EXPOSE 3161
ENTRYPOINT ["python", "/app/server.py"]
