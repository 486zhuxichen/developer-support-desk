import json
import tempfile
import threading
import unittest
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

from helpdesk.server import TicketHandler, initialize


@contextmanager
def local_server(database):
    initialize(database)
    with ThreadingHTTPServer(("127.0.0.1", 0), TicketHandler) as server:
        server.database = database
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join()


def request(server, method, path, payload=None):
    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    try:
        conn.request(method, path, body=body, headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        return response.status, json.loads(response.read())
    finally:
        conn.close()


class TicketLifecycleTests(unittest.TestCase):
    def test_create_recommend_update_and_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "demo.sqlite3"
            with local_server(database) as server:
                self.assertEqual(request(server, "GET", "/readyz"), (200, {"status": "ready"}))
                status, ticket = request(server, "POST", "/api/tickets", {
                    "title": "VS Code 终端无法启动",
                    "description": "ConPTY 启动失败",
                    "attempts": "切换到 CMD",
                })
                self.assertEqual(status, 201)
                route = f"/api/tickets/{ticket['id']}"
                status, advice = request(server, "GET", route + "/recommendation")
                self.assertEqual(status, 200)
                self.assertEqual(advice["next_step"]["id"], "collect_trace_logs")
                self.assertEqual(request(server, "PATCH", route, {"status": "resolved"}),
                                 (200, {"status": "resolved"}))
            with local_server(database) as restarted:
                status, payload = request(restarted, "GET", "/api/tickets")
                self.assertEqual(status, 200)
                self.assertEqual([(r["id"], r["status"]) for r in payload["tickets"]],
                                 [(ticket["id"], "resolved")])
