FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends libstdc++6 zlib1g && rm -rf /var/lib/apt/lists/*
WORKDIR /compiler
COPY jdk/ /opt/jdk/
COPY dependencies/ /compiler/dependencies/
COPY source-analysis.jar classpath.txt /compiler/
USER 10002:10002
ENTRYPOINT ["/opt/jdk/bin/java", "-Xmx384m", "-XX:ActiveProcessorCount=2", "-Djava.io.tmpdir=/tmp", "-jar", "/compiler/source-analysis.jar", "compile-stdin", "/compiler/classpath.txt"]
