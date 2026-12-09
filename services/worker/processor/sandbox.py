import json
import socket

from modcontracts.report import Metadata
from .archive import INPUT_CAP, OUTPUT_CAP, InvalidArchive


def inspect(data: bytes) -> Metadata:
    if len(data) > INPUT_CAP:
        raise InvalidArchive("archive_size_limit")
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(65)
        connection.connect("/ipc/parser.sock")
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
    return Metadata.model_validate(result["metadata"])
