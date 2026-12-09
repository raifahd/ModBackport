import json
import socket

from modcontracts.report import Metadata
from modcontracts.source_report import SourceCompileResult, SourceScan
from .archive import INPUT_CAP, OUTPUT_CAP, InvalidArchive


def request_analysis(data: bytes, *, marker: bytes = b"") -> dict:
    if len(data) > INPUT_CAP:
        raise InvalidArchive("archive_size_limit")
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(85 if marker == b"C" else 75)
        connection.connect("/ipc/parser.sock")
        if marker:
            connection.sendall(marker)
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


def inspect_source(data: bytes) -> SourceScan:
    return SourceScan.model_validate(request_analysis(data, marker=b"S")["source_analysis"])



def compile_source(data: bytes) -> SourceCompileResult:
    return SourceCompileResult.model_validate(request_analysis(data, marker=b"C")["compile_check"])
