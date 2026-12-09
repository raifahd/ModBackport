"""Local IPC broker for one fixed sandbox command. Input bytes are the entire protocol."""
import json
import os
import selectors
import socket
import subprocess
from time import monotonic
from uuid import uuid4

LIMIT = 32 * 1024 * 1024
OUTPUT = 1024 * 1024
PATH = "/ipc/parser.sock"
LABEL = "com.modbackport.parser=" + os.environ.get("COMPOSE_PROJECT", "modbackport")


def run_parser(data: bytes) -> bytes:
    name = f"modbackport-parser-{uuid4().hex}"
    command = [
        "docker", "run", "--pull=never", "--rm", "--name", name, "--label", LABEL, "-i",
        "--network=none", "--read-only", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--user=10002:10002",
        "--memory=128m", "--memory-swap=128m", "--cpus=0.5", "--pids-limit=24",
        "--log-driver=none", "modbackport-parser:local",
    ]
    try:
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
            try:
                output = exchange(process, data)
                if process.wait(timeout=1) == 0 and output:
                    return output
            finally:
                if process.poll() is None:
                    process.kill()
    finally:
        subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
    raise RuntimeError("parser_unavailable")


def exchange(process: subprocess.Popen[bytes], data: bytes) -> bytes:
    assert process.stdin is not None and process.stdout is not None
    deadline = monotonic() + 20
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
                    chunk = os.read(key.fd, min(65536, OUTPUT + 1 - len(output)))
                    if not chunk:
                        selector.unregister(key.fileobj)
                    output.extend(chunk)
                    if len(output) > OUTPUT:
                        raise ValueError("parser_output_limit")
    return bytes(output)


def handle(connection: socket.socket) -> None:
    connection.settimeout(8)
    with connection.makefile("rb") as request:
        data = request.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError("input_limit")
    connection.sendall(run_parser(data))


def main() -> None:
    # A restarted launcher removes isolated containers orphaned by its previous instance.
    listed = subprocess.run(["docker", "ps", "-aq", "--filter", f"label={LABEL}"], capture_output=True, check=True, timeout=10)
    for container in listed.stdout.decode().split():
        subprocess.run(["docker", "rm", "-f", container], capture_output=True, check=True, timeout=10)
    if os.path.exists(PATH):
        os.unlink(PATH)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(PATH)
        os.chmod(PATH, 0o600)
        server.listen(4)
        while True:
            connection, _ = server.accept()
            with connection:
                try:
                    handle(connection)
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                    try:
                        connection.sendall(json.dumps({"unavailable": True}).encode())
                    except OSError:
                        pass


if __name__ == "__main__":
    main()
