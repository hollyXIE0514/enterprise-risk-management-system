"""Local DEF-B1 HTTP shell for the frozen Derivative batch adapter."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path

from derive_v1 import HERE, TASK_B, deliver, project_root, read_object


MAX_REQUEST_BYTES = 16_384


class InvalidRequest(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def make_server(host: str, port: int, input_root: Path, output_dir: Path,
                project: Path | None = None) -> ThreadingHTTPServer:
    input_root = input_root.resolve(strict=True)
    output_dir = output_dir.resolve()
    if not input_root.is_dir() or not output_dir.is_relative_to(HERE):
        raise ValueError("INVALID_SERVICE_DIRECTORY")
    project = project_root(project)

    class Handler(BaseHTTPRequestHandler):
        def _json(self, status, body):
            payload = json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _case_path(self):
            length = self.headers.get("Content-Length", "")
            if len(length) > 5 or not length.isascii() or not length.isdecimal():
                raise InvalidRequest("VALID_CONTENT_LENGTH_REQUIRED")
            if not 0 < int(length) <= MAX_REQUEST_BYTES or self.headers.get("Transfer-Encoding"):
                raise InvalidRequest("INVALID_REQUEST_SIZE")
            self.connection.settimeout(10)
            body = json.loads(self.rfile.read(int(length)))
            keys = ("task_id", "generation_id", "case_bundle_path")
            if not isinstance(body, dict) or any(not isinstance(body.get(key), str) or not body[key] for key in keys):
                raise InvalidRequest("TASK_GENERATION_AND_CASE_PATH_REQUIRED")
            path = Path(body["case_bundle_path"])
            path = (input_root / path).resolve()
            if not path.is_relative_to(input_root) or path.suffix.lower() != ".json":
                raise InvalidRequest("CASE_PATH_NOT_ALLOWED")
            if not path.is_file():
                raise InvalidRequest("CASE_FILE_NOT_FOUND", 404)
            case = read_object(path)
            if any(case.get(key) != body[key] for key in keys[:2]):
                raise InvalidRequest("REQUEST_CASE_IDENTITY_MISMATCH", 409)
            return path, case

        def do_POST(self):
            if self.path != "/derive":
                self._json(404, {"error": "ENDPOINT_NOT_FOUND"})
                return
            try:
                case_path, case = self._case_path()
            except InvalidRequest as exc:
                self._json(exc.status, {"error": str(exc)})
                return
            except TimeoutError:
                self._json(408, {"error": "REQUEST_READ_TIMEOUT"})
                return
            except (OSError, ValueError, RecursionError):
                self._json(400, {"error": "INVALID_REQUEST_OR_CASE_JSON"})
                return
            try:
                path = deliver(case_path, output_dir, project=project, case=case)
            except (ValueError, KeyError, TypeError) as exc:
                self._json(422, {"error": str(exc)})
                return
            except (OSError, ImportError, IndexError, RecursionError):
                self._json(500, {"error": "DERIVATIVE_BATCH_FAILED"})
                return
            self._json(200, {"derivatives_bundle_path": str(path)})

        def do_GET(self):
            self._json(405, {"error": "POST_DERIVE_REQUIRED"})

    return ThreadingHTTPServer((host, port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--input-root", type=Path, default=TASK_B)
    parser.add_argument("--output-dir", type=Path, default=HERE / "generated")
    parser.add_argument("--project-root", type=Path)
    args = parser.parse_args()
    try:
        server = make_server(args.host, args.port, args.input_root, args.output_dir, args.project_root)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    with server:
        print(f"Listening on http://{args.host}:{server.server_port}/derive", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
