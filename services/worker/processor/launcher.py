"""Local IPC broker for the fixed inspection and candidate build images."""
import json
import os
import selectors
import socket
import subprocess
from threading import Thread
from time import monotonic
from typing import Literal
from uuid import uuid4

LIMIT = 32 * 1024 * 1024
OUTPUT = 1024 * 1024
BUILD_OUTPUT = 16 * 1024 * 1024 + 1
ADAPTATION_OUTPUT = LIMIT + OUTPUT + 4
RECOVERY_CAP = 16 * 1024 * 1024
RECOVERY_TIMEOUT = 250
PATH = "/ipc/parser.sock"
RECOVERY_PATH = "/ipc/recovery.sock"
RECOVERY_ENABLED = os.environ.get("SOURCE_RECOVERY_ENABLED", "false").lower() == "true"
SOURCE_ENABLED = os.environ.get("SOURCE_ANALYSIS_ENABLED", "false").lower() == "true"
COMPILE_ENABLED = SOURCE_ENABLED and os.environ.get("SOURCE_COMPILE_ENABLED", "false").lower() == "true"
BUILD_ENABLED = SOURCE_ENABLED and os.environ.get("SOURCE_BUILD_ENABLED", "false").lower() == "true"
ParserMode = Literal["jar", "source", "compile", "build", "adapt"]
LABEL = "com.modbackport.parser=" + os.environ.get("COMPOSE_PROJECT", "modbackport")


def run_parser(data: bytes, *, mode: ParserMode = "jar") -> bytes:
    if not {"jar": True, "source": SOURCE_ENABLED, "compile": COMPILE_ENABLED, "build": BUILD_ENABLED, "adapt": SOURCE_ENABLED}[mode]:
        raise RuntimeError("parser_unavailable")
    if mode == "build":
        return run_candidate(data)
    if mode == "adapt":
        return run_container(data, [
            "--memory=768m", "--memory-swap=768m", "--cpus=1.5", "--pids-limit=48",
            "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=80m,mode=1777", "--entrypoint=java",
            "modbackport-source-parser:local", "-Xmx480m", "-XX:ActiveProcessorCount=2",
            "-jar", "/parser/source-analysis.jar", "adapt-stdin",
        ], timeout=45, output_limit=ADAPTATION_OUTPUT)
    if mode == "compile":
        command = [
            "--memory=768m", "--memory-swap=768m", "--cpus=1.5", "--pids-limit=48",
            "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=40m,mode=1777", "modbackport-source-compiler:local",
        ]
    elif mode == "source":
        command = [
            "--memory=512m", "--memory-swap=512m", "--cpus=1", "--pids-limit=48",
            "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=40m,mode=1777", "modbackport-source-parser:local",
        ]
    else:
        command = ["--memory=128m", "--memory-swap=128m", "--cpus=0.5", "--pids-limit=24", "modbackport-parser:local"]
    timeout = {"jar": 20, "source": 28, "compile": 35}[mode]
    return run_container(data, command, timeout=timeout, output_limit=OUTPUT)


def run_candidate(data: bytes, *, local: bool = False) -> bytes:
    return run_container(data, [
        "--memory=896m", "--memory-swap=896m", "--cpus=1.5", "--pids-limit=48",
        "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=224m,mode=1777", "modbackport-candidate-builder:local",
    ], timeout=50, output_limit=BUILD_OUTPUT, label="com.modbackport.candidate=local" if local else LABEL)


def run_container(
    data: bytes, args: list[str], *, timeout: int, output_limit: int, label: str = LABEL,
) -> bytes:
    name = f"modbackport-parser-{uuid4().hex}"
    command = [
        "docker", "run", "--pull=never", "--rm", "--name", name, "--label", label, "-i",
        "--network=none", "--read-only", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--user=10002:10002",
        "--log-driver=none",
    ]
    command.extend(args)
    try:
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
            try:
                output = exchange(process, data, timeout=timeout, limit=output_limit)
                if process.wait(timeout=1) == 0 and output:
                    return output
            finally:
                if process.poll() is None:
                    process.kill()
    finally:
        subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
    raise RuntimeError("parser_unavailable")


