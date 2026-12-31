"""BankEase core: all banking rules and data storage (no user interface here).

Money is stored as a whole number of paise, so there are no rounding errors.
"""

import hashlib
import hmac
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime

MAX_AMOUNT = 1_00_00_000 * 100  # Rs 1 crore per transaction, in paise
MAX_ATTEMPTS = 3
LOCK_SECONDS = 300
HASH_ROUNDS = 200_000


class BankError(Exception):
    """A problem that can be shown directly to the user."""


def parse_amount(text):
    """Turn text such as '1,500.50' into paise (150050)."""
    cleaned = str(text).strip().replace(",", "")
    match = re.fullmatch(r"([0-9]{1,12})(?:\.([0-9]{1,2}))?", cleaned)
    if not match:
        raise BankError("Enter a valid amount, for example 500 or 500.50.")
    rupees, fraction = match.groups()
    paise = int(rupees) * 100 + int((fraction or "").ljust(2, "0"))
    if paise <= 0:
        raise BankError("Amount must be greater than zero.")
    if paise > MAX_AMOUNT:
        raise BankError("Amount is above the limit of Rs 1,00,00,000.")
    return paise


def format_money(paise):
    return f"Rs {paise // 100:,}.{paise % 100:02d}"


def _check_details(name, phone, email, address):
    name, phone = " ".join(name.split()), phone.strip()
    email, address = email.strip(), " ".join(address.split())
    if not 2 <= len(name) <= 60 or not all(c.isalpha() or c in " .'-" for c in name):
        raise BankError("Name must be 2-60 characters: letters, spaces, . ' or -")
    if not re.fullmatch(r"[0-9]{10}", phone):
        raise BankError("Phone number must be exactly 10 digits.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise BankError("Enter a valid email address.")
    if not 1 <= len(address) <= 200:
        raise BankError("Address is required (up to 200 characters).")
    return name, phone, email, address


def _check_pin(pin):
    if not re.fullmatch(r"[0-9]{4}", pin):
        raise BankError("PIN must be exactly 4 digits.")


def _hash_pin(pin, salt):
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, HASH_ROUNDS)


def _account_number(value):
    text = str(value).strip()
    if not re.fullmatch(r"[0-9]{1,12}", text):
        raise BankError("Enter a valid account number.")
    return int(text)


