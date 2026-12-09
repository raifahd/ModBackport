FROM docker:29-cli AS cli
FROM python:3.13-slim
COPY --from=cli /usr/local/bin/docker /usr/local/bin/docker
COPY services/worker/processor/launcher.py /launcher.py
RUN mkdir /ipc && chown 10001:10001 /ipc
USER 10001:10001
ENTRYPOINT ["python", "-B", "/launcher.py"]
