FROM --platform=$BUILDPLATFORM eclipse-temurin:25-jdk AS build
ARG VERSION=v0.12.3
ENV VERSION=${VERSION}
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates unzip \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
RUN curl -fsSL "https://github.com/eu-digital-identity-wallet/eudi-srv-verifier-endpoint/archive/refs/tags/${VERSION}.zip" -o /tmp/src.zip \
    && unzip -q /tmp/src.zip -d /tmp \
    && src=$(find /tmp -maxdepth 1 -type d -name 'eudi-srv-verifier-endpoint-*' | head -n 1) \
    && test -n "$src" \
    && cp -a "$src"/. /src/ \
    && chmod +x /src/gradlew
RUN ./gradlew bootJar -x test --no-daemon -Dorg.gradle.configuration-cache=false
RUN jar=$(find /src/build/libs -maxdepth 1 -name '*.jar' ! -name '*-plain.jar' | head -n 1) \
    && test -n "$jar" \
    && cp "$jar" /src/app.jar

FROM eclipse-temurin:25-jre
WORKDIR /app
COPY --from=build /src/app.jar /app/app.jar
EXPOSE 8080
ENTRYPOINT ["java", "-jar", "/app/app.jar"]
