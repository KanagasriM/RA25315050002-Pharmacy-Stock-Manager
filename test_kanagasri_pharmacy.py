"""Unit and web integration tests for Kanagasri Medical."""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.dont_write_bytecode = True

import kanagasri_pharmacy as kp
from web_portal import create_app


class KanagasriPharmacyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.today = date(2026, 12, 30)
        self.inventory = kp.create_initial_inventory(reference_date=self.today)
        self.sales: list[tuple] = []

    def test_unique_medicines_set_has_no_duplicates(self) -> None:
        unique_set = kp.build_unique_medicines_set(self.inventory)
        self.assertIsInstance(unique_set, set)
        paracetamol_matches = [n for n in unique_set if n.lower() == "paracetamol 500mg"]
        self.assertEqual(len(paracetamol_matches), 1)
        self.assertEqual(len(unique_set), 5)

    def test_add_and_sell_reduces_stock_and_triggers_low_stock_alert(self) -> None:
        code, med = kp.add_medicine_record(
            self.inventory,
            name="  azithromycin   500mg ",
            price=110.0,
            quantity=14,
            expiry=(self.today + timedelta(days=120)).isoformat(),
            threshold=10,
        )
        self.assertEqual(code, "KM107")
        self.assertEqual(med["name"], "azithromycin 500mg")

        ok, _msg, receipt, triggered = kp.sell_medicine_record(
            self.inventory,
            self.sales,
            code,
            5,
        )
        self.assertTrue(ok)
        self.assertTrue(triggered)
        self.assertIsInstance(receipt, tuple)
        self.assertEqual(self.inventory[code]["quantity"], 9)
        self.assertEqual(receipt[5], 550.0)

        alert_names = [a[0].lower() for a in kp.collect_low_stock_alerts(self.inventory)]
        self.assertIn("azithromycin 500mg", alert_names)

    def test_overselling_is_rejected_without_changing_stock(self) -> None:
        ok, msg, receipt, _ = kp.sell_medicine_record(self.inventory, self.sales, "KM103", 50)
        self.assertFalse(ok)
        self.assertIsNone(receipt)
        self.assertIn("Insufficient stock", msg)
        self.assertEqual(self.inventory["KM103"]["quantity"], 6)

    def test_expiry_check_and_dashboard_summary(self) -> None:
        exp_state, _ = kp.get_expiry_state(self.inventory["KM106"]["expiry"], self.today)
        soon_state, _ = kp.get_expiry_state(self.inventory["KM104"]["expiry"], self.today)
        valid_state, _ = kp.get_expiry_state(self.inventory["KM101"]["expiry"], self.today)
        self.assertEqual(exp_state, "EXPIRED")
        self.assertEqual(soon_state, "EXPIRING SOON")
        self.assertEqual(valid_state, "VALID")

        kp.sell_medicine_record(self.inventory, self.sales, "KM101", 2)
        summary = kp.compute_dashboard_summary(self.inventory, self.sales, self.today)
        self.assertEqual(summary["unique_medicines"], 5)
        self.assertEqual(summary["total_sales_count"], 1)
        self.assertEqual(summary["total_units_sold"], 2)
        self.assertEqual(summary["total_sales_revenue"], 50.0)
        self.assertEqual(summary["expired_batches"], 1)
        self.assertEqual(summary["expiring_soon_batches"], 1)

    def test_string_operations_and_search(self) -> None:
        self.assertEqual(kp.format_code(" km - 101 "), "KM-101")
        self.assertEqual(kp.truncate_label("Paracetamol Extra Strength 650mg", 15), "Paracetamol ...")
        matches = kp.search_medicines(self.inventory, "  PARA ")
        self.assertEqual([c for c, _m in matches], ["KM101", "KM102"])


class WebPortalIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        src_dir = Path(__file__).resolve().parent
        for filename in (
            "kanagasri_pharmacy.py",
            "test_kanagasri_pharmacy.py",
            "web_portal.py",
            "index.html",
            "styles.css",
            "app.js",
            "README.md",
        ):
            target = src_dir / filename
            if target.is_file():
                shutil.copy2(target, self.tmp_path / filename)

        self.app = create_app(base_dir=self.tmp_path, start_watcher=False)
        self.monitor = self.app.extensions["kanagasri_monitor"]
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_portal_assets_and_source_endpoint(self) -> None:
        for path, expected in [("/", 200), ("/styles.css", 200), ("/app.js", 200), ("/web_portal.py", 404)]:
            with self.client.get(path) as resp:
                self.assertEqual(resp.status_code, expected)

        with self.client.options("/api/medicines") as preflight:
            self.assertEqual(preflight.status_code, 204)
            self.assertEqual(preflight.headers.get("Access-Control-Allow-Origin"), "*")
            self.assertIn("POST", preflight.headers.get("Access-Control-Allow-Methods", ""))

        src = self.client.get("/api/source?file=kanagasri_pharmacy.py").get_json()
        self.assertEqual(src["file"], "kanagasri_pharmacy.py")
        self.assertTrue(src["py_info"]["syntax_ok"])
        self.assertGreater(len(src["rubric_map"]), 5)

    def test_web_add_sell_string_lab_and_live_execution_trace(self) -> None:
        add_res = self.client.post(
            "/api/medicines",
            json={"name": "Dolo 650", "price": 30, "quantity": 12, "expiry": "2027-10-15", "threshold": 10},
        )
        self.assertEqual(add_res.status_code, 201)
        code = add_res.get_json()["code"]

        sell_res = self.client.post("/api/sell", json={"code": code, "quantity": 4})
        self.assertEqual(sell_res.status_code, 201)
        sell_json = sell_res.get_json()
        self.assertTrue(sell_json["triggered_low_stock"])
        self.assertEqual(sell_json["state"]["data_structures"]["list_sales_ledger"]["length"], 1)

        lab_res = self.client.post("/api/string-lab", json={"text": "  dolo_650  "}).get_json()
        self.assertEqual(lab_res["clean_text"], "dolo 650")
        self.assertEqual(lab_res["format_code"], "DOLO_650")

        state = self.client.get("/api/state").get_json()
        functions = [ev["function"] for ev in state["activity_events"]]
        self.assertIn("sell_medicine_record", functions)
        self.assertIn("add_medicine_record", functions)

        clear_res = self.client.post("/api/clear")
        self.assertEqual(clear_res.status_code, 200)
        cleared_state = clear_res.get_json()["state"]
        self.assertEqual(cleared_state["summary"]["total_batches"], 0)
        self.assertEqual(cleared_state["summary"]["unique_medicines"], 0)

        reset_res = self.client.post("/api/reset")
        self.assertEqual(reset_res.status_code, 200)
        self.assertGreater(reset_res.get_json()["state"]["summary"]["total_batches"], 0)

    def test_terminal_helpers_sync_into_web_portal(self) -> None:
        kp.terminal_clear(self.monitor.state_file)
        self.monitor.scan_workspace_changes()
        self.assertEqual(self.client.get("/api/state").get_json()["summary"]["total_batches"], 0)

        code, _rec = kp.terminal_add("Dolo 650", 30.0, 8, "2027-12-01", 10, self.monitor.state_file)
        self.monitor.scan_workspace_changes()
        synced = self.client.get("/api/state").get_json()
        self.assertEqual(synced["summary"]["total_batches"], 1)
        self.assertEqual(synced["medicines"][0]["code"], code)
        self.assertEqual(synced["low_stock_alerts"][0]["name"], "Dolo 650")

        ok_del, _msg = kp.terminal_delete(code, self.monitor.state_file)
        self.assertTrue(ok_del)
        self.monitor.scan_workspace_changes()
        self.assertEqual(self.client.get("/api/state").get_json()["summary"]["total_batches"], 0)

    def test_file_watcher_detects_live_code_edit_and_console_sync(self) -> None:
        py_file = self.tmp_path / "kanagasri_pharmacy.py"
        original_text = py_file.read_text(encoding="utf-8")
        py_file.write_text(original_text + "\n# Live presentation demo comment\n", encoding="utf-8")

        self.assertTrue(self.monitor.scan_workspace_changes())
        state = self.client.get("/api/state").get_json()
        self.assertEqual(state["module_status"]["reload_count"], 1)
        self.assertEqual(state["code_events"][0]["file"], "kanagasri_pharmacy.py")
        self.assertGreaterEqual(state["code_events"][0]["added"], 1)

        ext_inv, ext_sales, ext_events = kp.load_shared_state(self.monitor.state_file)
        kp.add_medicine_record(ext_inv, "Metformin 500mg", 40.0, 5, "2027-11-01", 10)
        kp.append_console_activity(
            ext_events,
            source="console",
            function_name="add_medicine_record",
            summary="Console added Metformin 500mg",
            concepts=["dict insert"],
        )
        kp.save_shared_state(ext_inv, ext_sales, ext_events, self.monitor.state_file)

        self.assertTrue(self.monitor.scan_workspace_changes())
        synced_state = self.client.get("/api/state").get_json()
        names = [m["name"] for m in synced_state["medicines"]]
        self.assertIn("Metformin 500mg", names)
        self.assertEqual(synced_state["activity_events"][0]["source"], "console")


if __name__ == "__main__":
    unittest.main(verbosity=2)
