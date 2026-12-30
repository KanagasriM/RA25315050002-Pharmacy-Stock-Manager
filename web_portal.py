"""
Kanagasri Medical - Real-Time Integrated Web Portal & Backend Telemetry Server
==============================================================================
Bridges kanagasri_pharmacy.py directly with a clean web UI:
  - Executes all inventory, unique-set, low-stock, expiry, and sales logic via
    kanagasri_pharmacy.py in real time.
  - Watches flat workspace files (*.py, *.html, *.css, *.js, README.md) and
    hot-reloads kanagasri_pharmacy.py via importlib.reload when code is edited.
  - Streams live code diffs, AST function outlines, data structure snapshots
    (dict, set, list, tuple), console runs, and test execution over SSE.
"""

from __future__ import annotations

import ast
import difflib
import importlib
import json
import os
import queue
import subprocess
import sys
import threading
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

# Keep the main folder strictly flat (zero __pycache__ subfolders)
sys.dont_write_bytecode = True

from flask import Flask, Response, jsonify, request, send_from_directory, stream_with_context

import kanagasri_pharmacy as kp

BASE_DIR = Path(__file__).resolve().parent
WATCHED_FILES = (
    "kanagasri_pharmacy.py",
    "test_kanagasri_pharmacy.py",
    "web_portal.py",
    "index.html",
    "styles.css",
    "app.js",
    "README.md",
)
SOURCE_FILES = (
    "kanagasri_pharmacy.py",
    "test_kanagasri_pharmacy.py",
    "web_portal.py",
    "README.md",
)


def _analyze_python_source(text: str) -> dict[str, Any]:
    """Inspect a Python source file using ast without executing arbitrary code."""
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return {
            "syntax_ok": False,
            "error": f"SyntaxError (line {exc.lineno}): {exc.msg}",
            "functions": [],
            "classes": [],
        }

    functions: list[dict[str, Any]] = []
    classes: list[dict[str, Any]] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            functions.append(
                {
                    "name": node.name,
                    "line": node.lineno,
                    "end_line": getattr(node, "end_lineno", node.lineno),
                    "args": [arg.arg for arg in node.args.args],
                }
            )
        elif isinstance(node, ast.ClassDef):
            classes.append(
                {
                    "name": node.name,
                    "line": node.lineno,
                    "end_line": getattr(node, "end_lineno", node.lineno),
                }
            )

    return {
        "syntax_ok": True,
        "error": None,
        "functions": functions,
        "classes": classes,
    }


