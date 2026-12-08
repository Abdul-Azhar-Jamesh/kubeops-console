"""HTTP boundary checks without requiring a local Kubernetes cluster."""

import base64
import socket
import threading
import unittest
from html.parser import HTMLParser
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import urlencode

from dashboard.main import Handler

TOKEN = "test-operator-token-0123456789abcdef"


class Forms(HTMLParser):
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "input" and attrs.get("name") == "csrf":
            self.csrf = attrs["value"]


class HTTPJourneyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.operator_token = TOKEN
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join(timeout=5)
        cls.server.server_close()

    def request(self, method, path, body=None, **headers):
        basic = base64.b64encode(("operator:" + TOKEN).encode()).decode()
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            connection.request(method, path, body=body, headers={
                "Host": "localhost:8000", "Authorization": "Basic " + basic,
                "Origin": "http://localhost:8000",
                "Content-Type": "application/x-www-form-urlencoded", **headers,
            })
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read().decode()
        finally:
            connection.close()

    def form(self):
        # Controls remain usable when a missing Deployment makes inspection unavailable.
        with patch("dashboard.main.snapshot", side_effect=OSError):
            status, headers, body = self.request("GET", "/")
        self.assertEqual(status, 503)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        parser = Forms()
        parser.feed(body)
        return {"csrf": parser.csrf, "action": "scale", "replicas": "2"}

    def test_login_form_submission_and_redirect(self):
        fields = self.form()
        with patch("dashboard.main.mutate") as mutate:
            status, headers, _ = self.request("POST", "/actions", urlencode(fields))
        self.assertEqual(status, 303)
        self.assertEqual(headers["Location"], "/")
        mutate.assert_called_once_with("scale", 2)

    def test_rejected_forms_cannot_mutate(self):
        fields = self.form()
        cases = [
            (urlencode({**fields, "csrf": "wrong"}), {}, 403),
            (urlencode(fields) + "&replicas=3", {}, 400),
            (urlencode({**fields, "extra": "x"}), {}, 400),
            (urlencode(fields), {"Origin": "http://example.com"}, 403),
            (urlencode(fields), {"Authorization": "Bearer wrong"}, 401),
            (urlencode(fields), {"Content-Type": "application/json"}, 400),
        ]
        with patch("dashboard.main.mutate") as mutate:
            for body, headers, expected in cases:
                with self.subTest(headers=headers, body=body):
                    self.assertEqual(self.request("POST", "/actions", body, **headers)[0], expected)
            mutate.assert_not_called()

    def test_ambiguous_and_truncated_bodies_are_rejected(self):
        for framing in ("Content-Length: 1\r\nContent-Length: 1", "Transfer-Encoding: chunked", "Content-Length: 100"):
            with self.subTest(framing=framing), patch("dashboard.main.mutate") as mutate:
                with socket.create_connection(("127.0.0.1", self.server.server_port), timeout=5) as connection:
                    connection.sendall(("POST /actions HTTP/1.0\r\nHost: localhost:8000\r\n" + framing + "\r\n\r\nx").encode())
                    connection.shutdown(socket.SHUT_WR)
                    self.assertIn(b" 400 ", connection.recv(4096).split(b"\r\n")[0])
                mutate.assert_not_called()
