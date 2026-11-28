"""End-to-end integration tests for LiberoCore LMS database & REST API."""

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP_DIR)

import db
import server


class LMSTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory()
        db.DB_PATH = os.path.join(cls._tmp_dir.name, "test_library.db")
        db.init_db()
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.LMSRequestHandler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls._tmp_dir.cleanup()

    def _req(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_01_bootstrap_and_schema(self) -> None:
        code, boot = self._req("GET", "/api/bootstrap")
        self.assertEqual(code, 200)
        self.assertEqual(len(boot["branches"]), 3)
        self.assertGreaterEqual(boot["dashboard"]["kpis"]["total_titles"], 12)

        code, schema = self._req("GET", "/api/schema")
        self.assertEqual(code, 200)
        table_names = {t["name"] for t in schema["tables"]}
        self.assertIn("catalog_items", table_names)
        self.assertIn("item_copies", table_names)
        self.assertIn("purchase_orders", table_names)
        self.assertIn("serial_issues", table_names)
        self.assertEqual(len(table_names), 14)

    def test_02_catalog_and_circulation_lifecycle(self) -> None:
        # Create catalog item + initial copy
        code, created = self._req(
            "POST",
            "/api/catalog",
            {
                "title": "Database Internals",
                "author": "Petrov, Alex",
                "isbn_issn": "978-1492040347",
                "material_type": "Book",
                "call_number": "005.74 PET",
                "subjects": "Distributed Systems; Storage Engines",
                "branch_id": 1,
                "barcode": "LIB-90001",
            },
        )
        self.assertEqual(code, 201)

        # Checkout item to Elena Vance
        code, co = self._req(
            "POST",
            "/api/circulation/checkout",
            {"card_number": "PAT-2026-001", "barcode": "LIB-90001"},
        )
        self.assertEqual(code, 200)
        loan_id = co["loan_id"]

        # Place hold while checked out by Patron 3
        code, hold = self._req(
            "POST",
            "/api/holds",
            {"catalog_id": created["id"], "patron_id": 3, "pickup_branch_id": 1},
        )
        self.assertEqual(code, 201)

        # Renewal must be blocked while someone is waiting in queue
        code, ren_err = self._req("POST", "/api/circulation/renew", {"loan_id": loan_id})
        self.assertEqual(code, 400)
        self.assertIn("hold", ren_err["error"].lower())

        # Check in item -> should auto-promote waiting hold to Ready for Pickup
        code, ci = self._req("POST", "/api/circulation/checkin", {"barcode": "LIB-90001"})
        self.assertEqual(code, 200)
        self.assertTrue(ci["hold_assigned"])

    def test_03_acquisitions_auto_catalog(self) -> None:
        code, po = self._req(
            "POST",
            "/api/acquisitions/orders",
            {
                "title": "Systems Performance",
                "author": "Gregg, Brendan",
                "isbn_issn": "978-0136820154",
                "vendor_id": 2,
                "budget_id": 2,
                "branch_id": 2,
                "quantity": 2,
                "unit_price": 45.0,
            },
        )
        self.assertEqual(code, 201)
        po_id = po["id"]

        code, ord_res = self._req("POST", f"/api/acquisitions/orders/{po_id}/status", {"status": "Ordered"})
        self.assertEqual(code, 200)

        code, rec_res = self._req("POST", f"/api/acquisitions/orders/{po_id}/status", {"status": "Received & Cataloged"})
        self.assertEqual(code, 200)
        self.assertIn("auto-cataloged", rec_res["message"].lower())

        _, cat = self._req("GET", "/api/catalog?q=Systems+Performance")
        self.assertEqual(len(cat["items"]), 1)
        self.assertEqual(cat["items"][0]["total_copies"], 2)

    def test_04_serials_and_reports(self) -> None:
        _, ser = self._req("GET", "/api/serials")
        self.assertGreaterEqual(len(ser["subscriptions"]), 4)
        expected_issue = next(
            iss for sub in ser["subscriptions"] for iss in sub["issues"] if iss["status"] == "Expected"
        )
        code, act = self._req(
            "POST", f"/api/serials/issues/{expected_issue['id']}/action", {"action": "checkin"}
        )
        self.assertEqual(code, 200)

        code, rep = self._req("GET", "/api/reports")
        self.assertEqual(code, 200)
        self.assertTrue(len(rep["top_titles"]) > 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
