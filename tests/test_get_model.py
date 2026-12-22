"""tools/get_model.py download: throttling and server errors are tried again, other errors are not."""
import os
import sys
import unittest
from unittest import mock

from common import ENGINE

sys.path.insert(0, os.path.join(ENGINE, "tools"))
import get_model  # noqa: E402
import requests  # noqa: E402


def http(code, after=None):
    r = requests.Response()
    r.status_code = code
    if after:
        r.headers["Retry-After"] = after
    return requests.HTTPError(response=r)


class Download(unittest.TestCase):
    def run_with(self, outcomes):
        calls, slept = [], []
        def fetch(url, dst):
            calls.append(url)
            o = outcomes.pop(0)
            if o:
                raise o
        with mock.patch.object(get_model, "fetch", fetch), mock.patch("time.sleep", slept.append), \
                mock.patch("sys.stderr"):
            try:
                get_model.download("https://example.invalid/m", "/nonexistent")
                return len(calls), slept, None
            except Exception as e:
                return len(calls), slept, e

    def test_a_429_is_tried_again_after_its_retry_after(self):
        n, slept, err = self.run_with([http(429, "7"), None])
        self.assertEqual((n, slept, err), (2, [7], None))

    def test_server_errors_and_dropped_connections_back_off(self):
        n, slept, err = self.run_with([http(503), requests.ConnectionError(), None])
        self.assertEqual((n, slept, err), (3, [20, 40], None))

    def test_gives_up_after_three_tries(self):
        n, slept, err = self.run_with([http(429), http(429), http(429)])
        self.assertEqual((n, len(slept)), (3, 2))
        self.assertIsInstance(err, requests.HTTPError)

    def test_a_404_is_not_tried_again(self):
        n, slept, err = self.run_with([http(404)])
        self.assertEqual((n, slept), (1, []))
        self.assertIsInstance(err, requests.HTTPError)


if __name__ == "__main__":
    unittest.main()
