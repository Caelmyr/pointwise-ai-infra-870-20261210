import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


def make_server(host, port, desk):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, data):
            body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/healthz":
                self.reply(200, {"status": "ok"})
            elif path == "/routes":
                self.reply(200, {"post": [f"/api/{name}" for name in desk.routes]})
            else:
                self.reply(404, {"error": "unknown path"})

        def do_POST(self):
            path = urlsplit(self.path).path
            name = path.removeprefix("/api/")
            if not path.startswith("/api/") or name not in desk.routes:
                self.reply(404, {"error": "unknown operation"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 4 * 1024 * 1024:
                    raise ValueError("body length outside limits")
                payload = json.loads(self.rfile.read(length))
                result = desk.operate(name, payload)
            except (ValueError, KeyError, TypeError) as error:
                self.reply(400, {"error": str(error)})
                return
            self.reply(200, result)

        def log_message(self, format, *args):
            return

    return ThreadingHTTPServer((host, port), Handler)
