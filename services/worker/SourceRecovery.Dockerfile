FROM eclipse-temurin:21-jre-noble AS java
FROM python:3.13-slim
COPY --from=java /opt/java/openjdk /opt/java/openjdk
WORKDIR /recovery
ADD --checksum=sha256:a615d07ddbbcd489369674f40e42df639c32be95410890b38f173d5c1e2ea39c https://repo.maven.apache.org/maven2/org/vineflower/vineflower/1.11.1/vineflower-1.11.1.jar vineflower.jar
RUN chmod 0444 vineflower.jar
COPY services/worker/processor/archive.py services/worker/processor/source_recovery.py ./
USER 10002:10002
ENTRYPOINT ["python", "-B", "-I", "/recovery/source_recovery.py"]
