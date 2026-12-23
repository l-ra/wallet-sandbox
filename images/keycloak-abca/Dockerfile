FROM --platform=$BUILDPLATFORM maven:3.9-eclipse-temurin-17 AS downloader
ARG VERSION=0.2.3
RUN mvn dependency:get \
      -DremoteRepositories=https://repo.maven.apache.org/maven2/ \
      -Dartifact=eu.europa.ec.eudi:abca-keycloak-ext:${VERSION} \
      -Dtransitive=false
RUN mvn dependency:copy \
      -Dartifact=eu.europa.ec.eudi:abca-keycloak-ext:${VERSION} \
      -DoutputDirectory=/tmp

FROM quay.io/keycloak/keycloak:26.8.4-1
COPY --from=downloader /tmp/abca-keycloak-ext-*.jar /opt/keycloak/providers/abca-keycloak-ext.jar
USER root
RUN chmod 644 /opt/keycloak/providers/abca-keycloak-ext.jar
USER keycloak
RUN /opt/keycloak/bin/kc.sh build --health-enabled=true --db=postgres --features=dpop,passkeys
