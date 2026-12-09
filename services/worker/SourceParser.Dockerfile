FROM eclipse-temurin:21-jre-noble
WORKDIR /parser
COPY source-analysis.jar /parser/source-analysis.jar
COPY target-index.json /parser/target-index.json
USER 10002:10002
ENTRYPOINT ["java", "-Xmx256m", "-XX:ActiveProcessorCount=1", "-Djava.io.tmpdir=/tmp", "-jar", "/parser/source-analysis.jar", "scan-stdin", "/parser/target-index.json"]
