"""Tests for the banking rules. Run with:  python -m unittest"""

import os
import tempfile
import unittest

from bank import Bank, BankError, format_money, parse_amount


class BankTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.bank = Bank(":memory:", clock=lambda: self.now)
        self.a = self.open("Asha Rao", "1000")
        self.b = self.open("Ravi Kumar")

    def tearDown(self):
        self.bank.close()

    def open(self, name, opening=""):
        return self.bank.create_account(
            name, "9876543210", "a@example.com", "Pune", "1234", opening)

    def balance(self, number):
        return self.bank.get_account(number)["balance"]

    def test_amounts(self):
        self.assertEqual(parse_amount("1,500.5"), 150050)
        self.assertEqual(parse_amount("0.01"), 1)
        self.assertEqual(format_money(150005), "Rs 1,500.05")
        for bad in ("", "0", "-5", "abc", "1.234", "nan", "inf", "1e5", "99999999999"):
            with self.subTest(bad=bad), self.assertRaises(BankError):
                parse_amount(bad)

    def test_account_numbers_start_at_10000001(self):
        self.assertEqual((self.a, self.b), (10000001, 10000002))

    def test_deposit_and_withdraw(self):
        self.assertEqual(self.bank.deposit(self.a, "0.10"), 100010)
        self.assertEqual(self.bank.withdraw(self.a, "1000.10"), 0)

    def test_no_overdraft(self):
        with self.assertRaises(BankError):
            self.bank.withdraw(self.a, "1000.01")
        self.assertEqual(self.balance(self.a), 100000)
        self.assertEqual(len(self.bank.history(self.a)), 1)

    def test_transfer_records_both_sides(self):
        self.bank.transfer(self.a, self.b, "250")
        self.assertEqual((self.balance(self.a), self.balance(self.b)), (75000, 25000))
        self.assertEqual(self.bank.history(self.a)[0]["kind"], "Transfer sent")
        self.assertEqual(self.bank.history(self.b)[0]["other_account"], self.a)

    def test_bad_transfers_change_nothing(self):
        for target, amount in ((self.a, "1"), (999, "1"), ("abc", "1"),
                               ("9" * 30, "1"), (self.b, "5000")):
            with self.subTest(target=target), self.assertRaises(BankError):
                self.bank.transfer(self.a, target, amount)
        self.assertEqual((self.balance(self.a), self.balance(self.b)), (100000, 0))

    def test_failure_midway_rolls_back(self):
        def broken(*args):
            raise RuntimeError("power cut")
        self.bank._record = broken
        with self.assertRaises(RuntimeError):
            self.bank.transfer(self.a, self.b, "100")
        self.assertEqual((self.balance(self.a), self.balance(self.b)), (100000, 0))

    def test_lock_after_three_wrong_pins(self):
        for _ in range(3):
            with self.assertRaises(BankError):
                self.bank.login(self.a, "0000")
        with self.assertRaisesRegex(BankError, "locked"):
            self.bank.login(self.a, "1234")
        self.now += 301
        self.assertEqual(self.bank.login(self.a, "1234"), self.a)

    def test_change_pin(self):
        self.bank.change_pin(self.a, "1234", "5678")
        with self.assertRaises(BankError):
            self.bank.login(self.a, "1234")
        self.assertEqual(self.bank.login(self.a, "5678"), self.a)

    def test_update_details_and_validation(self):
        self.bank.update_details(self.a, "Asha R", "9000000000", "x@y.in", "Delhi")
        self.assertEqual(self.bank.get_account(self.a)["address"], "Delhi")
        for args in (("1", "9000000000", "x@y.in", "D"), ("Asha", "123", "x@y.in", "D"),
                     ("Asha", "9000000000", "bad", "D"), ("Asha", "9000000000", "x@y.in", " ")):
            with self.subTest(args=args), self.assertRaises(BankError):
                self.bank.update_details(self.a, *args)

    def test_close_account(self):
        with self.assertRaises(BankError):
            self.bank.close_account(self.a, "1234")
        self.bank.close_account(self.b, "1234")
        with self.assertRaises(BankError):
            self.bank.login(self.b, "1234")
        with self.assertRaises(BankError):
            self.bank.transfer(self.a, self.b, "1")

    def test_data_survives_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "test.db")
            first = Bank(path)
            number = first.create_account(
                "Meera", "9876543210", "m@example.com", "Goa", "4321", "50")
            first.close()
            second = Bank(path)
            self.assertEqual(second.login(number, "4321"), number)
            self.assertEqual(second.get_account(number)["balance"], 5000)
            second.close()


if __name__ == "__main__":
    unittest.main()
