# find-opened-invoices

Find the invoices that are **really** open on a Hashavshevet (חשבשבת) customer ledger card, even when receipts were never matched to invoices in Hashavshevet, and produce an Excel collection report.

The receipts are usually posted to the right customer, so the customer's **balance** is correct. What is missing is *which* invoices that balance is made of. This tool works that out from the movements and says how sure it is.

> ⚠️ **This repository is public.** Never commit ledger exports, reports or notebooks with outputs. See [Keeping customer data out of git](#keeping-customer-data-out-of-git).

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
git config core.hooksPath .githooks                # blocks customer files on commit

# Put the export in data/ (ignored by git), then:
python -m find_opened_invoices data/ledger.rtf -o output/open_invoices.xlsx \
    --terms data/terms.csv --default-terms "שוטף+30" --ledger output/ledger.xlsx
pytest
```

### Input

A **ledger card (כרטסת הנהלת חשבונות)** printed from Hashavshevet to an **RTF** file. It can hold one customer or many. Include all movements since the last time the account was at zero, or the opening balance (יתרת פתיחה). Several files can be passed at once.

Optional `--terms`: a CSV with columns `account,terms` (see [`examples/terms.example.csv`](examples/terms.example.csv)). Supported terms: `שוטף+30`, `שוטף 60`, `30` (days from the invoice), `שוטף`, `מזומן`.

### Output (Excel, right-to-left)

| Sheet | What it shows |
|---|---|
| סיכום | Per customer: balance on the card, open invoices, overdue, unallocated credit, rounding, and whether everything adds up to the balance |
| חשבוניות פתוחות | Each open invoice: date, amount, open amount, due date, days overdue, aging bucket, confidence |
| זכות לא משויכת | Receipts or credit notes not allocated to any invoice |
| לבדיקה | Things to check by hand: ambiguous payments, rounding write-offs, totals that don't add up |
| שיוכים | Every allocation the tool made and by which method, so you can audit it |

## Desktop icon and email

Put the exports in a fixed folder, double-click a desktop icon, and the report is made and emailed.

**On a new PC**, follow [INSTALL.md](INSTALL.md), a step-by-step guide for non-developers. In short: install Python 3.10+ (tick *Add python.exe to PATH*), download this repository as a ZIP, extract it, and double-click **`install.bat`**. It creates `.venv`, installs the package, and runs `scripts\install_shortcut.ps1`. In a clone that's already set up, you can run that script directly:

```powershell
.\scripts\install_shortcut.ps1
```

This creates the **Open invoices report** icon on the desktop (`assets/app.ico`, drawn by `scripts/make_icon.py`). The first time, it also creates the settings file and opens it in Notepad:

```
%APPDATA%\find-opened-invoices\settings.ini
```

| Section | What to set |
|---|---|
| `[folder] path` | the folder you put the RTF exports in |
| `[report]` | optional: `terms` (CSV path), `default_terms`, `tolerance`, `prefer` |
| `[email] to` | one or more addresses, separated by commas. Leave empty for no email |
| `[smtp]` | your mail server. For Gmail, use an [app password](https://myaccount.google.com/apppasswords). The password can go in the `FOI_SMTP_PASSWORD` environment variable instead |

See [`examples/settings.example.ini`](examples/settings.example.ini). Clicking the icon takes every `.rtf` file in the folder and makes one report from them:

| Where | What |
|---|---|
| `<folder>\reports\open_invoices_<time>.xlsx` | the report, also emailed as an attachment |
| `<folder>\reports\ledger_<time>.xlsx` | the ledger card itself as a table: every movement with debit, credit and balance, how much of each invoice is still open, and which invoices each payment was applied to. Also emailed |
| `<folder>\done\<time>\` | the files, once the report is written |
| `<folder>\failed\<time>\` | files no report could be made from. A notice is emailed. To retry, move them back into the folder |
| `<folder>\run.log` | what happened on each run |

A window shows what happened and waits for Enter. If the email can't be sent, the report is still saved. The same thing from the command line: `python -m find_opened_invoices.inbox`.

## How it decides

Credits (receipts, credit notes) are allocated to debits (invoices, opening balance) in passes, from the most to the least certain:

1. **מותאם בחשבשבת** – lines that share a match number (when the export includes it).
2. **לפי מספר חשבונית** – the receipt's reference or details name the invoice number.
3. **לפי סכום** – the receipt equals one combination of open invoices issued before it (up to 4), and only one combination of *amounts* fits. If several invoices have the same amount, it takes the latest one before the payment (`--prefer oldest` for first-in-first-out). Differences of up to `--tolerance` ₪ (default 1) are closed as rounding.
4. **משוער** – anything left is allocated oldest invoice first.

Each customer gets the weakest method that was needed for it, so if any of its payments was estimated, its open invoices are marked **משוער**: check them before calling the customer.

**Control:** open invoices − unallocated credit + rounding must equal the balance on the card. When it doesn't, the summary row is highlighted and a warning goes to the review sheet.

### How the RTF is read

Hashavshevet prints the card as a page layout, not a table. Each line is a paragraph with right-aligned tab stops. Empty columns are left out together with their stop, so a field's column is taken from its **tab stop position**, matched to the page's header row. Debit or credit isn't printed: it comes from how each line moves the running balance, checked against the account's printed debit total. See `src/find_opened_invoices/rtf_ledger.py`.

## Project layout

```
src/find_opened_invoices/
  rtf_ledger.py   parse the RTF ledger card into accounts and movements
  matching.py     allocate credits to invoices (the passes above)
  terms.py        credit terms → due dates
  report.py       Excel report
  cli.py          command line
tests/            pytest, with synthetic ledger cards built by tests/rtf_builder.py
notebooks/        exploration notebook (commit without outputs)
scripts/          check_no_customer_data.py – the guard used by the hook and CI
```

## Keeping customer data out of git

- `.gitignore` excludes `*.rtf`, `*.xlsx`, `*.csv`, `*.pdf`, `*.ini`, `*.log`, `data/`, `output/` and `private/`.
- `git config core.hooksPath .githooks` turns on two hooks, both running `scripts/check_no_customer_data.py`:
  - **pre-commit** checks the staged files.
  - **pre-push** checks every commit about to be pushed, so a commit made with `--no-verify` is still caught.
- They refuse:
  - **files** that may hold data or secrets: ledger exports, reports, settings, logs, keys, anything in `data/`, `output/` or `private/`, and notebooks saved with outputs. This applies even if the files are forced in with `git add -f`.
  - **content** in any text file or commit message: passwords and secrets, API tokens, private keys, real email addresses (`example.*` and `test.*` domains are fine), Israeli phone and ID numbers, and personal paths like `C:\Users\<name>\`.
  - **your own list** of sensitive words, such as customer names, your own email or phone. Put one per line in `private/sensitive-words.txt`, which git ignores. Your `git config user.email` is checked automatically.
- If a line is a deliberate exception, end it with `guard: allow`.
- CI runs the same check on every push.
- Tests generate their own ledger cards with invented names and numbers. Never add a real export as a test fixture. Reproduce the case in `tests/rtf_builder.py` instead.

## Not done yet

- **Postdated checks (צ'קים דחויים):** show invoices covered by a check that hasn't cleared yet, with its due date, separately from paid ones. Needs the postdated-checks report or check due dates in the export.
- **Bounced checks:** reopen the original invoice instead of treating the bounce as a new charge.
- **Credit notes:** link a credit note to the invoice it names, and keep unlinked ones as "זיכוי לא משויך".
- **Manual decisions file:** remember "this receipt belongs to that invoice" between runs.
- **Credit limits:** compare open balance + uncleared checks to each customer's limit.
- **Hashavshevet API:** pull the data directly instead of dropping a manual export in the folder.
