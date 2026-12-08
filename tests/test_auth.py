import base64
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from dashboard.auth import authorized, load_token
from dashboard.main import Handler

TOKEN = "test-operator-token-0123456789abcdef"


class AuthTests(unittest.TestCase):
    def test_startup_requires_explicit_strong_configuration(self):
        for value in ("", "change-me", "short", " " + TOKEN, TOKEN + "\x00", TOKEN + "\tinside", TOKEN + "\ninside"):
            with self.subTest(value=value), patch("dashboard.auth.os.environ", {"KUBEOPS_OPERATOR_TOKEN": value}), self.assertRaises(ValueError):
                load_token()
        with patch.dict("os.environ", {"KUBEOPS_OPERATOR_TOKEN": TOKEN}):
            self.assertEqual(load_token(), TOKEN)

    def test_basic_and_bearer_credentials(self):
        self.assertTrue(authorized("Bearer " + TOKEN, TOKEN))
        basic = base64.b64encode(("operator:" + TOKEN).encode()).decode()
        self.assertTrue(authorized("Basic " + basic, TOKEN))
        for header in (None, "", "Basic !!!", "Bearer wrong", "Other " + TOKEN):
            self.assertFalse(authorized(header, TOKEN))
        self.assertFalse(authorized("Bearer " + TOKEN, None))

    def test_unauthenticated_requests_never_read_cluster_data(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.operator_token = TOKEN
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch("dashboard.main.snapshot") as snapshot, patch("dashboard.main.pod_logs") as logs:
                    for path in ("/", "/logs?pod=demo"):
                        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                        connection.request("GET", path, headers={"Host": "localhost:8000"})
                        response = connection.getresponse()
                        self.assertEqual(response.status, 401)
                        self.assertIn("Basic", response.getheader("WWW-Authenticate"))
                        response.read()
                        connection.close()
                    snapshot.assert_not_called()
                    logs.assert_not_called()
                with patch("dashboard.main.mutate") as mutate:
                    for headers, body in [
                        ({}, "action=scale&replicas=2&csrf=bad"),
                        ({"Authorization": "Bearer " + TOKEN}, "action=scale&replicas=2&csrf=bad"),
                        ({"Authorization": "Bearer " + TOKEN, "Origin": "http://localhost:8000"}, "action=scale&replicas=2&csrf=bad"),
                    ]:
                        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                        connection.request("POST", "/actions", body=body, headers={
                            "Host": "localhost:8000", "Content-Type": "application/x-www-form-urlencoded", **headers})
                        response = connection.getresponse()
                        self.assertIn(response.status, (401, 403))
                        response.read()
                        connection.close()
                    mutate.assert_not_called()
            finally:
                server.shutdown()
                thread.join(timeout=5)
