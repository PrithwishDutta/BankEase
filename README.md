# BankEase

A bank management system in Python (Tkinter window, SQLite storage). No packages to install.

## Run

    python app.py

Needs Python 3.8 or newer. On Linux you may need `sudo apt install python3-tk`.
On macOS or Linux, use `python3` if `python` is not found.

Click **Open a new account**, note the account number, then log in.
To try transfers, create a second account first.

## Test

    python -m unittest

## Features

- Deposits, withdrawals and balance inquiry
- Fund transfers between accounts, with a confirmation step
- Transaction history
- Account creation, detail updates, PIN change and account closure

## How records are kept safe

- PINs are stored as salted PBKDF2 hashes, never as plain text.
- Three wrong PINs lock the account for 5 minutes.
- Each money operation is one database transaction: it fully happens or not at all.
- Money is stored as whole paise, avoiding decimal rounding errors.
- Closed accounts keep their history.

## Files

- `bank.py`: banking rules and database
- `app.py`: the window you interact with
- `test_bank.py`: automated tests
- `bankease.db`: created on first run (your data)

## Limits

This is a learning project, not production banking software. The database file is
not encrypted, and there is no bank staff (admin) role. Deposits and withdrawals are
simulated.
