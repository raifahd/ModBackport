import json
import socket

from modcontracts.report import Metadata
from modcontracts.source_report import SourceAnalysis
from .archive import INPUT_CAP, OUTPUT_CAP, InvalidArchive


def request_analysis(data: bytes, *, source: bool = False) -> dict:
    if len(data) > INPUT_CAP:
        raise InvalidArchive("archive_size_limit")
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(65)
        connection.connect("/ipc/parser.sock")
        if source:
            connection.sendall(b"S")
        connection.sendall(data)
        connection.shutdown(socket.SHUT_WR)
        with connection.makefile("rb") as response:
            output = response.read(OUTPUT_CAP + 1)
    if not output or len(output) > OUTPUT_CAP:
        raise RuntimeError("parser_unavailable")
    result = json.loads(output)
    if "invalid" in result:
        raise InvalidArchive(result["invalid"])
    if result.get("unavailable"):
        raise RuntimeError("parser_unavailable")
    return result


def inspect(data: bytes) -> Metadata:
    return Metadata.model_validate(request_analysis(data)["metadata"])


def inspect_source(data: bytes) -> SourceAnalysis:
    return SourceAnalysis.model_validate(request_analysis(data, source=True)["source_analysis"])