def run_recovery(data: bytes, *, local: bool = False) -> bytes:
    return run_container(data, [
        "--memory=1280m", "--memory-swap=1280m", "--cpus=2", "--pids-limit=48",
        "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=224m,mode=1777", "modbackport-source-recovery:local",
    ], timeout=RECOVERY_TIMEOUT, output_limit=RECOVERY_CAP + 1, label="com.modbackport.recovery=local" if local else LABEL)


def exchange(process: subprocess.Popen[bytes], data: bytes, *, timeout: int = 20, limit: int | None = None) -> bytes:
    assert process.stdin is not None and process.stdout is not None
    limit = OUTPUT if limit is None else limit
    deadline = monotonic() + timeout
    remaining = memoryview(data)
    output = bytearray()
    with selectors.DefaultSelector() as selector:
        os.set_blocking(process.stdin.fileno(), False)
        os.set_blocking(process.stdout.fileno(), False)
        selector.register(process.stdin, selectors.EVENT_WRITE)
        selector.register(process.stdout, selectors.EVENT_READ)
        while selector.get_map():
            available = selector.select(max(0, deadline - monotonic()))
            if not available or monotonic() >= deadline:
                raise TimeoutError("parser_timeout")
            for key, mode in available:
                if mode == selectors.EVENT_WRITE:
                    if remaining:
                        try:
                            written = os.write(key.fd, remaining[:65536])
                            remaining = remaining[written:]
                        except BlockingIOError:
                            continue
                        except BrokenPipeError:
                            remaining = remaining[len(remaining):]
                    if not remaining:
                        selector.unregister(key.fileobj)
                        process.stdin.close()
                else:
                    chunk = os.read(key.fd, min(65536, limit + 1 - len(output)))
                    if not chunk:
                        selector.unregister(key.fileobj)
                    output.extend(chunk)
                    if len(output) > limit:
                        raise ValueError("parser_output_limit")
    return bytes(output)


def handle(connection: socket.socket) -> None:
    connection.settimeout(8)
    with connection.makefile("rb") as request:
        marker = request.read(1)
        modes: dict[bytes, ParserMode] = {b"S": "source", b"C": "compile", b"B": "build", b"A": "adapt"}
        mode = modes.get(marker, "jar")
        prefix = marker if mode == "jar" else b""
        data = prefix + request.read(LIMIT + 1 - len(prefix))
        if len(data) > LIMIT:
            raise ValueError("input_limit")
    connection.sendall(run_parser(data, mode=mode))


def handle_recovery(connection: socket.socket) -> None:
    connection.settimeout(8)
    with connection.makefile("rb") as request:
        data = request.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("input_limit")
    connection.sendall(run_recovery(data))


def main() -> None:
    # A restarted launcher removes isolated containers orphaned by its previous instance.
    listed = subprocess.run(["docker", "ps", "-aq", "--filter", f"label={LABEL}"], capture_output=True, check=True, timeout=10)
    for container in listed.stdout.decode().split():
        subprocess.run(["docker", "rm", "-f", container], capture_output=True, check=True, timeout=10)
    if os.path.exists(RECOVERY_PATH):
        os.unlink(RECOVERY_PATH)
    if RECOVERY_ENABLED:
        Thread(target=serve, args=(RECOVERY_PATH, handle_recovery), daemon=True).start()
    serve(PATH, handle)


def serve(path, handler) -> None:
    if os.path.exists(path):
        os.unlink(path)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(path)
        os.chmod(path, 0o600)
        server.listen(4)
        while True:
            connection, _ = server.accept()
            with connection:
                try:
                    handler(connection)
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                    try:
                        connection.sendall(json.dumps({"unavailable": True}).encode())
                    except OSError:
                        pass


if __name__ == "__main__":
    main()
