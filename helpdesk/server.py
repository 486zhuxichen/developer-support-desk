import argparse
import json
import logging
import re
import sqlite3
from contextlib import closing
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if __package__:
    from .triage import suggest_next_step
else:
    from triage import suggest_next_step


ROOT = Path(__file__).resolve().parent
ASSETS = {
    "/": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
}
STATUSES = ("open", "in_progress", "resolved")
FIELD_LIMITS = {"title": 120, "description": 2000, "attempts": 1500}
TICKET_PATH = re.compile(r"/api/tickets/([1-9][0-9]{0,18})")
RECOMMENDATION_PATH = re.compile(TICKET_PATH.pattern + r"/recommendation")
MAX_TICKET_ID = 2**63 - 1
LOGGER = logging.getLogger("helpdesk")


def initialize(database):
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                attempts TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'in_progress', 'resolved'))
            )
        """)


class TicketHandler(BaseHTTPRequestHandler):
    timeout = 10

    def parse_request(self):
        if not super().parse_request():
            return False
        port = self.server.server_port
        suffix = "" if port == 80 else f":{port}"
        if self.headers.get("Host") in {f"127.0.0.1{suffix}", f"localhost{suffix}"}:
            return True
        self.fail(HTTPStatus.BAD_REQUEST, "请通过工单台的本机地址访问。")
        return False

    def connect_database(self):
        db = sqlite3.connect(f"{self.server.database.as_uri()}?mode=rw", uri=True)
        db.row_factory = sqlite3.Row
        return db

    def send_content(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, data):
        self.send_content(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json")

    def fail(self, status, message):
        self.send_json(status, {"error": message})

    def read_json(self):
        if self.headers.get_content_type() != "application/json":
            self.fail(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "请发送 JSON 数据。")
            return None
        length = self.headers.get("Content-Length", "")
        if not re.fullmatch(r"[0-9]{1,10}", length):
            self.fail(HTTPStatus.BAD_REQUEST, "请求缺少有效的数据长度。")
            return None
        if int(length) > 65536:
            self.fail(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "请求内容过长。")
            return None
        try:
            data = json.loads(self.rfile.read(int(length)).decode("utf-8"))
        except (UnicodeError, ValueError, RecursionError, TimeoutError):
            self.fail(HTTPStatus.BAD_REQUEST, "请求内容无法读取。")
            return None
        if not isinstance(data, dict):
            self.fail(HTTPStatus.BAD_REQUEST, "请输入有效的工单数据。")
            return None
        return data

    def do_GET(self):
        path = self.path.partition("?")[0]
        if path in ASSETS:
            filename, content_type = ASSETS[path]
            self.send_content(HTTPStatus.OK, (ROOT / "web" / filename).read_bytes(), content_type)
        elif path == "/healthz":
            self.send_json(HTTPStatus.OK, {"status": "ok"})
        elif path in ("/readyz", "/api/tickets"):
            self.read_database(path)
        elif match := RECOMMENDATION_PATH.fullmatch(path):
            self.read_recommendation(int(match[1]))
        else:
            self.fail(HTTPStatus.NOT_FOUND, "找不到这个地址。")

    def read_database(self, path):
        try:
            with closing(self.connect_database()) as db:
                if path == "/readyz":
                    db.execute("SELECT id FROM tickets LIMIT 1").fetchone()
                    result = {"status": "ready"}
                else:
                    rows = db.execute("SELECT * FROM tickets ORDER BY id DESC").fetchall()
                    result = {"tickets": [dict(row) for row in rows]}
        except sqlite3.Error:
            self.database_unavailable()
            return
        self.send_json(HTTPStatus.OK, result)

    def read_recommendation(self, ticket_id):
        if ticket_id > MAX_TICKET_ID:
            self.fail(HTTPStatus.NOT_FOUND, "找不到这张工单。")
            return
        try:
            with closing(self.connect_database()) as db:
                ticket = db.execute(
                    "SELECT title, description, attempts FROM tickets WHERE id = ?",
                    (ticket_id,),
                ).fetchone()
        except sqlite3.Error:
            self.database_unavailable()
            return
        if ticket is None:
            self.fail(HTTPStatus.NOT_FOUND, "找不到这张工单。")
            return
        self.send_json(HTTPStatus.OK, suggest_next_step(**dict(ticket)))

    def database_unavailable(self):
        LOGGER.exception("SQLite operation failed")
        self.fail(HTTPStatus.SERVICE_UNAVAILABLE, "工单数据库暂时无法访问。")

    def do_POST(self):
        if self.path.partition("?")[0] != "/api/tickets":
            self.fail(HTTPStatus.NOT_FOUND, "找不到这个地址。")
            return
        data = self.read_json()
        if data is None:
            return
        fields = {}
        for name, limit in FIELD_LIMITS.items():
            value = data.get(name, "")
            if not isinstance(value, str) or len(value.strip()) > limit:
                self.fail(HTTPStatus.BAD_REQUEST, "工单内容超出表单限制。")
                return
            fields[name] = value.strip()
        if not fields["title"] or not fields["description"]:
            self.fail(HTTPStatus.BAD_REQUEST, "请填写标题和故障现象。")
            return
        try:
            for value in fields.values():
                value.encode("utf-8")
        except UnicodeEncodeError:
            self.fail(HTTPStatus.BAD_REQUEST, "工单包含无法保存的字符。")
            return
        try:
            with closing(self.connect_database()) as db, db:
                cursor = db.execute("""
                    INSERT INTO tickets (title, description, attempts)
                    VALUES (:title, :description, :attempts)
                """, fields)
                ticket_id = cursor.lastrowid
        except sqlite3.Error:
            self.database_unavailable()
            return
        self.send_json(HTTPStatus.CREATED, {"id": ticket_id})

    def do_PATCH(self):
        path = self.path.partition("?")[0]
        match = TICKET_PATH.fullmatch(path)
        if match is None or int(match[1]) > MAX_TICKET_ID:
            self.fail(HTTPStatus.NOT_FOUND, "找不到这张工单。")
            return
        data = self.read_json()
        if data is None:
            return
        status = data.get("status")
        if status not in STATUSES:
            self.fail(HTTPStatus.BAD_REQUEST, "请选择有效的工单状态。")
            return
        try:
            with closing(self.connect_database()) as db, db:
                cursor = db.execute("UPDATE tickets SET status = ? WHERE id = ?", (status, int(match[1])))
                exists = cursor.rowcount == 1
        except sqlite3.Error:
            self.database_unavailable()
            return
        if not exists:
            self.fail(HTTPStatus.NOT_FOUND, "找不到这张工单。")
            return
        self.send_json(HTTPStatus.OK, {"status": status})

    def log_request(self, code="-", size="-"):
        path = getattr(self, "path", "").partition("?")[0]
        if (
            path not in (*ASSETS, "/healthz", "/readyz", "/api/tickets")
            and not TICKET_PATH.fullmatch(path)
            and not RECOMMENDATION_PATH.fullmatch(path)
        ):
            path = "[unknown route]"
        LOGGER.info("%s %s %s", self.command, path, code)


def main():
    parser = argparse.ArgumentParser(description="在本机运行技术支持工单台")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--database", type=Path, default=ROOT / "tickets.sqlite3")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    database = args.database.resolve()
    with ThreadingHTTPServer(("127.0.0.1", args.port), TicketHandler) as server:
        initialize(database)
        server.database = database
        LOGGER.info("工单台 http://127.0.0.1:%d | 数据库 %s", server.server_port, database)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            LOGGER.info("工单台已停止")


if __name__ == "__main__":
    main()
