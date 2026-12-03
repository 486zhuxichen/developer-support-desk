import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing, contextmanager
from http import HTTPStatus
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

from helpdesk.analysis import AnalysisUnavailable, DemoAnalyzer
from helpdesk.server import TicketHandler, initialize


EXAMPLE = {
    "title": "VS Code 终端无法启动",
    "description": "启动集成终端时报告 ConPTY 错误。",
    "attempts": "切换到 CMD 后仍无法启动。",
}
REVIEW = {
    "category": "terminal",
    "summary": "人工核对：VS Code 终端启动失败，切换 CMD 后故障仍在。",
    "missing_info": ["Terminal 和 Pty Host 日志"],
}


@contextmanager
def local_server(database, analyzer=None):
    initialize(database)
    with ThreadingHTTPServer(("127.0.0.1", 0), TicketHandler) as server:
        server.database = database
        server.analyzer = analyzer if analyzer is not None else DemoAnalyzer()
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join()


def request(server, method, path, payload=None):
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    try:
        connection.request(method, path, body=body, headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


class TimeoutAnalyzer(DemoAnalyzer):
    mode = "deepseek"
    model = "test-model"
    prompt_version = "test"

    def generate(self, ticket):
        raise AnalysisUnavailable("模型响应超时。", HTTPStatus.GATEWAY_TIMEOUT)


class TicketAnalysisTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.database = Path(folder) / "demo.sqlite3"

    def create_ticket(self, server):
        status, result = request(server, "POST", "/api/tickets", EXAMPLE)
        self.assertEqual(status, HTTPStatus.CREATED)
        return f"/api/tickets/{result['id']}"

    def generate(self, server, route):
        status, result = request(server, "POST", route + "/analyze", {})
        self.assertEqual(status, HTTPStatus.CREATED)
        return result["draft"]

    def test_confirmed_edits_and_ticket_status_survive_restart(self):
        with local_server(self.database) as server:
            route = self.create_ticket(server)
            self.assertEqual(request(server, "PATCH", route, {"status": "in_progress"})[0], 200)
            draft = self.generate(server, route)
            self.assertEqual(draft["analysis"]["category"], "terminal")
            self.assertEqual(draft["provider"], "demo")
            self.assertIsNone(request(server, "GET", route + "/analysis")[1]["confirmed"])

            payload = {"draft_id": draft["draft_id"], "analysis": REVIEW}
            status, response = request(server, "PUT", route + "/analysis", payload)
            self.assertEqual(status, HTTPStatus.OK)
            confirmed = response["confirmed"]
            self.assertEqual(confirmed["analysis"], REVIEW)
            self.assertEqual(request(server, "PUT", route + "/analysis", payload), (status, response))
        with local_server(self.database) as restarted:
            state = request(restarted, "GET", route + "/analysis")[1]
            self.assertIsNone(state["draft"])
            self.assertEqual(state["confirmed"], confirmed)
            self.assertEqual(request(restarted, "GET", "/api/tickets")[1]["tickets"][0]["status"], "in_progress")

    def test_stale_and_invalid_reviews_preserve_the_latest_draft(self):
        with local_server(self.database) as server:
            route = self.create_ticket(server)
            previous = self.generate(server, route)
            latest = self.generate(server, route)
            status, _ = request(server, "PUT", route + "/analysis", {
                "draft_id": previous["draft_id"], "analysis": REVIEW,
            })
            self.assertEqual(status, HTTPStatus.CONFLICT)
            status, _ = request(server, "PUT", route + "/analysis", {
                "draft_id": latest["draft_id"], "analysis": {**REVIEW, "summary": "  "},
            })
            self.assertEqual(status, HTTPStatus.BAD_REQUEST)
            state = request(server, "GET", route + "/analysis")[1]
            self.assertEqual(state["draft"], latest)
            self.assertIsNone(state["confirmed"])

    def test_model_timeout_leaves_confirmed_analysis_and_rules_available(self):
        with local_server(self.database) as server:
            route = self.create_ticket(server)
            draft = self.generate(server, route)
            status, result = request(server, "PUT", route + "/analysis", {
                "draft_id": draft["draft_id"], "analysis": REVIEW,
            })
            self.assertEqual(status, HTTPStatus.OK)
        with local_server(self.database, TimeoutAnalyzer()) as server:
            self.assertEqual(request(server, "POST", route + "/analyze", {})[0], HTTPStatus.GATEWAY_TIMEOUT)
            state = request(server, "GET", route + "/analysis")[1]
            self.assertEqual(state["confirmed"], result["confirmed"])
            self.assertIsNone(state["draft"])
            self.assertEqual(request(server, "GET", route + "/recommendation")[1]["next_step"]["id"],
                             "collect_trace_logs")
            self.assertEqual(request(server, "GET", "/readyz"), (200, {"status": "ready"}))

    def test_migrates_an_existing_ticket_database(self):
        with closing(sqlite3.connect(self.database)) as conn, conn:
            conn.execute("""
                CREATE TABLE tickets (
                    id INTEGER PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL,
                    attempts TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open'
                )
            """)
            conn.execute("INSERT INTO tickets (title, description, attempts) VALUES (:title, :description, :attempts)",
                         EXAMPLE)
        with local_server(self.database) as server:
            self.assertEqual(request(server, "GET", "/readyz"), (200, {"status": "ready"}))
            draft = self.generate(server, "/api/tickets/1")
            self.assertEqual(draft["analysis"]["category"], "terminal")
            self.assertEqual(request(server, "GET", "/api/tickets")[1]["tickets"][0]["title"], EXAMPLE["title"])
