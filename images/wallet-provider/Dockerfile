FROM --platform=$BUILDPLATFORM eclipse-temurin:25-jdk AS build
ARG VERSION=v0.2.2
ENV VERSION=${VERSION}
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates unzip \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
RUN curl -fsSL "https://github.com/eu-digital-identity-wallet/eudi-srv-wallet-provider/archive/refs/tags/${VERSION}.zip" -o /tmp/src.zip \
    && unzip -q /tmp/src.zip -d /tmp \
    && src=$(find /tmp -maxdepth 1 -type d -name 'eudi-srv-wallet-provider-*' | head -n 1) \
    && test -n "$src" \
    && cp -a "$src"/. /src/ \
    && chmod +x /src/gradlew
RUN cat >/tmp/copy-runtime.init.gradle <<'EOF'
allprojects {
    tasks.register("copyRuntimeLibs") {
        doLast {
            def conf = configurations.findByName("runtimeClasspath")
            if (conf != null) {
                copy {
                    from conf
                    into "/out/lib"
                }
            }
        }
    }
}
EOF
RUN mkdir -p /out/lib \
    && ./gradlew :wallet-provider-service:jar :wallet-provider-service:copyRuntimeLibs -I /tmp/copy-runtime.init.gradle -x test --no-daemon -Dorg.gradle.configuration-cache=false \
    && jar=$(find /src/wallet-provider-service/build/libs -maxdepth 1 -name 'wallet-provider-service-*.jar' ! -name '*-plain.jar' | head -n 1) \
    && test -n "$jar" \
    && cp "$jar" /out/app.jar \
    && cp /src/openapi/openapi.json /out/openapi.json

FROM eclipse-temurin:25-jre
WORKDIR /app
COPY --from=build /out/app.jar /app/app.jar
COPY --from=build /out/lib /app/lib
COPY --from=build /out/openapi.json /app/openapi/openapi.json
EXPOSE 8080
ENTRYPOINT ["java", "-cp", "/app/app.jar:/app/lib/*", "eu.europa.ec.eudi.walletprovider.MainKt"]
