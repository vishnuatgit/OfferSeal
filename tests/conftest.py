import pytest
from fastapi.testclient import TestClient

from offerseal.proof.company import StaticCompanyFiles
from offerseal.web.app import create_app
from offerseal.web.demo import make_demo


@pytest.fixture()
def demo():
    return make_demo("demo.offerseal.test", None)


@pytest.fixture()
def client(demo, monkeypatch):
    monkeypatch.setenv("OFFERSEAL_RATE_LIMIT", "1000")
    return TestClient(create_app(files=StaticCompanyFiles({demo.domain: demo.file}), demo=demo))


@pytest.fixture()
def local_server():
    """A plain HTTP server on 127.0.0.1 serving fixed paths, for the relaxed (test-only) fetcher."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    servers = []

    def start(routes: dict[str, bytes]) -> str:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = routes.get(self.path)
                self.send_response(200 if body is not None else 404)
                self.send_header("Content-Length", str(len(body or b"")))
                self.end_headers()
                self.wfile.write(body or b"")

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield start
    for s in servers:
        s.shutdown()
