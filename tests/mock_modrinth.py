"""Deterministic local Modrinth response fixture for unit and Compose verification."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

PROJECT = {"id": "testmod", "title": "Test Mod", "project_type": "mod"}
VERSIONS = [
    {
        "id": f"{channel}17", "project_id": "testmod", "version_number": f"1.0-{channel}", "version_type": channel,
        "loaders": ["forge"], "game_versions": ["1.17.1"],
        "files": [{"url": f"https://cdn.modrinth.com/data/testmod/versions/{channel}17/mod.jar", "filename": "mod.jar", "primary": True, "size": 100}],
    }
    for channel in ("alpha", "beta", "release")
]


def response(path: str, body: dict | None = None) -> tuple[int, object, dict[str, str]]:
    parsed = urlsplit(path)
    if parsed.path in {"/v2/version_files", "/v2/version_files/update"}:
        if body is None or body.get("algorithm") != "sha512":
            return 400, {}, {}
        hashes = body["hashes"]
        if parsed.path.endswith("/update"):
            if body.get("loaders") != ["forge"] or body.get("game_versions") != ["1.17.1"]:
                return 400, {}, {}
            return 200, {digest: VERSIONS[-1] for digest in hashes if digest == "a" * 128}, {}
        return 200, {digest: {"project_id": "testmod"} for digest in hashes if digest in ("a" * 128, "b" * 128)}, {}
    if parsed.path == "/v2/project/testmod":
        return 200, PROJECT, {}
    if parsed.path == "/v2/project/testmod/version":
        if parse_qs(parsed.query) != {"loaders": ['["forge"]'], "game_versions": ['["1.17.1"]']}:
            return 400, {}, {}
        return 200, VERSIONS, {}
    if parsed.path == "/v2/project/library-project":
        return 200, {**PROJECT, "id": "library-project", "title": "Library Project"}, {}
    if parsed.path == "/v2/project/library-project/version":
        if parse_qs(parsed.query) != {"loaders": ['["forge"]'], "game_versions": ['["1.17.1"]']}:
            return 400, {}, {}
        return 200, [
            {
                **VERSIONS[0], "id": identifier, "project_id": "library-project", "version_number": number,
                "version_type": channel, "loaders": [loader],
            }
            for identifier, number, channel, loader in (
                ("matching", "2.2", "release", "forge"),
                ("excluded", "1.8", "release", "forge"),
                ("too-new", "4.0", "release", "forge"),
                ("unknown", "2.3-beta", "beta", "forge"),
                ("wrong-loader", "2.5", "release", "fabric"),
            )
        ], {}
    if parsed.path == "/v2/project/limited":
        return 429, {}, {"Retry-After": "23"}
    if parsed.path == "/v2/project/unavailable":
        return 503, {}, {}
    if parsed.path == "/v2/project/other":
        return 200, {**PROJECT, "id": "other"}, {}
    if parsed.path == "/v2/project/other/version":
        return 200, [], {}
    if parsed.path == "/v2/version_file/" + "a" * 128 and parse_qs(parsed.query) == {"algorithm": ["sha512"]}:
        return 200, {"project_id": "testmod"}, {}
    return 404, {}, {}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.respond(*response(self.path))

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.respond(*response(self.path, body))

    def respond(self, code, payload, headers):
        self.send_response(code)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Type", "application/json")
        body = json.dumps(payload).encode()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
