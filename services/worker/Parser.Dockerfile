FROM python:3.13-slim
WORKDIR /parser
COPY services/worker/processor/archive.py services/worker/processor/parser_cli.py ./
USER 10002:10002
ENTRYPOINT ["python", "-B", "-E", "-s", "/parser/parser_cli.py"]
