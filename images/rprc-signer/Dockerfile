FROM --platform=$BUILDPLATFORM maven:3.8.5-eclipse-temurin-17 AS java_builder
ARG COMMIT=c0ab35cd21b59fe93567ed450e4582eb0918ed40
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && git clone https://github.com/eu-digital-identity-wallet/eudi-srv-web-relyingparty-registration-rprc-signer-java.git /opt/src \
    && git -C /opt/src checkout --detach "$COMMIT"
WORKDIR /opt/src
RUN mvn -B -e clean install -DskipTests

FROM eclipse-temurin:17
WORKDIR /opt/app
COPY --from=java_builder /opt/src/target/*.jar rprcsigner.jar
EXPOSE 8086
ENTRYPOINT ["java", "-jar", "rprcsigner.jar"]
