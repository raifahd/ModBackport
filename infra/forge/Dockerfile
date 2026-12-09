FROM debian:bookworm-slim
ARG TARGETARCH
RUN test "${TARGETARCH:-amd64}" = amd64 && apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl unzip \
    && rm -rf /var/lib/apt/lists/*
COPY prepare.sh /prepare.sh
RUN sh /prepare.sh
ENV JAVA_HOME=/opt/jdk PATH=/opt/jdk/bin:$PATH GRADLE_USER_HOME=/smoke/.gradle-home
WORKDIR /smoke
COPY fixture/ /smoke/
RUN chown -R 10001:10001 /smoke
USER 10001:10001
RUN java -version && /opt/mdk/gradlew --no-daemon --version \
    && /opt/mdk/gradlew --no-daemon -p /smoke clean build exportAnalysisClasspath exportCandidateToolchain \
    && test -s /smoke/build/libs/modbackport-smoke-1.0.jar