class Bank:
    def __init__(self, path="bankease.db", clock=time.time):
        self.clock = clock
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS accounts (
                number INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT NOT NULL,
                email TEXT NOT NULL,
                address TEXT NOT NULL,
                salt BLOB NOT NULL,
                pin_hash BLOB NOT NULL,
                balance INTEGER NOT NULL DEFAULT 0 CHECK (balance >= 0),
                active INTEGER NOT NULL DEFAULT 1,
                failed_attempts INTEGER NOT NULL DEFAULT 0,
                locked_until REAL NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account INTEGER NOT NULL REFERENCES accounts(number),
                kind TEXT NOT NULL,
                amount INTEGER NOT NULL CHECK (amount > 0),
                balance_after INTEGER NOT NULL,
                other_account INTEGER REFERENCES accounts(number),
                created_at TEXT NOT NULL
            );
            INSERT INTO sqlite_sequence (name, seq)
                SELECT 'accounts', 10000000 WHERE NOT EXISTS
                (SELECT 1 FROM sqlite_sequence WHERE name = 'accounts');
            """
        )

    def close(self):
        self.db.close()

    @contextmanager
    def _transaction(self):
        """Everything inside is saved together, or not at all."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def _row(self, number):
        row = self.db.execute(
            "SELECT * FROM accounts WHERE number = ? AND active = 1",
            (_account_number(number),),
        ).fetchone()
        if row is None:
            raise BankError("Account not found.")
        return row

    def _record(self, account, kind, amount, balance, other=None):
        self.db.execute(
            "INSERT INTO transactions (account, kind, amount, balance_after,"
            " other_account, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (account, kind, amount, balance, other,
             datetime.now().isoformat(sep=" ", timespec="seconds")),
        )

    def _change_balance(self, number, delta):
        row = self._row(number)
        balance = row["balance"] + delta
        if balance < 0:
            raise BankError("Insufficient balance.")
        self.db.execute(
            "UPDATE accounts SET balance = ? WHERE number = ?", (balance, row["number"])
        )
        return balance

    # ---- accounts ----

    def create_account(self, name, phone, email, address, pin, opening=""):
        details = _check_details(name, phone, email, address)
        _check_pin(pin)
        amount = parse_amount(opening) if opening.strip() else 0
        salt = os.urandom(16)
        with self._transaction():
            number = self.db.execute(
                "INSERT INTO accounts (name, phone, email, address, salt, pin_hash,"
                " balance, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (*details, salt, _hash_pin(pin, salt), amount,
                 datetime.now().isoformat(sep=" ", timespec="seconds")),
            ).lastrowid
            if amount:
                self._record(number, "Opening deposit", amount, amount)
        return number

    def login(self, number, pin):
        """Check the PIN. Returns the account number, or raises BankError."""
        error = None
        with self._transaction():
            row = self._row(number)
            now = self.clock()
            if row["locked_until"] > now:
                minutes = int((row["locked_until"] - now) // 60) + 1
                error = f"Account is locked. Try again in about {minutes} minute(s)."
            elif hmac.compare_digest(_hash_pin(pin, row["salt"]), row["pin_hash"]):
                self.db.execute(
                    "UPDATE accounts SET failed_attempts = 0, locked_until = 0"
                    " WHERE number = ?", (row["number"],))
            else:
                failed = row["failed_attempts"] + 1
                locked = 0
                if failed >= MAX_ATTEMPTS:
                    failed, locked = 0, now + LOCK_SECONDS
                    error = "Wrong PIN 3 times. Account locked for 5 minutes."
                else:
                    error = f"Wrong PIN. {MAX_ATTEMPTS - failed} attempt(s) left."
                self.db.execute(
                    "UPDATE accounts SET failed_attempts = ?, locked_until = ?"
                    " WHERE number = ?", (failed, locked, row["number"]))
        # Raised after the block so the failed-attempt count is saved.
        if error:
            raise BankError(error)
        return row["number"]

    def get_account(self, number):
        row = self._row(number)
        keys = ("number", "name", "phone", "email", "address", "balance", "created_at")
        return {key: row[key] for key in keys}

    def update_details(self, number, name, phone, email, address):
        details = _check_details(name, phone, email, address)
        with self._transaction():
            account = self._row(number)["number"]
            self.db.execute(
                "UPDATE accounts SET name = ?, phone = ?, email = ?, address = ?"
                " WHERE number = ?", (*details, account))

    def change_pin(self, number, old_pin, new_pin):
        _check_pin(new_pin)
        account = self.login(number, old_pin)
        if old_pin == new_pin:
            raise BankError("New PIN must be different from the current PIN.")
        salt = os.urandom(16)
        with self._transaction():
            self.db.execute(
                "UPDATE accounts SET salt = ?, pin_hash = ? WHERE number = ?",
                (salt, _hash_pin(new_pin, salt), account))

    def close_account(self, number, pin):
        """Deactivate an empty account. Its history stays on record."""
        account = self.login(number, pin)
        with self._transaction():
            if self._row(account)["balance"]:
                raise BankError("Withdraw or transfer the full balance before closing.")
            self.db.execute("UPDATE accounts SET active = 0 WHERE number = ?", (account,))

    # ---- money ----

    def deposit(self, number, amount_text):
        amount = parse_amount(amount_text)
        with self._transaction():
            account = self._row(number)["number"]
            balance = self._change_balance(account, amount)
            self._record(account, "Deposit", amount, balance)
        return balance

    def withdraw(self, number, amount_text):
        amount = parse_amount(amount_text)
        with self._transaction():
            account = self._row(number)["number"]
            balance = self._change_balance(account, -amount)
            self._record(account, "Withdrawal", amount, balance)
        return balance

    def transfer(self, source, target, amount_text):
        amount = parse_amount(amount_text)
        with self._transaction():
            sender = self._row(source)["number"]
            receiver = self._row(target)["number"]
            if sender == receiver:
                raise BankError("You cannot transfer to your own account.")
            balance = self._change_balance(sender, -amount)
            received = self._change_balance(receiver, amount)
            self._record(sender, "Transfer sent", amount, balance, receiver)
            self._record(receiver, "Transfer received", amount, received, sender)
        return balance

    def history(self, number):
        """All transactions for an account, newest first."""
        account = self._row(number)["number"]
        rows = self.db.execute(
            "SELECT created_at, kind, amount, balance_after, other_account"
            " FROM transactions WHERE account = ? ORDER BY id DESC", (account,))
        return [dict(row) for row in rows]
