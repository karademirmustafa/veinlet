#!/usr/bin/env python3
"""The address API without Blood: Python's standard library and the rules in docs/CONTRACT.md."""
import json
import os
import signal
import sqlite3
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PATH, MAX_BYTES, MAX_BODY = "/v1/addresses", 80, 64 * 1024
WEB_ORIGIN = os.environ.get("WEB_ORIGIN", "http://localhost:8080").rstrip("/")
DATABASE = os.environ.get("DATABASE_PATH", "python-api.db")


def run(sql, *values):
    connection = sqlite3.connect(DATABASE)
    try:
        with connection:
            return connection.execute(sql, values).fetchall()
    finally:
        connection.close()


def check(address):
    for field in ("street", "city"):
        if not address[field].strip(" \t\n\r\f"):
            return {"Missing": {"field": field}}
        if len(address[field].encode()) > MAX_BYTES:
            return {"TooLong": {"field": field, "max": MAX_BYTES}}


class Api(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 30

    def do_GET(self):
        if self.path == "/healthz":
            self.answer(200, "ok")
        elif self.path == PATH:
            self.answer(200, [dict(zip(("id", "street", "city"), row)) for row in run("SELECT id, street, city FROM addresses ORDER BY id")])
        else:
            self.answer(404)

    def do_POST(self):
        size = self.headers.get("Content-Length", "")
        if not size.isdecimal() or int(size) > MAX_BODY:
            self.close_connection = True
            return self.answer(411 if not size.isdecimal() else 413)
        body = self.rfile.read(int(size))
        if self.path != PATH:
            return self.answer(404)
        # CORS hides the reply from other websites but would still run their request.
        if self.headers.get("Origin", WEB_ORIGIN) != WEB_ORIGIN:
            return self.answer(403)
        # An old browser may leave out Origin. It still asks first when the body is declared as JSON.
        if self.headers.get_content_type() != "application/json":
            return self.answer(415)
        try:
            address = json.loads(body)
            new = {field: address[field] for field in ("street", "city")}
            why = check(new)
        except (ValueError, KeyError, TypeError, AttributeError):
            return self.answer(422)
        if why:
            return self.answer(422, why)
        try:
            (number,), = run("INSERT INTO addresses(street, city) VALUES(?, ?) RETURNING id", new["street"], new["city"])
        except sqlite3.IntegrityError:
            return self.answer(409, "Duplicate")
        self.answer(201, {"id": number, **new})

    def do_OPTIONS(self):
        self.answer(204)

    def answer(self, status, value=None):
        body = b"" if value is None else json.dumps(value).encode()
        self.send_response(status)
        if self.headers.get("Origin") == WEB_ORIGIN:
            self.send_header("Access-Control-Allow-Origin", WEB_ORIGIN)
            if self.command == "OPTIONS":
                self.send_header("Access-Control-Allow-Methods", "GET, POST")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Vary", "Origin")
        if status != 204:
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    run("CREATE TABLE IF NOT EXISTS addresses(id INTEGER PRIMARY KEY, street TEXT NOT NULL, city TEXT NOT NULL, UNIQUE(street, city))")
    with ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT", "8081"))), Api) as server:
        signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
        server.serve_forever()
