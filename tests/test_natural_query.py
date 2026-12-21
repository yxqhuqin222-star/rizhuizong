"""Regression coverage for retired query and broadcast routes."""
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import app


class RetiredEndpointsTest(unittest.TestCase):
    def test_retired_routes_return_404(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for path, method in [
                ("/api/query", "POST"),
                ("/api/broadcast-report", "POST"),
                ("/download/query", "GET"),
            ]:
                with self.subTest(path=path):
                    request = Request(
                        f"http://127.0.0.1:{server.server_port}{path}",
                        data=b"{}" if method == "POST" else None,
                        method=method,
                    )
                    with self.assertRaises(HTTPError) as caught:
                        urlopen(request, timeout=3)
                    self.assertEqual(caught.exception.code, 404)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
