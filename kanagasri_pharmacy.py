"""
Kanagasri Medical - Pharmacy Stock Manager (Console-Based Python Program)
========================================================================
Menu-driven Python application implementing:
  Core Features:
    1. Add medicines (with name, price, quantity, expiry date, threshold)
    2. Sell medicines (automatic stock reduction + low-stock alert check)
    3. Low-stock alert banner & dedicated alert viewer
    4. Set of unique medicines (no duplicate medicine names)
    5. Full stock list & medicine search + edit/delete management
  Extra Features (beyond core task):
    - Extra Feature 1: Expiry Date Check & Expiring-Soon Alert (<= 30 days)
    - Extra Feature 2: Stock Valuation & Sales Revenue Summary Dashboard

Data Structures Used:
  - dict  : Inventory table mapping unique batch codes to medicine records
  - set   : Deduplicated set of unique medicine names (zero duplicates)
  - list  : Chronological sales ledger, search matches, and alert collections
  - tuple : Immutable column headers, threshold rules, and sale receipts
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

# Prevent creating a __pycache__ subfolder so all files remain strictly flat
sys.dont_write_bytecode = True

BASE_DIR = Path(__file__).resolve().parent
LIVE_STATE_FILE = Path(tempfile.gettempdir()) / "kanagasri_live_state.json"

# Immutable configuration tuples
STOCK_HEADERS = ("Code", "Medicine Name", "Price (Rs.)", "Qty", "Expiry", "Status")
STATUS_RULES = (10, 30)  # (default_low_stock_threshold, expiring_soon_days)


# ---------------------------------------------------------------------------
# String Normalization & Formatting Helpers (6+ distinct string operations)
# ---------------------------------------------------------------------------

def clean_text(raw_text: str) -> str:
    """Clean extra spaces and hyphens using strip(), replace(), split(), and join()."""
    stripped = raw_text.strip()                          # String op 1: strip()
    no_underscores = stripped.replace("_", " ")          # String op 2: replace()
    words = no_underscores.split()                       # String op 3: split()
    return " ".join(words)                               # String op 4: join()


def normalize_key(name: str) -> str:
    """Return a lowercase normalized name for duplicate and search checks."""
    return clean_text(name).lower()                      # String op 5: lower()


def format_code(raw_code: str) -> str:
    """Format a batch code cleanly in uppercase without spaces."""
    cleaned = raw_code.strip().replace(" ", "").upper()  # String op 6: upper()
    return cleaned[:10]                                  # String op 7: slicing


def truncate_label(text: str, max_len: int = 22) -> str:
    """Truncate display text cleanly using string slicing."""
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."                   # Slicing + concatenation


def format_currency(amount: float) -> str:
    """Format monetary values neatly using f-string formatting."""
    return f"Rs. {amount:,.2f}"                          # String op 8: f-string


# ---------------------------------------------------------------------------
# Core Data Structure Builders & Business Logic
# ---------------------------------------------------------------------------

def create_initial_inventory(reference_date: date | None = None) -> dict[str, dict]:
    """Create initial self-created sample stock for Kanagasri Medical."""
    today = reference_date or date.today()
    return {
        "KM101": {
            "name": "Paracetamol 500mg",
            "price": 25.00,
            "quantity": 45,
            "expiry": (today + timedelta(days=240)).isoformat(),
            "threshold": STATUS_RULES[0],
        },
        "KM102": {
            # Second batch with different casing/spacing to demonstrate set deduplication
            "name": "paracetamol  500mg",
            "price": 28.00,
            "quantity": 18,
            "expiry": (today + timedelta(days=360)).isoformat(),
            "threshold": STATUS_RULES[0],
        },
        "KM103": {
            "name": "Amoxicillin 250mg",
            "price": 85.50,
            "quantity": 6,  # Low stock on startup
            "expiry": (today + timedelta(days=180)).isoformat(),
            "threshold": STATUS_RULES[0],
        },
        "KM104": {
            "name": "Cetirizine 10mg",
            "price": 32.00,
            "quantity": 12,  # Drops to low stock if 3+ units are sold
            "expiry": (today + timedelta(days=18)).isoformat(),  # Expiring soon
            "threshold": STATUS_RULES[0],
        },
        "KM105": {
            "name": "ORS Hydration Pack",
            "price": 21.00,
            "quantity": 0,  # Out of stock
            "expiry": (today + timedelta(days=150)).isoformat(),
            "threshold": STATUS_RULES[0],
        },
        "KM106": {
            "name": "Vitamin C 500mg",
            "price": 60.00,
            "quantity": 14,
            "expiry": (today - timedelta(days=5)).isoformat(),  # Expired batch sample
            "threshold": STATUS_RULES[0],
        },
    }


def build_unique_medicines_set(inventory: dict[str, dict]) -> set[str]:
    """
    Build a Python set of unique medicine names with zero duplicates.
    Normalizes spacing and casing before collecting canonical display names.
    """
    seen_keys: dict[str, str] = {}
    for record in inventory.values():
        display = clean_text(record["name"])
        key = normalize_key(display)
        if key and key not in seen_keys:
            # Standardize first letter capitalization per word cleanly if lowercase
            seen_keys[key] = display.title() if display.islower() else display
    return set(seen_keys.values())


def get_expiry_state(expiry_str: str, reference_date: date | None = None) -> tuple[str, int]:
    """
    Return an immutable (state, days_remaining) tuple for a YYYY-MM-DD expiry date.
    Uses string split(), comparison operators, and arithmetic subtraction.
    """
    parts = expiry_str.strip().split("-")
    exp_date = date(int(parts[0]), int(parts[1]), int(parts[2]))
    today = reference_date or date.today()
    days_left = (exp_date - today).days

    if days_left < 0:
        return ("EXPIRED", days_left)
    elif days_left <= STATUS_RULES[1]:
        return ("EXPIRING SOON", days_left)
    else:
        return ("VALID", days_left)


def get_stock_status(record: dict, reference_date: date | None = None) -> str:
    """Determine readable status using comparison and logical operators."""
    qty = record["quantity"]
    threshold = record["threshold"]
    exp_state, _ = get_expiry_state(record["expiry"], reference_date)

    if qty == 0:
        return "OUT OF STOCK"
    elif exp_state == "EXPIRED":
        return "EXPIRED"
    elif qty > 0 and qty <= threshold:
        return "LOW STOCK"
    elif exp_state == "EXPIRING SOON":
        return "EXPIRING SOON"
    else:
        return "IN STOCK"


def collect_low_stock_alerts(inventory: dict[str, dict]) -> list[tuple[str, str, int, int]]:
    """
    Aggregate total stock per unique medicine name and return a list of
    (medicine_name, status_label, total_quantity, threshold) tuples for low items.
    """
    grouped: dict[str, dict] = {}
    for record in inventory.values():
        display = clean_text(record["name"])
        key = normalize_key(display)
        if key not in grouped:
            grouped[key] = {
                "display": display.title() if display.islower() else display,
                "total_qty": record["quantity"],
                "threshold": record["threshold"],
            }
        else:
            grouped[key]["total_qty"] = grouped[key]["total_qty"] + record["quantity"]
            if record["threshold"] < grouped[key]["threshold"]:
                grouped[key]["threshold"] = record["threshold"]

    alerts: list[tuple[str, str, int, int]] = []
    for entry in grouped.values():
        total_qty = entry["total_qty"]
        threshold = entry["threshold"]
        if total_qty == 0 or total_qty <= threshold:
            label = "OUT OF STOCK" if total_qty == 0 else "LOW STOCK"
            alerts.append((entry["display"], label, total_qty, threshold))

    alerts.sort(key=lambda item: (item[2], item[0].lower()))
    return alerts


def generate_next_code(inventory: dict[str, dict]) -> str:
    """Generate the next sequential KM batch code (e.g., KM107)."""
    max_num = 100
    for code in inventory:
        digits = code[2:]  # String slicing after 'KM' prefix
        if code.startswith("KM") and digits.isdigit():
            num = int(digits)
            if num > max_num:
                max_num = num
    return f"KM{max_num + 1}"


def add_medicine_record(
    inventory: dict[str, dict],
    name: str,
    price: float,
    quantity: int,
    expiry: str,
    threshold: int = STATUS_RULES[0],
) -> tuple[str, dict]:
    """Validate and insert a new medicine batch into the inventory dictionary."""
    cleaned_name = clean_text(name)
    code = generate_next_code(inventory)
    record = {
        "name": cleaned_name,
        "price": round(float(price), 2),
        "quantity": int(quantity),
        "expiry": expiry.strip(),
        "threshold": int(threshold),
    }
    inventory[code] = record
    return code, record


def sell_medicine_record(
    inventory: dict[str, dict],
    sales_ledger: list[tuple],
    code: str,
    sell_qty: int,
) -> tuple[bool, str, tuple | None, bool]:
    """
    Sell a medicine batch, deduct stock automatically, and record an immutable receipt tuple.
    Returns (success, message, receipt_tuple, triggered_low_stock).
    """
    batch_code = format_code(code)
    if batch_code not in inventory:
        return (False, f"Batch code '{batch_code}' not found.", None, False)

    med = inventory[batch_code]
    available = med["quantity"]

    if sell_qty <= 0:
        return (False, "Quantity to sell must be greater than 0.", None, False)
    if available == 0:
        return (False, f"{med['name']} ({batch_code}) is out of stock.", None, False)
    if sell_qty > available:
        return (False, f"Insufficient stock. Available: {available}, requested: {sell_qty}.", None, False)

    was_low = available <= med["threshold"]
    med["quantity"] = available - sell_qty
    total_bill = round(med["price"] * sell_qty, 2)
    now_low = med["quantity"] <= med["threshold"]

    receipt_no = f"INV-{1001 + len(sales_ledger)}"
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    receipt = (
        receipt_no,
        batch_code,
        med["name"],
        sell_qty,
        med["price"],
        total_bill,
        timestamp,
    )
    sales_ledger.append(receipt)

    triggered_alert = (not was_low) and now_low
    msg = (
        f"Sold {sell_qty} x {med['name']} ({batch_code}) for {format_currency(total_bill)}. "
        f"Remaining stock: {med['quantity']}."
    )
    return (True, msg, receipt, triggered_alert)


def search_medicines(inventory: dict[str, dict], query: str) -> list[tuple[str, dict]]:
    """Return matching (code, record) tuples using case-insensitive substring matching."""
    q = normalize_key(query)
    matches: list[tuple[str, dict]] = []
    for code, record in sorted(inventory.items()):
        if not q or q in normalize_key(record["name"]) or q in code.lower():
            matches.append((code, record))
    return matches


def compute_dashboard_summary(
    inventory: dict[str, dict],
    sales_ledger: list[tuple],
    reference_date: date | None = None,
) -> dict[str, float | int]:
    """Compute stock valuation, unique medicine count, expiry counts, and sales totals."""
    unique_set = build_unique_medicines_set(inventory)
    low_alerts = collect_low_stock_alerts(inventory)

    total_units = 0
    total_stock_value = 0.0
    expired_batches = 0
    expiring_soon_batches = 0

    for record in inventory.values():
        qty = record["quantity"]
        total_units += qty
        total_stock_value += record["price"] * qty
        exp_state, _ = get_expiry_state(record["expiry"], reference_date)
        if exp_state == "EXPIRED":
            expired_batches += 1
        elif exp_state == "EXPIRING SOON":
            expiring_soon_batches += 1

    total_units_sold = 0
    total_sales_revenue = 0.0
    for receipt in sales_ledger:
        total_units_sold += receipt[3]
        total_sales_revenue += receipt[5]

    avg_unit_price = (total_stock_value / total_units) if total_units > 0 else 0.0

    return {
        "unique_medicines": len(unique_set),
        "total_batches": len(inventory),
        "total_units": total_units,
        "total_stock_value": round(total_stock_value, 2),
        "average_unit_price": round(avg_unit_price, 2),
        "low_stock_count": len(low_alerts),
        "expired_batches": expired_batches,
        "expiring_soon_batches": expiring_soon_batches,
        "total_sales_count": len(sales_ledger),
        "total_units_sold": total_units_sold,
        "total_sales_revenue": round(total_sales_revenue, 2),
    }


# ---------------------------------------------------------------------------
# Console Input Validation Helpers
# ---------------------------------------------------------------------------

def prompt_non_empty(label: str) -> str:
    """Prompt until the user provides non-empty text."""
    while True:
        value = clean_text(input(label))
        if value:
            return value
        print("  [!] Input cannot be empty. Please try again.")


def prompt_non_negative_float(label: str) -> float:
    """Prompt until the user provides a valid price >= 0."""
    while True:
        raw = input(label).strip()
        try:
            num = float(raw)
            if num >= 0:
                return round(num, 2)
            print("  [!] Price cannot be negative.")
        except ValueError:
            print("  [!] Enter a valid number (for example: 45.50).")


def prompt_int(label: str, min_value: int = 0) -> int:
    """Prompt until the user provides a whole integer >= min_value."""
    while True:
        raw = input(label).strip()
        if raw.lstrip("-").isdigit():
            num = int(raw)
            if num >= min_value:
                return num
            print(f"  [!] Value must be at least {min_value}.")
        else:
            print("  [!] Please enter a whole number.")


def prompt_expiry_date(label: str) -> str:
    """Prompt until a valid YYYY-MM-DD calendar date is entered."""
    while True:
        raw = input(label).strip()
        parts = raw.split("-")
        if len(parts) == 3 and all(p.isdigit() for p in parts):
            try:
                parsed = date(int(parts[0]), int(parts[1]), int(parts[2]))
                return parsed.isoformat()
            except ValueError:
                pass
        print("  [!] Enter a valid date in YYYY-MM-DD format (for example: 2027-08-15).")


# ---------------------------------------------------------------------------
# Console Display Printers
# ---------------------------------------------------------------------------

def print_divider(char: str = "-", width: int = 78) -> None:
    print(char * width)


def print_stock_table(rows: list[tuple[str, dict]], title: str = "STOCK LIST") -> None:
    """Render a neatly aligned console table of medicine batches."""
    print()
    print_divider("=")
    print(f"  {title} ({len(rows)} batch{'es' if len(rows) != 1 else ''})")
    print_divider("=")
    if not rows:
        print("  No medicines match the current view.")
        print_divider("=")
        return

    print(
        f"  {STOCK_HEADERS[0]:<8} | {STOCK_HEADERS[1]:<22} | {STOCK_HEADERS[2]:>11} | "
        f"{STOCK_HEADERS[3]:>5} | {STOCK_HEADERS[4]:<10} | {STOCK_HEADERS[5]}"
    )
    print_divider("-")
    for code, med in rows:
        short_name = truncate_label(clean_text(med["name"]), 22)
        status = get_stock_status(med)
        print(
            f"  {code:<8} | {short_name:<22} | {med['price']:>11.2f} | "
            f"{med['quantity']:>5d} | {med['expiry']:<10} | {status}"
        )
    print_divider("=")


def print_live_low_stock_banner(inventory: dict[str, dict]) -> None:
    """Automatically display a low-stock alert strip above the menu."""
    alerts = collect_low_stock_alerts(inventory)
    if not alerts:
        print("  [STOCK STATUS] All medicines are above low-stock thresholds.")
        return

    summary_parts = [f"{name} ({qty} left)" for name, _lbl, qty, _thr in alerts]
    print(f"  [LOW-STOCK ALERT - {len(alerts)} ITEM(S)] " + " | ".join(summary_parts))


def show_opening_screen(inventory: dict[str, dict]) -> bool:
    """Opening screen showing Kanagasri Medical and Next / Enter prompt."""
    unique_count = len(build_unique_medicines_set(inventory))
    low_count = len(collect_low_stock_alerts(inventory))

    print()
    print_divider("=")
    print("                         KANAGASRI MEDICAL")
    print("              Pharmacy Stock & Dispensing Manager (Console)")
    print_divider("=")
    print(f"  Tracked Unique Medicines : {unique_count}")
    print(f"  Active Low-Stock Alerts  : {low_count}")
    print_divider("-")
    choice = input("  Press ENTER to enter Stock Manager (or type Q to exit): ").strip().upper()
    return choice != "Q"


# ---------------------------------------------------------------------------
# Interactive Menu Feature Handlers
# ---------------------------------------------------------------------------

def handle_add_medicine(inventory: dict[str, dict]) -> tuple[str, dict]:
    print("\n--- Add Medicine to Stock ---")
    name = prompt_non_empty("  Medicine Name           : ")
    price = prompt_non_negative_float("  Price per Unit (Rs.)    : ")
    quantity = prompt_int("  Quantity                : ", min_value=0)
    expiry = prompt_expiry_date("  Expiry Date (YYYY-MM-DD): ")
    thresh_raw = input(f"  Low-Stock Alert At [{STATUS_RULES[0]}]: ").strip()

    if thresh_raw == "":
        threshold = STATUS_RULES[0]
    elif thresh_raw.isdigit() and int(thresh_raw) >= 0:
        threshold = int(thresh_raw)
    else:
        print(f"  [i] Invalid threshold; using default ({STATUS_RULES[0]}).")
        threshold = STATUS_RULES[0]

    code, med = add_medicine_record(inventory, name, price, quantity, expiry, threshold)
    print(f"\n  [+] Added {med['name']} as Batch {code} ({med['quantity']} units, Exp {med['expiry']}).")
    if med["quantity"] <= med["threshold"]:
        print(f"  [!] ALERT: {med['name']} is already at low stock ({med['quantity']} <= {med['threshold']}).")
    return code, med


def handle_sell_medicine(inventory: dict[str, dict], sales_ledger: list[tuple]) -> None:
    in_stock = [(c, m) for c, m in sorted(inventory.items()) if m["quantity"] > 0]
    if not in_stock:
        print("\n  [!] No medicines are currently in stock to sell.")
        return

    print_stock_table(in_stock, title="AVAILABLE MEDICINES FOR SALE")
    raw_code = input("  Enter Batch Code to sell (e.g., KM101): ")
    code = format_code(raw_code)
    if code not in inventory:
        print(f"  [!] Batch code '{code}' was not found.")
        return

    med = inventory[code]
    if med["quantity"] == 0:
        print(f"  [!] {med['name']} ({code}) is out of stock.")
        return

    print(f"  Selected: {med['name']} | Price: {format_currency(med['price'])} | Available: {med['quantity']}")
    sell_qty = prompt_int("  Quantity to sell: ", min_value=1)

    ok, msg, receipt, triggered_alert = sell_medicine_record(inventory, sales_ledger, code, sell_qty)
    if not ok:
        print(f"  [!] {msg}")
        return

    print(f"\n  [+] {msg}")
    if receipt is not None:
        print(f"      Receipt: {receipt[0]} | Time: {receipt[6]}")
    if triggered_alert:
        print(
            f"  [!] AUTOMATIC LOW-STOCK NOTIFICATION: {med['name']} dropped to "
            f"{med['quantity']} units (threshold: {med['threshold']})."
        )


def handle_search_medicine(inventory: dict[str, dict]) -> None:
    query = input("\n  Enter medicine name or batch code to search: ")
    matches = search_medicines(inventory, query)
    print_stock_table(matches, title=f"SEARCH RESULTS FOR '{clean_text(query)}'")


def handle_unique_medicines(inventory: dict[str, dict]) -> None:
    unique_set = build_unique_medicines_set(inventory)
    print()
    print_divider("=")
    print(f"  UNIQUE MEDICINES SET (No Duplicate Names) - Total: {len(unique_set)}")
    print_divider("=")
    if not unique_set:
        print("  No medicines in stock.")
    else:
        for index, med_name in enumerate(sorted(unique_set), start=1):
            # Combine quantities across batches matching this unique name
            key = normalize_key(med_name)
            matching_batches = [m for m in inventory.values() if normalize_key(m["name"]) == key]
            combined_qty = sum(m["quantity"] for m in matching_batches)
            batch_count = len(matching_batches)
            print(
                f"  {index:>2}. {med_name:<26} | Total Qty: {combined_qty:>4d} "
                f"| Batches: {batch_count}"
            )
    print_divider("=")


def handle_low_stock_view(inventory: dict[str, dict]) -> None:
    alerts = collect_low_stock_alerts(inventory)
    print()
    print_divider("=")
    print(f"  LOW-STOCK ALERT REPORT ({len(alerts)} unique medicine(s))")
    print_divider("=")
    if not alerts:
        print("  All medicines are adequately stocked.")
    else:
        for name, label, total_qty, threshold in alerts:
            print(f"  [{label:<12}] {name:<26} | Stock: {total_qty:>3d} | Threshold: {threshold}")
    print_divider("=")


def handle_expiry_report(inventory: dict[str, dict]) -> None:
    """Extra Feature 1: Expiry Date Check & Expiring-Soon Alert."""
    flagged: list[tuple[int, str, dict, str]] = []
    for code, med in inventory.items():
        state, days_left = get_expiry_state(med["expiry"])
        if state == "EXPIRED" or state == "EXPIRING SOON":
            flagged.append((days_left, code, med, state))

    flagged.sort(key=lambda item: item[0])
    print()
    print_divider("=")
    print("  [EXTRA FEATURE 1] EXPIRY DATE CHECK & EXPIRING-SOON ALERT (<= 30 Days)")
    print_divider("=")
    if not flagged:
        print("  No expired or expiring-soon batches found.")
    else:
        for days_left, code, med, state in flagged:
            exp_month = med["expiry"][:7]  # String slicing YYYY-MM
            detail = (
                f"Expired {-days_left} day(s) ago"
                if days_left < 0
                else f"Expires in {days_left} day(s)"
            )
            print(
                f"  [{state:<13}] {code} | {truncate_label(med['name'], 22):<22} | "
                f"Period: {exp_month} ({med['expiry']}) | Qty: {med['quantity']:>3d} | {detail}"
            )
    print_divider("=")


def handle_dashboard_summary(inventory: dict[str, dict], sales_ledger: list[tuple]) -> None:
    """Extra Feature 2: Stock Valuation & Sales Revenue Dashboard."""
    summary = compute_dashboard_summary(inventory, sales_ledger)
    print()
    print_divider("=")
    print("  [EXTRA FEATURE 2] KANAGASRI MEDICAL - STOCK & SALES DASHBOARD")
    print_divider("=")
    print(f"  Unique Medicines (Set)   : {summary['unique_medicines']}")
    print(f"  Total Stock Batches      : {summary['total_batches']}")
    print(f"  Total Units in Stock     : {summary['total_units']}")
    print(f"  Total Stock Value        : {format_currency(float(summary['total_stock_value']))}")
    print(f"  Average Unit Value       : {format_currency(float(summary['average_unit_price']))}")
    print(f"  Low-Stock Alert Count    : {summary['low_stock_count']}")
    print(f"  Expired / Expiring Soon  : {summary['expired_batches']} / {summary['expiring_soon_batches']}")
    print_divider("-")
    print(f"  Total Sales Transactions : {summary['total_sales_count']}")
    print(f"  Total Units Sold         : {summary['total_units_sold']}")
    print(f"  Total Sales Revenue      : {format_currency(float(summary['total_sales_revenue']))}")
    if sales_ledger:
        print_divider("-")
        print("  Recent Sales Receipts:")
        for receipt in sales_ledger[-5:]:
            print(
                f"    {receipt[0]} | {receipt[6]} | {truncate_label(receipt[2], 20):<20} "
                f"x {receipt[3]:>2d} = {format_currency(receipt[5])}"
            )
    print_divider("=")


def handle_edit_or_delete(inventory: dict[str, dict]) -> None:
    """Allow updating quantity/price/expiry or deleting an obsolete batch."""
    if not inventory:
        print("\n  [!] Inventory is empty.")
        return

    print_stock_table(sorted(inventory.items()), title="MANAGE STOCK BATCHES")
    code = format_code(input("  Enter Batch Code to edit/delete (or blank to cancel): "))
    if not code:
        return
    if code not in inventory:
        print(f"  [!] Batch code '{code}' not found.")
        return

    med = inventory[code]
    print(f"\n  Selected {code}: {med['name']} (Rs. {med['price']:.2f}, Qty {med['quantity']}, Exp {med['expiry']})")
    print("  1. Update Quantity / Restock")
    print("  2. Update Price & Expiry Date")
    print("  3. Delete Batch")
    print("  0. Cancel")
    sub_choice = input("  Choose action: ").strip()

    if sub_choice == "1":
        new_qty = prompt_int("  Enter new stock quantity: ", min_value=0)
        med["quantity"] = new_qty
        print(f"  [+] Updated {code} quantity to {new_qty}.")
    elif sub_choice == "2":
        med["price"] = prompt_non_negative_float("  Enter new price (Rs.): ")
        med["expiry"] = prompt_expiry_date("  Enter new expiry date (YYYY-MM-DD): ")
        print(f"  [+] Updated {code} price and expiry.")
    elif sub_choice == "3":
        confirm = input(f"  Confirm delete {code} ({med['name']})? Type YES to delete: ").strip().upper()
        if confirm == "YES":
            removed = inventory.pop(code)
            print(f"  [-] Deleted {code} ({removed['name']}).")
        else:
            print("  [i] Deletion cancelled.")
    elif sub_choice == "0":
        return
    else:
        print("  [!] Invalid option.")


# ---------------------------------------------------------------------------
# Shared Live State Sync (bridges console execution and web telemetry)
# ---------------------------------------------------------------------------

def load_shared_state(
    state_file: Path = LIVE_STATE_FILE,
    reference_date: date | None = None,
) -> tuple[dict[str, dict], list[tuple], list[dict]]:
    """Load persisted inventory, sales ledger, and recent events if present."""
    if not state_file.is_file():
        return create_initial_inventory(reference_date), [], []

    for attempt in range(4):
        try:
            raw = json.loads(state_file.read_text(encoding="utf-8"))
            inv = raw.get("inventory")
            raw_sales = raw.get("sales_ledger", [])
            events = raw.get("activity_events", [])
            if not isinstance(inv, dict):
                return create_initial_inventory(reference_date), [], []
            sales_tuples = [tuple(item) for item in raw_sales if isinstance(item, list)]
            return inv, sales_tuples, events if isinstance(events, list) else []
        except (OSError, json.JSONDecodeError, ValueError):
            if attempt < 3:
                time.sleep(0.05)
    return create_initial_inventory(reference_date), [], []


def save_shared_state(
    inventory: dict[str, dict],
    sales_ledger: list[tuple],
    activity_events: list[dict] | None = None,
    state_file: Path = LIVE_STATE_FILE,
) -> None:
    """Persist current pharmacy state atomically so live watchers never see partial writes."""
    payload = {
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "inventory": inventory,
        "sales_ledger": [list(receipt) for receipt in sales_ledger],
        "activity_events": (activity_events or [])[-40:],
    }
    tmp_file = state_file.with_suffix(".tmp")
    tmp_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp_file, state_file)


def terminal_add(
    name: str,
    price: float,
    quantity: int,
    expiry: str,
    threshold: int = STATUS_RULES[0],
    state_file: Path = LIVE_STATE_FILE,
) -> tuple[str, dict]:
    """Add a medicine directly from Python terminal and sync live to the website."""
    inventory, sales_ledger, activity_events = load_shared_state(state_file)
    code, record = add_medicine_record(inventory, name, price, quantity, expiry, threshold)
    append_console_activity(
        activity_events,
        source="console",
        function_name="terminal_add",
        summary=f"Terminal added {code}: {record['name']} ({record['quantity']} units)",
        concepts=["dict insert", "str.split/join", "set rebuild"],
        details={"batch_code": code, "quantity": record["quantity"]},
    )
    save_shared_state(inventory, sales_ledger, activity_events, state_file)
    return code, record


def terminal_sell(
    code: str,
    quantity: int,
    state_file: Path = LIVE_STATE_FILE,
) -> tuple[bool, str]:
    """Sell a medicine batch directly from Python terminal and sync live to the website."""
    inventory, sales_ledger, activity_events = load_shared_state(state_file)
    ok, msg, receipt, _triggered = sell_medicine_record(inventory, sales_ledger, code, quantity)
    if ok:
        append_console_activity(
            activity_events,
            source="console",
            function_name="terminal_sell",
            summary=f"Terminal: {msg}",
            concepts=["tuple receipt", "arithmetic (-, *)", "low-stock check"],
            details={"receipt": receipt[0] if receipt else None},
        )
        save_shared_state(inventory, sales_ledger, activity_events, state_file)
    return ok, msg


def terminal_clear(state_file: Path = LIVE_STATE_FILE) -> None:
    """Clear all stock and sales directly from Python terminal and sync live to the website."""
    _inv, _sales, activity_events = load_shared_state(state_file)
    append_console_activity(
        activity_events,
        source="console",
        function_name="terminal_clear",
        summary="Terminal cleared all stock batches and sales ledger",
        concepts=["dict.clear()", "list.clear()", "set update"],
    )
    save_shared_state({}, [], activity_events, state_file)


def terminal_delete(
    code: str,
    state_file: Path = LIVE_STATE_FILE,
) -> tuple[bool, str]:
    """Delete a medicine batch by code from terminal and sync live to the website."""
    inventory, sales_ledger, activity_events = load_shared_state(state_file)
    batch_code = format_code(code)
    if batch_code not in inventory:
        return False, f"Batch code '{batch_code}' not found."
    removed = inventory.pop(batch_code)
    append_console_activity(
        activity_events,
        source="console",
        function_name="terminal_delete",
        summary=f"Terminal deleted {batch_code} ({removed['name']})",
        concepts=["dict.pop()", "set rebuild"],
        details={"batch_code": batch_code},
    )
    save_shared_state(inventory, sales_ledger, activity_events, state_file)
    return True, f"Deleted {batch_code} ({removed['name']})."


def terminal_reset(state_file: Path = LIVE_STATE_FILE) -> None:
    """Reset sample stock directly from Python terminal and sync live to the website."""
    _inv, _sales, activity_events = load_shared_state(state_file)
    inventory = create_initial_inventory()
    append_console_activity(
        activity_events,
        source="console",
        function_name="terminal_reset",
        summary="Terminal restored initial Kanagasri Medical sample stock",
        concepts=["dict literal", "timedelta", "shared sync"],
    )
    save_shared_state(inventory, [], activity_events, state_file)


def append_console_activity(
    events: list[dict],
    source: str,
    function_name: str,
    summary: str,
    concepts: list[str],
    details: dict | None = None,
) -> dict:
    """Record a structured execution event for real-time website display."""
    event = {
        "id": f"evt-{datetime.now().strftime('%H%M%S%f')}",
        "timestamp": datetime.now().strftime("%H:%M:%S"),
        "iso_time": datetime.now().isoformat(timespec="seconds"),
        "source": source,
        "kind": "execution",
        "function": function_name,
        "summary": summary,
        "concepts": concepts,
        "details": details or {},
    }
    events.insert(0, event)
    del events[40:]
    return event


# ---------------------------------------------------------------------------
# Main Menu Loop
# ---------------------------------------------------------------------------

def run_console_app() -> None:
    """Entry point running the menu-driven loop for Kanagasri Medical."""
    inventory, sales_ledger, activity_events = load_shared_state()
    if not LIVE_STATE_FILE.exists():
        save_shared_state(inventory, sales_ledger, activity_events)

    if not show_opening_screen(inventory):
        print("\n  Goodbye from Kanagasri Medical.")
        return

    append_console_activity(
        activity_events,
        source="console",
        function_name="show_opening_screen",
        summary="Entered Kanagasri Medical Stock Manager from Python console",
        concepts=["while loop", "str.strip()", "str.upper()"],
    )
    save_shared_state(inventory, sales_ledger, activity_events)

    while True:
        # Refresh from shared local state on every cycle so website edits show in terminal too
        inventory, sales_ledger, activity_events = load_shared_state()
        print()
        print_divider("=")
        print("  KANAGASRI MEDICAL - MAIN MENU")
        print_live_low_stock_banner(inventory)
        print_divider("-")
        print("  1. Add Medicine")
        print("  2. Sell Medicine (Auto Stock Reduction)")
        print("  3. View Full Stock List")
        print("  4. Search Medicine")
        print("  5. View Unique Medicines (Set - No Duplicates)")
        print("  6. View Low-Stock Alerts")
        print("  7. [Extra Feature 1] Expiry Date Check & Expiring-Soon Alert")
        print("  8. [Extra Feature 2] Stock Valuation & Sales Dashboard")
        print("  9. Edit or Delete Medicine Batch")
        print(" 10. Clear All Stock / Reset Sample")
        print("  0. Exit")
        print_divider("=")

        choice = input("  Enter your choice (0-10): ").strip()

        if choice == "1":
            code, med = handle_add_medicine(inventory)
            append_console_activity(
                activity_events,
                source="console",
                function_name="add_medicine_record",
                summary=f"Console added batch {code}: {med['name']} ({med['quantity']} units)",
                concepts=["dict insert", "str.split/join", "input validation"],
                details={"batch_code": code, "quantity": med["quantity"]},
            )
            save_shared_state(inventory, sales_ledger, activity_events)
        elif choice == "2":
            before_sales = len(sales_ledger)
            handle_sell_medicine(inventory, sales_ledger)
            if len(sales_ledger) > before_sales:
                receipt = sales_ledger[-1]
                append_console_activity(
                    activity_events,
                    source="console",
                    function_name="sell_medicine_record",
                    summary=f"Console sold {receipt[3]} x {receipt[2]} ({receipt[0]})",
                    concepts=["tuple receipt", "arithmetic (-, *)", "low-stock check"],
                    details={"receipt": receipt[0], "total": receipt[5]},
                )
                save_shared_state(inventory, sales_ledger, activity_events)
        elif choice == "3":
            print_stock_table(sorted(inventory.items()), title="FULL STOCK LIST")
            append_console_activity(
                activity_events,
                source="console",
                function_name="print_stock_table",
                summary=f"Console viewed full stock list ({len(inventory)} batches)",
                concepts=["dict.items()", "sorted()", "f-string formatting"],
            )
            save_shared_state(inventory, sales_ledger, activity_events)
        elif choice == "4":
            handle_search_medicine(inventory)
            append_console_activity(
                activity_events,
                source="console",
                function_name="search_medicines",
                summary="Console searched inventory",
                concepts=["str.lower()", "substring match", "list of tuples"],
            )
            save_shared_state(inventory, sales_ledger, activity_events)
        elif choice == "5":
            handle_unique_medicines(inventory)
            append_console_activity(
                activity_events,
                source="console",
                function_name="build_unique_medicines_set",
                summary="Console viewed Unique Medicines set",
                concepts=["set deduplication", "str.strip/lower"],
            )
            save_shared_state(inventory, sales_ledger, activity_events)
        elif choice == "6":
            handle_low_stock_view(inventory)
            append_console_activity(
                activity_events,
                source="console",
                function_name="collect_low_stock_alerts",
                summary="Console checked low-stock alerts",
                concepts=["comparison <=", "logical or", "list sorting"],
            )
            save_shared_state(inventory, sales_ledger, activity_events)
        elif choice == "7":
            handle_expiry_report(inventory)
            append_console_activity(
                activity_events,
                source="console",
                function_name="get_expiry_state",
                summary="Console ran Expiry Date Check (Extra Feature 1)",
                concepts=["str.split('-')", "date subtraction", "tuple return"],
            )
            save_shared_state(inventory, sales_ledger, activity_events)
        elif choice == "8":
            handle_dashboard_summary(inventory, sales_ledger)
            append_console_activity(
                activity_events,
                source="console",
                function_name="compute_dashboard_summary",
                summary="Console viewed Stock & Sales Dashboard (Extra Feature 2)",
                concepts=["arithmetic (+, *, /)", "dict summary"],
            )
            save_shared_state(inventory, sales_ledger, activity_events)
        elif choice == "9":
            snapshot = json.dumps(inventory, sort_keys=True)
            handle_edit_or_delete(inventory)
            if json.dumps(inventory, sort_keys=True) != snapshot:
                append_console_activity(
                    activity_events,
                    source="console",
                    function_name="handle_edit_or_delete",
                    summary="Console updated or deleted a medicine batch",
                    concepts=["dict.pop()", "if/elif/else", "str.upper()"],
                )
                save_shared_state(inventory, sales_ledger, activity_events)
        elif choice == "10":
            print("\n  1. Clear All Stock (Empty Inventory)")
            print("  2. Reset Sample Stock")
            print("  0. Cancel")
            sub = input("  Choose: ").strip()
            if sub == "1":
                inventory.clear()
                sales_ledger.clear()
                append_console_activity(
                    activity_events,
                    source="console",
                    function_name="inventory.clear",
                    summary="Console cleared all stock batches and sales ledger",
                    concepts=["dict.clear()", "list.clear()"],
                )
                save_shared_state(inventory, sales_ledger, activity_events)
                print("  [-] Cleared all stock and sales.")
            elif sub == "2":
                inventory.clear()
                inventory.update(create_initial_inventory())
                sales_ledger.clear()
                append_console_activity(
                    activity_events,
                    source="console",
                    function_name="create_initial_inventory",
                    summary="Console reset sample stock",
                    concepts=["dict.update()", "timedelta"],
                )
                save_shared_state(inventory, sales_ledger, activity_events)
                print("  [+] Reset sample stock.")
        elif choice == "0":
            print("\n  Thank you for using Kanagasri Medical Stock Manager. Goodbye!")
            break
        else:
            print("  [!] Invalid choice. Please enter a number from 0 to 10.")


def run_cli_command(args: list[str]) -> bool:
    """Handle direct one-line terminal commands for instant stock changes."""
    if not args:
        return False
    cmd = args[0].strip().lower()
    if cmd == "add" and len(args) >= 5:
        name = args[1]
        price = float(args[2])
        qty = int(args[3])
        expiry = args[4]
        threshold = int(args[5]) if len(args) >= 6 else STATUS_RULES[0]
        code, rec = terminal_add(name, price, qty, expiry, threshold)
        print(f"[+] Added {code}: {rec['name']} (Rs. {rec['price']:.2f}, Qty {rec['quantity']}, Exp {rec['expiry']})")
        return True
    if cmd == "sell" and len(args) >= 3:
        ok, msg = terminal_sell(args[1], int(args[2]))
        print(("[+] " if ok else "[!] ") + msg)
        return True
    if cmd == "delete" and len(args) >= 2:
        ok, msg = terminal_delete(args[1])
        print(("[-] " if ok else "[!] ") + msg)
        return True
    if cmd == "clear":
        terminal_clear()
        print("[-] Cleared all stock and sales.")
        return True
    if cmd == "reset":
        terminal_reset()
        print("[+] Restored sample stock.")
        return True
    return False


if __name__ == "__main__":
    try:
        if not run_cli_command(sys.argv[1:]):
            run_console_app()
    except (KeyboardInterrupt, EOFError):
        print("\n\n  Session ended cleanly.")
