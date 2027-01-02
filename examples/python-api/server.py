#!/usr/bin/env python3
"""The address API without Blood: Python's standard library and the rules in docs/CONTRACT.md."""
import json
import os
import signal
import sqlite3
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer

PATH, MAX_BYTES, MAX_BODY = "/v1/addresses", 80, 64 * 1024
WEB_ORIGIN = os.environ.get("WEB_ORIGIN", "http://localhost:8080").rstrip("/")
DATABASE = os.environ.get("DATABASE_PATH", "python-api.db")


def run(sql, *values):
    connection = sqlite3.connect(DATABASE)
    try:
        with connection:
            cursor = connection.execute(sql, values)
            return cursor.lastrowid if sql.startswith("INSERT") else cursor.fetchall()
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

    def handle_any(self):
        size = self.headers.get("Content-Length", "0")
        if "Transfer-Encoding" in self.headers or not size.isdecimal() or int(size) > MAX_BODY:
            self.close_connection = True  # The unread body must not count as the next request.
            return self.answer(413)
        body = self.rfile.read(int(size))
        # CORS hides the reply from other websites but would still run their request.
        if self.headers.get("Origin", WEB_ORIGIN) != WEB_ORIGIN:
            return self.answer(403)
        if self.command == "OPTIONS":
            return self.answer(204)
        try:
            if (self.command, self.path) == ("GET", "/healthz"):
                self.answer(200, "ok")
            elif (self.command, self.path) == ("GET", PATH):
                self.answer(200, [dict(zip(("id", "street", "city"), row)) for row in run("SELECT id, street, city FROM addresses ORDER BY id")])
            elif (self.command, self.path) == ("POST", PATH):
                self.answer(*self.add(body))
            else:
                self.answer(404)
        except sqlite3.Error as error:
            self.log_error("%s", error)
            self.answer(500)

    do_GET = do_POST = do_OPTIONS = handle_any

    def add(self, body):
        # An old browser may leave out Origin. It still asks first when the body is declared as JSON.
        if self.headers.get_content_type() != "application/json":
            return 415, None
        try:
            address = json.loads(body)
            new = {field: address[field] for field in ("street", "city")}
            why = check(new)
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return 422, None
        if why:
            return 422, why
        try:
            number = run("INSERT INTO addresses(street, city) VALUES(?, ?)", new["street"], new["city"])
        except sqlite3.IntegrityError:
            return 409, "Duplicate"
        return 201, {"id": number, **new}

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


class Server(ThreadingHTTPServer):
    def server_bind(self):
        # The inherited method also asks DNS for this machine's name, which takes seconds on some Macs.
        TCPServer.server_bind(self)


if __name__ == "__main__":
    run("CREATE TABLE IF NOT EXISTS addresses(id INTEGER PRIMARY KEY, street TEXT NOT NULL, city TEXT NOT NULL, UNIQUE(street, city))")
    with Server(("127.0.0.1", int(os.environ.get("PORT", "8081"))), Api) as server:
        for number in (signal.SIGINT, signal.SIGTERM):
            signal.signal(number, lambda *_: threading.Thread(target=server.shutdown).start())
        server.serve_forever()