def _build_rubric_map(functions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Map college assignment requirements dynamically to current line numbers."""
    by_name = {fn["name"]: fn for fn in functions}

    def span(name: str, fallback: str = "1") -> str:
        fn = by_name.get(name)
        return f"L{fn['line']}-L{fn['end_line']}" if fn else fallback

    return [
        {
            "requirement": "Menu-driven loop (if / elif / else + while)",
            "symbol": "run_console_app",
            "lines": span("run_console_app"),
            "detail": "Main console loop with options 0-9 and validated input prompts.",
        },
        {
            "requirement": "5+ String Operations (strip, replace, split, join, lower, upper, slicing, f-string)",
            "symbol": "clean_text / format_code / truncate_label",
            "lines": f"{span('clean_text')} & {span('format_code')}",
            "detail": "8 string methods applied to medicine names, batch codes, dates, and tables.",
        },
        {
            "requirement": "Set (Unique medicines without duplicates)",
            "symbol": "build_unique_medicines_set",
            "lines": span("build_unique_medicines_set"),
            "detail": "Deduplicates batch names case-insensitively into a Python set.",
        },
        {
            "requirement": "Dictionary, List & Tuple",
            "symbol": "inventory (dict), sales_ledger (list), receipt (tuple)",
            "lines": f"{span('create_initial_inventory')} & {span('sell_medicine_record')}",
            "detail": "Batch dict storage, chronological sales list, and immutable receipt tuples.",
        },
        {
            "requirement": "Arithmetic, Comparison & Logical Operators",
            "symbol": "sell_medicine_record / get_stock_status",
            "lines": f"{span('sell_medicine_record')} & {span('get_stock_status')}",
            "detail": "Stock subtraction, bill multiplication, threshold <=, and compound and/or checks.",
        },
        {
            "requirement": "Extra Feature 1: Expiry Date Check (<= 30 days)",
            "symbol": "get_expiry_state / handle_expiry_report",
            "lines": span("get_expiry_state"),
            "detail": "Classifies batches into EXPIRED, EXPIRING SOON, or VALID.",
        },
        {
            "requirement": "Extra Feature 2: Stock Valuation & Sales Dashboard",
            "symbol": "compute_dashboard_summary",
            "lines": span("compute_dashboard_summary"),
            "detail": "Computes inventory value, average unit price, units sold, and revenue.",
        },
    ]


class LiveBackendMonitor:
    """Thread-safe coordinator holding pharmacy state, file diffs, and SSE subscribers."""

    def __init__(self, base_dir: Path = BASE_DIR) -> None:
        self.base_dir = base_dir
        self.state_file = (
            kp.LIVE_STATE_FILE
            if base_dir == BASE_DIR
            else base_dir / "kanagasri_live_state.json"
        )
        self.lock = threading.RLock()
        self.subscribers: list[queue.Queue[str]] = []

        self.inventory, self.sales_ledger, self.activity_events = kp.load_shared_state(
            self.state_file
        )
        if not self.state_file.exists():
            kp.save_shared_state(
                self.inventory,
                self.sales_ledger,
                self.activity_events,
                self.state_file,
            )

        self.code_events: list[dict[str, Any]] = []
        self.file_snapshots: dict[str, dict[str, Any]] = {}
        self.last_state_text: str = self._read_state_text()
        self.last_test_result: dict[str, Any] | None = None
        self.module_status: dict[str, Any] = {
            "module": "kanagasri_pharmacy.py",
            "reload_count": 0,
            "last_reloaded_at": datetime.now().strftime("%H:%M:%S"),
            "syntax_ok": True,
            "error": None,
        }

        self._initialize_file_snapshots()
        self._push_activity(
            source="system",
            kind="startup",
            function_name="create_app",
            summary="Connected website to kanagasri_pharmacy.py and started live backend watcher",
            concepts=["importlib", "ast", "difflib", "SSE"],
            duration_ms=0.0,
        )

    def _read_state_text(self) -> str:
        try:
            return self.state_file.read_text(encoding="utf-8")
        except OSError:
            return ""

    def _initialize_file_snapshots(self) -> None:
        for filename in WATCHED_FILES:
            path = self.base_dir / filename
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            stat = path.stat()
            py_info = _analyze_python_source(text) if filename.endswith(".py") else None
            self.file_snapshots[filename] = {
                "mtime_ns": stat.st_mtime_ns,
                "size": stat.st_size,
                "lines": len(text.splitlines()),
                "text": text,
                "py_info": py_info,
                "updated_at": datetime.fromtimestamp(stat.st_mtime).strftime("%H:%M:%S"),
            }
            if filename == "kanagasri_pharmacy.py" and py_info is not None:
                self.module_status["syntax_ok"] = py_info["syntax_ok"]
                self.module_status["error"] = py_info["error"]

    def _push_activity(
        self,
        source: str,
        kind: str,
        function_name: str,
        summary: str,
        concepts: list[str],
        duration_ms: float = 0.0,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        event = {
            "id": f"evt-{int(time.time() * 1000)}-{len(self.activity_events)}",
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "iso_time": datetime.now().isoformat(timespec="seconds"),
            "source": source,
            "kind": kind,
            "function": function_name,
            "summary": summary,
            "concepts": concepts,
            "duration_ms": round(duration_ms, 2),
            "details": details or {},
        }
        self.activity_events.insert(0, event)
        del self.activity_events[45:]
        return event

    def _persist_locked(self) -> None:
        kp.save_shared_state(
            self.inventory,
            self.sales_ledger,
            self.activity_events,
            self.state_file,
        )
        self.last_state_text = self._read_state_text()

    def _broadcast(self, event_name: str, payload: dict[str, Any]) -> None:
        message = f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"
        with self.lock:
            dead: list[queue.Queue[str]] = []
            for sub in self.subscribers:
                try:
                    sub.put_nowait(message)
                except queue.Full:
                    dead.append(sub)
            for item in dead:
                if item in self.subscribers:
                    self.subscribers.remove(item)

    def subscribe(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=40)
        with self.lock:
            self.subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[str]) -> None:
        with self.lock:
            if q in self.subscribers:
                self.subscribers.remove(q)

    def scan_workspace_changes(self) -> bool:
        """
        Inspect watched workspace files and shared state JSON for external edits.
        Returns True if any code, file, or console state changed.
        """
        changed = False
        with self.lock:
            # 1. Check watched source/UI files for live coding updates
            for filename in WATCHED_FILES:
                path = self.base_dir / filename
                if not path.is_file():
                    continue
                stat = path.stat()
                prev = self.file_snapshots.get(filename)
                if prev and prev["mtime_ns"] == stat.st_mtime_ns:
                    continue

                new_text = path.read_text(encoding="utf-8", errors="replace")
                if prev and prev["text"] == new_text:
                    prev["mtime_ns"] = stat.st_mtime_ns
                    continue

                changed = True
                old_lines = prev["text"].splitlines() if prev else []
                new_lines = new_text.splitlines()
                diff_lines = list(
                    difflib.unified_diff(
                        old_lines,
                        new_lines,
                        fromfile=f"{filename} (before)",
                        tofile=f"{filename} (saved)",
                        lineterm="",
                        n=2,
                    )
                )
                added = sum(
                    1 for line in diff_lines if line.startswith("+") and not line.startswith("+++")
                )
                removed = sum(
                    1 for line in diff_lines if line.startswith("-") and not line.startswith("---")
                )

                py_info = _analyze_python_source(new_text) if filename.endswith(".py") else None
                self.file_snapshots[filename] = {
                    "mtime_ns": stat.st_mtime_ns,
                    "size": stat.st_size,
                    "lines": len(new_lines),
                    "text": new_text,
                    "py_info": py_info,
                    "updated_at": datetime.fromtimestamp(stat.st_mtime).strftime("%H:%M:%S"),
                }

                summary = f"Saved {filename} (+{added}/-{removed} lines)"
                kind = "code_change"
                concepts = ["file watcher", "difflib", f"+{added}/-{removed} lines"]

                if filename == "kanagasri_pharmacy.py" and py_info is not None:
                    self.module_status["syntax_ok"] = py_info["syntax_ok"]
                    self.module_status["error"] = py_info["error"]
                    if py_info["syntax_ok"]:
                        try:
                            importlib.reload(kp)
                            self.module_status["reload_count"] += 1
                            self.module_status["last_reloaded_at"] = datetime.now().strftime("%H:%M:%S")
                            summary = (
                                f"Hot-reloaded kanagasri_pharmacy.py "
                                f"(+{added}/-{removed} lines, #{self.module_status['reload_count']})"
                            )
                            concepts.append("importlib.reload")
                        except Exception as exc:
                            self.module_status["syntax_ok"] = False
                            self.module_status["error"] = str(exc)
                            kind = "syntax_error"
                            summary = f"Reload error in {filename}: {exc}"
                    else:
                        kind = "syntax_error"
                        summary = f"Syntax check failed in {filename}: {py_info['error']}"

                code_event = {
                    "id": f"code-{int(time.time() * 1000)}",
                    "timestamp": datetime.now().strftime("%H:%M:%S"),
                    "file": filename,
                    "added": added,
                    "removed": removed,
                    "lines": len(new_lines),
                    "syntax_ok": py_info["syntax_ok"] if py_info else True,
                    "error": py_info["error"] if py_info else None,
                    "diff_preview": "\n".join(diff_lines[:40]),
                }
                self.code_events.insert(0, code_event)
                del self.code_events[25:]

                self._push_activity(
                    source="editor",
                    kind=kind,
                    function_name=filename,
                    summary=summary,
                    concepts=concepts,
                    details={"added": added, "removed": removed},
                )

            # 2. Check kanagasri_live_state.json for external console execution
            current_state_text = self._read_state_text()
            if current_state_text and current_state_text != self.last_state_text:
                self.last_state_text = current_state_text
                ext_inv, ext_sales, ext_events = kp.load_shared_state(self.state_file)
                self.inventory = ext_inv
                self.sales_ledger = ext_sales
                if ext_events:
                    known_ids = {ev["id"] for ev in self.activity_events}
                    for ev in reversed(ext_events):
                        if ev.get("id") not in known_ids:
                            self.activity_events.insert(0, ev)
                            known_ids.add(ev["id"])
                    del self.activity_events[45:]
                changed = True

        if changed:
            self._broadcast("state_update", self.build_state_payload())
        return changed

    def build_state_payload(self) -> dict[str, Any]:
        """Build complete live pharmacy & backend telemetry payload."""
        with self.lock:
            today = date.today()
            unique_set = kp.build_unique_medicines_set(self.inventory)
            low_alerts = kp.collect_low_stock_alerts(self.inventory)
            summary = kp.compute_dashboard_summary(self.inventory, self.sales_ledger, today)

            medicines: list[dict[str, Any]] = []
            expiry_flagged: list[dict[str, Any]] = []
            for code, rec in sorted(self.inventory.items()):
                exp_state, days_left = kp.get_expiry_state(rec["expiry"], today)
                status = kp.get_stock_status(rec, today)
                row = {
                    "code": code,
                    "name": kp.clean_text(rec["name"]),
                    "normalized_name": kp.normalize_key(rec["name"]),
                    "price": float(rec["price"]),
                    "quantity": int(rec["quantity"]),
                    "expiry": rec["expiry"],
                    "threshold": int(rec["threshold"]),
                    "status": status,
                    "expiry_state": exp_state,
                    "days_left": days_left,
                    "is_low_stock": rec["quantity"] <= rec["threshold"],
                    "is_out_of_stock": rec["quantity"] == 0,
                }
                medicines.append(row)
                if exp_state in ("EXPIRED", "EXPIRING SOON"):
                    expiry_flagged.append(row)

            expiry_flagged.sort(key=lambda item: item["days_left"])

            unique_items: list[dict[str, Any]] = []
            for display_name in sorted(unique_set, key=str.lower):
                key = kp.normalize_key(display_name)
                batches = [m for m in medicines if m["normalized_name"] == key]
                total_qty = sum(b["quantity"] for b in batches)
                min_thresh = min((b["threshold"] for b in batches), default=kp.STATUS_RULES[0])
                earliest_exp = min((b["expiry"] for b in batches), default="")
                prices = [b["price"] for b in batches]
                unique_items.append(
                    {
                        "display_name": display_name,
                        "normalized_name": key,
                        "total_quantity": total_qty,
                        "batch_count": len(batches),
                        "min_price": min(prices) if prices else 0.0,
                        "max_price": max(prices) if prices else 0.0,
                        "earliest_expiry": earliest_exp,
                        "threshold": min_thresh,
                        "is_low_stock": total_qty <= min_thresh,
                        "is_out_of_stock": total_qty == 0,
                    }
                )

            sales_rows = [
                {
                    "receipt_no": r[0],
                    "batch_code": r[1],
                    "medicine_name": r[2],
                    "quantity_sold": r[3],
                    "unit_price": r[4],
                    "total_amount": r[5],
                    "sold_at": r[6],
                }
                for r in reversed(self.sales_ledger)
            ]

            watched_summary = [
                {
                    "name": name,
                    "lines": snap["lines"],
                    "size": snap["size"],
                    "updated_at": snap["updated_at"],
                    "syntax_ok": snap["py_info"]["syntax_ok"] if snap["py_info"] else True,
                    "error": snap["py_info"]["error"] if snap["py_info"] else None,
                    "function_count": len(snap["py_info"]["functions"]) if snap["py_info"] else 0,
                }
                for name, snap in self.file_snapshots.items()
            ]

            latest_receipt = list(self.sales_ledger[-1]) if self.sales_ledger else None

            return {
                "server_time": datetime.now().strftime("%H:%M:%S"),
                "python_version": sys.version.split()[0],
                "module_status": dict(self.module_status),
                "summary": summary,
                "medicines": medicines,
                "unique_medicines": unique_items,
                "low_stock_alerts": [
                    {
                        "name": name,
                        "label": label,
                        "total_quantity": total_qty,
                        "threshold": thresh,
                    }
                    for name, label, total_qty, thresh in low_alerts
                ],
                "expiry_flagged": expiry_flagged,
                "sales_ledger": sales_rows,
                "activity_events": list(self.activity_events),
                "code_events": list(self.code_events),
                "watched_files": watched_summary,
                "last_test_result": self.last_test_result,
                "data_structures": {
                    "dict_inventory": {
                        "type": "dict[str, dict]",
                        "length": len(self.inventory),
                        "value": self.inventory,
                    },
                    "set_unique_medicines": {
                        "type": "set[str]",
                        "length": len(unique_set),
                        "items": sorted(unique_set, key=str.lower),
                        "repr_text": repr(set(sorted(unique_set, key=str.lower))),
                    },
                    "list_sales_ledger": {
                        "type": "list[tuple]",
                        "length": len(self.sales_ledger),
                        "items": [list(r) for r in self.sales_ledger],
                    },
                    "tuples_constants": {
                        "STOCK_HEADERS": list(kp.STOCK_HEADERS),
                        "STATUS_RULES": list(kp.STATUS_RULES),
                        "latest_receipt_tuple": latest_receipt,
                    },
                },
            }


def _validate_medicine_fields(payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    name = kp.clean_text(str(payload.get("name", "")))
    if not name:
        return None, "Medicine name is required."

    try:
        price = round(float(payload.get("price", "")), 2)
        if price < 0:
            return None, "Price must be 0 or higher."
    except (TypeError, ValueError):
        return None, "Enter a valid numeric price."

    raw_qty = payload.get("quantity")
    try:
        if isinstance(raw_qty, bool) or raw_qty is None or str(raw_qty).strip() == "":
            raise ValueError
        qty_float = float(str(raw_qty))
        if not qty_float.is_integer() or qty_float < 0:
            return None, "Quantity must be a whole number (0 or higher)."
        quantity = int(qty_float)
    except ValueError:
        return None, "Quantity must be a whole number (0 or higher)."

    expiry_raw = str(payload.get("expiry", "")).strip()
    parts = expiry_raw.split("-")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None, "Enter a valid expiry date (YYYY-MM-DD)."
    try:
        expiry = date(int(parts[0]), int(parts[1]), int(parts[2])).isoformat()
    except ValueError:
        return None, "Enter a valid calendar date (YYYY-MM-DD)."

    raw_thresh = payload.get("threshold", kp.STATUS_RULES[0])
    try:
        if raw_thresh is None or str(raw_thresh).strip() == "":
            threshold = kp.STATUS_RULES[0]
        else:
            t_float = float(str(raw_thresh))
            if not t_float.is_integer() or t_float < 0:
                return None, "Low-stock threshold must be a whole number (0 or higher)."
            threshold = int(t_float)
    except ValueError:
        return None, "Low-stock threshold must be a whole number (0 or higher)."

    return {
        "name": name,
        "price": price,
        "quantity": quantity,
        "expiry": expiry,
        "threshold": threshold,
    }, None


def create_app(
    base_dir: Path = BASE_DIR,
    start_watcher: bool = True,
) -> Flask:
    """Create the Kanagasri Medical real-time integrated Flask application."""
    app = Flask(__name__, static_folder=None)
    app.url_map.strict_slashes = False
    monitor = LiveBackendMonitor(base_dir=base_dir)
    app.extensions["kanagasri_monitor"] = monitor

    if start_watcher:
        def _watch_loop() -> None:
            while True:
                time.sleep(0.3)
                try:
                    monitor.scan_workspace_changes()
                except Exception:
                    pass

        watcher_thread = threading.Thread(target=_watch_loop, daemon=True)
        watcher_thread.start()

    @app.before_request
    def handle_cors_preflight():
        if request.method == "OPTIONS":
            return ("", 204)

    @app.after_request
    def add_response_headers(response):
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type"
        if response.mimetype != "text/event-stream":
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
        return response

    # --- Explicit flat asset routes ---

    @app.get("/")
    def serve_index():
        return send_from_directory(base_dir, "index.html")

    @app.get("/styles.css")
    def serve_styles():
        return send_from_directory(base_dir, "styles.css", mimetype="text/css")

    @app.get("/app.js")
    def serve_script():
        return send_from_directory(base_dir, "app.js", mimetype="application/javascript")

    # --- Real-Time SSE Stream & API ---

    @app.get("/api/stream")
    def stream_events():
        sub_queue = monitor.subscribe()

        @stream_with_context
        def event_stream():
            try:
                initial = monitor.build_state_payload()
                yield f"event: state_update\ndata: {json.dumps(initial)}\n\n"
                while True:
                    try:
                        msg = sub_queue.get(timeout=15)
                        yield msg
                    except queue.Empty:
                        yield ": keepalive\n\n"
            finally:
                monitor.unsubscribe(sub_queue)

        return Response(
            event_stream(),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/state")
    def get_state():
        return jsonify(monitor.build_state_payload())

    @app.post("/api/medicines")
    def add_medicine():
        payload = request.get_json(silent=True) or {}
        cleaned, error = _validate_medicine_fields(payload)
        if error or cleaned is None:
            return jsonify({"error": error or "Invalid medicine details."}), 400

        t0 = time.perf_counter()
        with monitor.lock:
            code, record = kp.add_medicine_record(
                monitor.inventory,
                cleaned["name"],
                cleaned["price"],
                cleaned["quantity"],
                cleaned["expiry"],
                cleaned["threshold"],
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000
            monitor._push_activity(
                source="web",
                kind="execution",
                function_name="add_medicine_record",
                summary=f"Added batch {code}: {record['name']} ({record['quantity']} units)",
                concepts=["dict insert", "str.split/join", "set rebuild"],
                duration_ms=elapsed_ms,
                details={"batch_code": code, "price": record["price"], "quantity": record["quantity"]},
            )
            monitor._persist_locked()
            state_payload = monitor.build_state_payload()

        monitor._broadcast("state_update", state_payload)
        return jsonify({"code": code, "record": record, "state": state_payload}), 201

    @app.put("/api/medicines/<code>")
    def update_medicine(code: str):
        batch_code = kp.format_code(code)
        payload = request.get_json(silent=True) or {}
        cleaned, error = _validate_medicine_fields(payload)
        if error or cleaned is None:
            return jsonify({"error": error or "Invalid medicine details."}), 400

        t0 = time.perf_counter()
        with monitor.lock:
            if batch_code not in monitor.inventory:
                return jsonify({"error": f"Batch code '{batch_code}' not found."}), 404
            monitor.inventory[batch_code].update(cleaned)
            elapsed_ms = (time.perf_counter() - t0) * 1000
            monitor._push_activity(
                source="web",
                kind="execution",
                function_name="update_medicine_batch",
                summary=f"Updated batch {batch_code}: {cleaned['name']} (qty {cleaned['quantity']})",
                concepts=["dict update", "comparison <= threshold", "set rebuild"],
                duration_ms=elapsed_ms,
                details={"batch_code": batch_code, "quantity": cleaned["quantity"]},
            )
            monitor._persist_locked()
            state_payload = monitor.build_state_payload()

        monitor._broadcast("state_update", state_payload)
        return jsonify({"code": batch_code, "state": state_payload})

    @app.delete("/api/medicines/<code>")
    def delete_medicine(code: str):
        batch_code = kp.format_code(code)
        t0 = time.perf_counter()
        with monitor.lock:
            if batch_code not in monitor.inventory:
                return jsonify({"error": f"Batch code '{batch_code}' not found."}), 404
            removed = monitor.inventory.pop(batch_code)
            elapsed_ms = (time.perf_counter() - t0) * 1000
            monitor._push_activity(
                source="web",
                kind="execution",
                function_name="inventory.pop",
                summary=f"Deleted batch {batch_code} ({removed['name']})",
                concepts=["dict.pop()", "set rebuild"],
                duration_ms=elapsed_ms,
                details={"batch_code": batch_code},
            )
            monitor._persist_locked()
            state_payload = monitor.build_state_payload()

        monitor._broadcast("state_update", state_payload)
        return jsonify({"deleted": batch_code, "state": state_payload})

    @app.post("/api/sell")
    def sell_medicine():
        payload = request.get_json(silent=True) or {}
        batch_code = kp.format_code(str(payload.get("code", "")))
        raw_qty = payload.get("quantity")
        try:
            if isinstance(raw_qty, bool) or raw_qty is None or str(raw_qty).strip() == "":
                raise ValueError
            qty_float = float(str(raw_qty))
            if not qty_float.is_integer():
                raise ValueError
            sell_qty = int(qty_float)
        except ValueError:
            return jsonify({"error": "Enter a whole number quantity greater than 0."}), 400

        t0 = time.perf_counter()
        with monitor.lock:
            ok, msg, receipt, triggered_alert = kp.sell_medicine_record(
                monitor.inventory,
                monitor.sales_ledger,
                batch_code,
                sell_qty,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000
            if not ok:
                return jsonify({"error": msg}), 400

            monitor._push_activity(
                source="web",
                kind="execution",
                function_name="sell_medicine_record",
                summary=msg,
                concepts=["tuple receipt", "arithmetic (-, *)", "logical and/not", "low-stock trigger"],
                duration_ms=elapsed_ms,
                details={
                    "receipt": receipt[0] if receipt else None,
                    "triggered_low_stock": triggered_alert,
                },
            )
            monitor._persist_locked()
            state_payload = monitor.build_state_payload()

        monitor._broadcast("state_update", state_payload)
        return jsonify(
            {
                "message": msg,
                "receipt": list(receipt) if receipt else None,
                "triggered_low_stock": triggered_alert,
                "state": state_payload,
            }
        ), 201

    @app.post("/api/clear")
    def clear_all_stock():
        t0 = time.perf_counter()
        with monitor.lock:
            monitor.inventory = {}
            monitor.sales_ledger = []
            elapsed_ms = (time.perf_counter() - t0) * 1000
            monitor._push_activity(
                source="web",
                kind="execution",
                function_name="inventory.clear",
                summary="Cleared all stock batches and sales ledger",
                concepts=["dict.clear()", "list.clear()", "set update"],
                duration_ms=elapsed_ms,
            )
            monitor._persist_locked()
            state_payload = monitor.build_state_payload()

        monitor._broadcast("state_update", state_payload)
        return jsonify({"state": state_payload})

    @app.post("/api/reset")
    def reset_demo_data():
        t0 = time.perf_counter()
        with monitor.lock:
            monitor.inventory = kp.create_initial_inventory()
            monitor.sales_ledger = []
            elapsed_ms = (time.perf_counter() - t0) * 1000
            monitor._push_activity(
                source="web",
                kind="execution",
                function_name="create_initial_inventory",
                summary="Reset Kanagasri Medical sample dataset to initial batches",
                concepts=["dict literal", "date timedelta", "list reset"],
                duration_ms=elapsed_ms,
            )
            monitor._persist_locked()
            state_payload = monitor.build_state_payload()

        monitor._broadcast("state_update", state_payload)
        return jsonify({"state": state_payload})

    @app.post("/api/string-lab")
    def run_string_lab():
        payload = request.get_json(silent=True) or {}
        raw_input = str(payload.get("text", ""))
        t0 = time.perf_counter()
        cleaned = kp.clean_text(raw_input)
        normalized = kp.normalize_key(raw_input)
        code = kp.format_code(raw_input)
        sliced = kp.truncate_label(cleaned, 18)
        words = cleaned.split(" ") if cleaned else []
        elapsed_ms = (time.perf_counter() - t0) * 1000

        with monitor.lock:
            monitor._push_activity(
                source="web",
                kind="execution",
                function_name="clean_text / normalize_key / format_code",
                summary=f"String Lab transformed '{raw_input[:24]}' -> '{cleaned[:24]}'",
                concepts=["strip()", "replace()", "split()/join()", "upper()/lower()", "slicing"],
                duration_ms=elapsed_ms,
            )
            monitor._persist_locked()
            state_payload = monitor.build_state_payload()

        monitor._broadcast("state_update", state_payload)
        return jsonify(
            {
                "raw": raw_input,
                "clean_text": cleaned,
                "normalize_key": normalized,
                "format_code": code,
                "truncate_label": sliced,
                "split_words": words,
                "joined_dashes": "-".join(words),
                "duration_ms": round(elapsed_ms, 3),
            }
        )

    @app.post("/api/tests/run")
    def run_backend_tests():
        t0 = time.perf_counter()
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "test_kanagasri_pharmacy.py", "-v"],
            cwd=str(base_dir),
            capture_output=True,
            text=True,
            timeout=30,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000
        output = (proc.stdout + "\n" + proc.stderr).strip()
        passed = proc.returncode == 0

        result = {
            "passed": passed,
            "returncode": proc.returncode,
            "duration_ms": round(elapsed_ms, 1),
            "ran_at": datetime.now().strftime("%H:%M:%S"),
            "output": output,
        }

        with monitor.lock:
            monitor.last_test_result = result
            monitor._push_activity(
                source="test_runner",
                kind="test_run",
                function_name="unittest test_kanagasri_pharmacy.py",
                summary=(
                    f"Backend unit tests PASSED in {round(elapsed_ms)} ms"
                    if passed
                    else "Backend unit tests FAILED — inspect output"
                ),
                concepts=["unittest", "assertions", "regression check"],
                duration_ms=elapsed_ms,
            )
            monitor._persist_locked()
            state_payload = monitor.build_state_payload()

        monitor._broadcast("state_update", state_payload)
        return jsonify({"result": result, "state": state_payload})

    @app.get("/api/source")
    def get_source_file():
        filename = str(request.args.get("file", "kanagasri_pharmacy.py")).strip()
        if filename not in SOURCE_FILES:
            return jsonify({"error": "File is not in the inspectable source whitelist."}), 404

        path = base_dir / filename
        if not path.is_file():
            return jsonify({"error": f"{filename} not found."}), 404

        text = path.read_text(encoding="utf-8", errors="replace")
        py_info = _analyze_python_source(text) if filename.endswith(".py") else None
        rubric_map = (
            _build_rubric_map(py_info["functions"])
            if filename == "kanagasri_pharmacy.py" and py_info is not None
            else []
        )

        return jsonify(
            {
                "file": filename,
                "lines": len(text.splitlines()),
                "content": text,
                "py_info": py_info,
                "rubric_map": rubric_map,
                "available_files": list(SOURCE_FILES),
            }
        )

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    print(f"Kanagasri Medical Integrated Web Portal running on http://127.0.0.1:{port}")
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
