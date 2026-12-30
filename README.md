# Kanagasri Medical - Pharmacy Stock Manager

- **College:** SRM Institute of Science and Technology, Tiruchirappalli Campus
- **Department:** Department of Computer Science, Faculty of Liberal Arts and Business Studies
- **Subject:** Python Programming Assignment - Mini Project (II B.Sc. Computer Science, Semester IV)
- **Roll Number:** RA25315050002
- **Project Mode:** Local Console Python Program + Live Local Web Display (All files in one main folder)

---

## 1. About This Project

I created this project to manage daily medicine stock and sales for **Kanagasri Medical**.
In a medical shop, staff need to check which medicines are in stock, reduce the count when a medicine is sold, avoid duplicate medicine entries, and spot low-stock or expiring medicines early.

The main logic is written in Python (`kanagasri_pharmacy.py`) using core Python concepts. I also connected a local Python Flask webpage (`web_portal.py`) so that whenever I add, sell, edit, or delete stock in my terminal, the changes appear live on the website automatically. Everything saves locally on my computer and does not use any online server or cloud database.

---

## 2. Key Points and Features

### Core Tasks
1. **Add Medicine:** Enter medicine name, price per unit, quantity, expiry date (`YYYY-MM-DD`), and low-stock limit.
2. **Sell Medicine:** Pick a batch code and quantity. Stock reduces automatically, a bill receipt is created, and overselling is blocked.
3. **Low-Stock Alert:** Any medicine at or below its limit (default `10` units) or out of stock (`0`) appears automatically in the scrolling ticker at the top of the page, in the alert bell, and in the terminal menu header.
4. **Unique Medicines (Set):** Uses a Python `set` to remove duplicate names (even if spacing or uppercase/lowercase differs) and shows total stock across batches.
5. **Full Stock List, Search, Edit, Delete, and Clear:** View all stock batches, search by name or code, edit stock details, delete one batch, or clear all stock.

### Two Extra Features Added
1. **Expiry Date Check & Expiring-Soon Alert:** Compares each batch's expiry date against today's date and flags batches that are already expired or expiring within 30 days.
2. **Stock Valuation & Sales Summary Dashboard:** Calculates unique medicine count, total units in stock, total stock value (`Rs.`), average unit price, total units sold, and total sales revenue.

### Python Topics Used in `kanagasri_pharmacy.py`
- **Control Flow & Validation:** `while True` loops and `if / elif / else` menu options (`0` to `10`) with checks for empty text, negative values, decimals in quantity, and invalid dates.
- **String Operations:** `.strip()`, `.replace()`, `.split()`, `.join()`, `.lower()`, `.upper()`, string slicing (`code[2:]`, `expiry[:7]`, `text[:max_len]`), and `f-string` formatting for aligned tables.
- **Object Types:**
  - `dict` (`inventory`): stores each batch code (`KM101`, `KM102`, ...) mapped to its medicine details.
  - `set` (`unique_medicines`): keeps a unique set of medicine names with no duplicates.
  - `list` (`sales_ledger`, `alerts`, `matches`): stores ordered sales receipts, alerts, and search results.
  - `tuple`: stores table headers (`STOCK_HEADERS`), rules (`STATUS_RULES`), expiry checks `(state, days_left)`, and immutable sale receipts `(receipt_no, batch_code, name, qty, price, total, time)`.
- **Operators:** Arithmetic (`+`, `-`, `*`, `/`), comparison (`<=`, `>=`, `==`, `<`, `>`), and logical (`and`, `or`, `not`).

---

## 3. Files in This Folder

All files are kept in one single folder with no subfolders:

- `kanagasri_pharmacy.py` - Main Python console program (menu, calculations, terminal commands, and local sync).
- `web_portal.py` - Local Flask server that runs the backend logic, watches file changes, and pushes live updates to the website.
- `index.html`, `styles.css`, `app.js` - Local website interface (Login screen, Stock Manager, Live Backend Activity, Data Structures view, and Source Code view).
- `test_kanagasri_pharmacy.py` - Unit tests to verify all stock, alert, expiry, and web functions.
- `start_website.bat` - Double-click file to launch the website directly.
- `start_terminal.bat` - Double-click file to open the Python console program.
- `README.md` - Project guide and explanation.

---

## 4. How to Open and Run

