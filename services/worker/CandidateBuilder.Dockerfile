FROM modbackport-forge-smoke AS toolchain
FROM python:3.13-slim
COPY --from=toolchain /opt/jdk /opt/jdk
COPY --from=toolchain /smoke/build/candidate-toolchain/ /forge/
WORKDIR /builder
COPY services/worker/processor/archive.py services/worker/processor/version_ranges.py services/worker/processor/candidate_builder.py ./
USER 10002:10002
ENTRYPOINT ["python", "-B", "-I", "/builder/candidate_builder.py"]
