"""BankEase desktop app. Run with:  python app.py"""

import sqlite3
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from bank import Bank, BankError, format_money, parse_amount

DB_PATH = Path(__file__).with_name("bankease.db")
DETAIL_FIELDS = [("name", "Full name"), ("phone", "Phone (10 digits)"),
                 ("email", "Email"), ("address", "Address")]


def make_form(parent, fields, secret=()):
    """Build labelled text boxes. Returns {key: Entry}."""
    entries = {}
    for row, (key, label) in enumerate(fields):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=6, pady=5)
        entry = ttk.Entry(parent, width=34, show="*" if key in secret else "")
        entry.grid(row=row, column=1, sticky="we", padx=6, pady=5)
        entries[key] = entry
    return entries


class BankEaseApp(tk.Tk):
    def __init__(self, bank):
        super().__init__()
        self.bank = bank
        self.account = None  # account number of the logged-in customer
        self.screen = None
        self.title("BankEase")
        self.geometry("760x500")
        self.minsize(720, 460)
        ttk.Style(self).theme_use("clam")
        self.show_login()

    def new_screen(self):
        if self.screen:
            self.screen.destroy()
        self.screen = ttk.Frame(self, padding=20)
        self.screen.pack(fill="both", expand=True)
        return self.screen

    def run(self, action):
        """Run an action and show any problem in a message box."""
        try:
            action()
        except BankError as error:
            messagebox.showerror("BankEase", str(error), parent=self)
        except sqlite3.Error as error:
            messagebox.showerror("BankEase", f"Database problem: {error}", parent=self)

    def button(self, parent, text, action):
        return ttk.Button(parent, text=text, command=lambda: self.run(action))

    def info(self, text):
        messagebox.showinfo("BankEase", text, parent=self)

    # ---- login and sign-up ----

    def show_login(self):
        self.account = None
        screen = self.new_screen()
        ttk.Label(screen, text="BankEase", font=("", 24, "bold")).pack(pady=(30, 20))
        box = ttk.Frame(screen)
        box.pack()
        self.login_form = make_form(
            box, [("number", "Account number"), ("pin", "PIN")], secret=("pin",))
        self.button(box, "Log in", self.do_login).grid(
            row=2, column=1, sticky="we", padx=6, pady=(12, 4))
        self.button(box, "Open a new account", self.show_signup).grid(
            row=3, column=1, sticky="we", padx=6)
        self.login_form["pin"].bind("<Return>", lambda _: self.run(self.do_login))
        self.login_form["number"].focus()

    def do_login(self):
        form = self.login_form
        try:
            self.account = self.bank.login(form["number"].get(), form["pin"].get())
        finally:
            form["pin"].delete(0, "end")
        self.show_dashboard()

    def show_signup(self):
        screen = self.new_screen()
        ttk.Label(screen, text="Open a new account", font=("", 16, "bold")).pack(pady=10)
        box = ttk.Frame(screen)
        box.pack()
        self.signup_form = make_form(
            box, DETAIL_FIELDS + [("pin", "Choose a 4-digit PIN"),
                                  ("confirm", "Confirm PIN"),
                                  ("opening", "Opening deposit (optional)")],
            secret=("pin", "confirm"))
        self.button(box, "Create account", self.do_signup).grid(
            row=7, column=1, sticky="we", padx=6, pady=(12, 4))
        self.button(box, "Back", self.show_login).grid(row=8, column=1, sticky="we", padx=6)

    def do_signup(self):
        values = {key: entry.get() for key, entry in self.signup_form.items()}
        if values["pin"] != values.pop("confirm"):
            raise BankError("The two PINs do not match.")
        number = self.bank.create_account(**values)
        self.info(f"Account created.\nYour account number is {number}.\n"
                  "Note it down: you need it to log in.")
        self.show_login()
        self.login_form["number"].insert(0, str(number))
        self.login_form["pin"].focus()

    # ---- dashboard ----

    def show_dashboard(self):
        screen = self.new_screen()
        top = ttk.Frame(screen)
        top.pack(fill="x")
        self.greeting = ttk.Label(top, font=("", 14, "bold"))
        self.greeting.pack(side="left")
        self.button(top, "Log out", self.show_login).pack(side="right")
        self.balance_label = ttk.Label(screen, font=("", 20))
        self.balance_label.pack(anchor="w", pady=10)

        tabs = ttk.Notebook(screen)
        tabs.pack(fill="both", expand=True)
        pages = {}
        for title in ("Deposit / Withdraw", "Transfer", "History",
                      "Account details", "Security"):
            pages[title] = ttk.Frame(tabs, padding=15)
            tabs.add(pages[title], text=title)

        page = pages["Deposit / Withdraw"]
        self.cash_form = make_form(page, [("amount", "Amount (Rs)")])
        self.button(page, "Deposit", self.do_deposit).grid(
            row=1, column=1, sticky="we", padx=6, pady=(10, 4))
        self.button(page, "Withdraw", self.do_withdraw).grid(
            row=2, column=1, sticky="we", padx=6)

        page = pages["Transfer"]
        self.transfer_form = make_form(
            page, [("target", "Recipient account number"), ("amount", "Amount (Rs)")])
        self.button(page, "Transfer", self.do_transfer).grid(
            row=2, column=1, sticky="we", padx=6, pady=10)

        page = pages["History"]
        columns = [("created_at", "Date and time", 150), ("kind", "Type", 120),
                   ("amount", "Amount", 110), ("balance_after", "Balance", 110),
                   ("other_account", "Other account", 100)]
        self.table = ttk.Treeview(page, columns=[c[0] for c in columns], show="headings")
        for key, title, width in columns:
            self.table.heading(key, text=title)
            self.table.column(key, width=width, anchor="w")
        scroll = ttk.Scrollbar(page, command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)

        page = pages["Account details"]
        self.detail_form = make_form(page, DETAIL_FIELDS)
        account = self.bank.get_account(self.account)
        for key, entry in self.detail_form.items():
            entry.insert(0, account[key])
        self.button(page, "Save changes", self.do_update).grid(
            row=4, column=1, sticky="we", padx=6, pady=10)

        page = pages["Security"]
        self.pin_form = make_form(
            page, [("old", "Current PIN"), ("new", "New PIN"), ("confirm", "Confirm new PIN")],
            secret=("old", "new", "confirm"))
        self.button(page, "Change PIN", self.do_change_pin).grid(
            row=3, column=1, sticky="we", padx=6, pady=(10, 20))
        ttk.Label(page, text="To close: balance must be zero; enter current PIN above.").grid(
            row=4, column=0, columnspan=2, sticky="w", padx=6)
        self.button(page, "Close account", self.do_close).grid(
            row=5, column=1, sticky="we", padx=6, pady=6)
        self.refresh()

    def refresh(self):
        account = self.bank.get_account(self.account)
        self.greeting.config(text=f"{account['name']}  |  A/C {account['number']}")
        self.balance_label.config(text=f"Balance: {format_money(account['balance'])}")
        self.table.delete(*self.table.get_children())
        for row in self.bank.history(self.account):
            self.table.insert("", "end", values=(
                row["created_at"], row["kind"], format_money(row["amount"]),
                format_money(row["balance_after"]), row["other_account"] or "-"))

    def finish(self, form, message):
        for entry in form.values():
            entry.delete(0, "end")
        self.refresh()
        self.info(message)

    def do_deposit(self):
        self.bank.deposit(self.account, self.cash_form["amount"].get())
        self.finish(self.cash_form, "Deposit successful.")

    def do_withdraw(self):
        self.bank.withdraw(self.account, self.cash_form["amount"].get())
        self.finish(self.cash_form, "Withdrawal successful.")

    def do_transfer(self):
        target = self.transfer_form["target"].get().strip()
        amount = self.transfer_form["amount"].get().strip()
        name = self.bank.get_account(target)["name"]
        shown = format_money(parse_amount(amount))  # reject bad input before confirming
        if messagebox.askyesno(
                "Confirm transfer", f"Send {shown} to {name} (A/C {target})?",
                parent=self):
            self.bank.transfer(self.account, target, amount)
            self.finish(self.transfer_form, "Transfer successful.")

    def do_update(self):
        self.bank.update_details(
            self.account, **{k: e.get() for k, e in self.detail_form.items()})
        self.refresh()
        self.info("Details updated.")

    def do_change_pin(self):
        old, new, confirm = (self.pin_form[k].get() for k in ("old", "new", "confirm"))
        if new != confirm:
            raise BankError("The two new PINs do not match.")
        self.bank.change_pin(self.account, old, new)
        self.finish(self.pin_form, "PIN changed.")

    def do_close(self):
        if messagebox.askyesno("Close account", "Close this account permanently?",
                               parent=self):
            self.bank.close_account(self.account, self.pin_form["old"].get())
            self.info("Account closed.")
            self.show_login()


if __name__ == "__main__":
    bank = Bank(DB_PATH)
    try:
        BankEaseApp(bank).mainloop()
    finally:
        bank.close()
