FROM modbackport-source-parser:local AS analyzer
FROM modbackport-candidate-builder:local
USER root
COPY --from=analyzer /parser/source-analysis.jar /builder/source-analysis.jar
COPY libraries/ /libraries/
RUN cat /forge/classpath.txt /libraries/classpath.txt > /builder/local-classpath.txt \
    && chmod 0755 /libraries \
    && chmod 0644 /libraries/* /builder/local-classpath.txt
USER 10002:10002
ENTRYPOINT ["/opt/jdk/bin/java", "-Xmx512m", "-XX:ActiveProcessorCount=2", "-Djava.io.tmpdir=/tmp", "-jar", "/builder/source-analysis.jar", "compile-stdin", "/builder/local-classpath.txt"]