### Step 1: Open the Website
- Double-click **`start_website.bat`**, or open PowerShell in this folder and run:
  ```powershell
  cd "c:\Users\Kubera\OneDrive\Desktop\kanagasri"
  python web_portal.py
  ```
- Open **`http://127.0.0.1:5000`** in your browser (if using VS Code Live Server on `:5500`, keep `web_portal.py` running in the background so API actions work).
- On the login page, the College Name, Project Title, and Roll Number (**`RA25315050002`**) are already filled in. Just click **Enter**.

### Step 2: Run the Terminal Program (Main Work Mode)
- Double-click **`start_terminal.bat`**, or open a second terminal in this folder and run:
  ```powershell
  cd "c:\Users\Kubera\OneDrive\Desktop\kanagasri"
  python kanagasri_pharmacy.py
  ```
- Press **Enter** on the welcome screen to view the menu (`0` to `10`).

---

## 5. How to Add, Sell, Edit, Delete, and Clear Stock

### A. From the Terminal (Interactive Menu)
Run `python kanagasri_pharmacy.py` and pick a menu number:
- **Add Medicine:** Type `1`, then enter Medicine Name, Price, Quantity, Expiry Date (`YYYY-MM-DD`), and Low-Stock Alert limit.
- **Sell Medicine:** Type `2`, enter the Batch Code (example: `KM104`), and enter quantity to sell.
- **View Full Stock / Search / Unique Set:** Type `3` (Full Stock), `4` (Search), or `5` (Unique Medicines `set`).
- **Low-Stock / Expiry / Dashboard:** Type `6` (Low-Stock Alerts), `7` (Expiry Check), or `8` (Valuation & Sales Dashboard).
- **Edit or Delete One Batch:** Type `9`, enter the Batch Code (example: `KM101`), and choose `1` (Update Quantity), `2` (Update Price & Expiry), or `3` (Delete Batch -> type `YES`).
- **Clear All Stock or Reset Sample:** Type `10`, then choose `1` (Clear All Stock) or `2` (Reset Sample Stock).

### B. From the Terminal (Quick One-Line Commands)
Without opening the menu, you can also run direct commands in PowerShell:
```powershell
python kanagasri_pharmacy.py add "Dolo 650" 30 25 2027-12-01
python kanagasri_pharmacy.py sell KM101 5
python kanagasri_pharmacy.py delete KM101
python kanagasri_pharmacy.py clear
python kanagasri_pharmacy.py reset
```

### C. Directly on the Website
Make sure you are on the **Stock Manager -> Full Stock List** tab:
- **Add Medicine:** Click **`+ Add Medicine`**, fill in Name, Price, Quantity, and Expiry Date, and click **Add Medicine**.
- **Sell Medicine:** Click **`Sell`** on any medicine row (or **`Sell Medicine`** at the top), enter quantity, and click **Complete Sale**.
- **Edit One Batch:** Click **`Edit`** on that medicine's row, change the fields, and click **Save Changes**.
- **Delete One Batch:** Click **`Delete`** on that medicine's row and click **Delete** in the confirmation box.
- **Clear All Stock / Restore Sample:** Click **`Clear Stock`** to empty all stock, or **`Reset Sample`** to bring back the 6 starting sample medicines.

*(Note: The `Edit`, `Delete`, and `Sell` row buttons appear inside the **Full Stock List** tab. The **Unique Medicines (Set)** tab is a combined summary view without duplicate names.)*

---

## 6. How It Shows Live on the Website

1. Every time a medicine is added, sold, edited, or deleted in `kanagasri_pharmacy.py`, the data is saved locally on this PC (`%TEMP%\kanagasri_live_state.json`).
2. `web_portal.py` checks this local file every `0.3` seconds and sends updates straight to the open browser page using Server-Sent Events (`/api/stream`), so the table, unique medicines list, low-stock scrolling bar, and dashboard update without refreshing the page.
3. On the website, the **Live Backend Activity** tab displays every terminal and web action, the **Data Structures Lab** tab displays live `dict`, `set`, `list`, and `tuple` contents, and the **Source & Rubric** tab shows the Python code alongside each project requirement.
4. Any updates done on the website also show up when you view the stock list in the terminal.

---

## 7. Running Unit Tests

To check that all logic and API routes pass without creating `__pycache__` folders:
```powershell
python -B -m unittest test_kanagasri_pharmacy.py -v
```
