import csv
import os
import tempfile
import unittest
from unittest.mock import patch

from qdt import quera, reports


class SafetyTests(unittest.TestCase):
    def test_cookie_is_scoped_to_quera(self):
        with patch.object(quera, "load_cookie", return_value="sessionid=secret; csrftoken=token"):
            session = quera.get_authenticated_session()
        quera_request = session.prepare_request(quera.requests.Request("GET", "https://quera.org/"))
        foreign_request = session.prepare_request(quera.requests.Request("GET", "https://example.com/"))
        self.assertIn("sessionid=secret", quera_request.headers["Cookie"])
        self.assertNotIn("Cookie", foreign_request.headers)

    def test_csv_escapes_formulas_but_not_numeric_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "report.csv")
            reports.write_csv_report(path, [("name", "name"), ("delay", "delay")],
                                     [{"name": "  =1+1", "delay": -2}])
            with open(path, encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.reader(handle))
            self.assertEqual(rows[1], ["'=1+1", "-2"])

    def test_failed_replace_preserves_original_and_cleans_temp(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "cache.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("original")
            with patch.object(reports.os, "replace", side_effect=OSError("failed")):
                with self.assertRaises(OSError):
                    reports._save_cache(path, 1, {})
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "original")
            self.assertEqual(os.listdir(directory), ["cache.json"])


if __name__ == "__main__":
    unittest.main()
