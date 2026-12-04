"""Ledger bookkeeping against hand-computed numbers, and proof the invariants bite."""
import unittest

from bt.ledger import Fill, Ledger, LedgerError

class LedgerTest(unittest.TestCase):
    def test_round_trip_with_costs_and_dividend(self):
        L = Ledger(10_000)
        L.apply(Fill(2, "X", 100, 10.0, 1.0, 1, "moo"))
        self.assertAlmostEqual(L.cash, 8_999.0)
        L.dividend("X", 0.5)
        self.assertAlmostEqual(L.cash, 9_049.0)
        L.check({"X": 11.0}, 3)
        L.apply(Fill(4, "X", -100, 12.0, 1.2, 3, "moc"))
        t = L.trades[0]
        self.assertAlmostEqual(t.pnl, 100 * 2.0 - 1.0 - 1.2 + 50.0)            # 247.8
        self.assertAlmostEqual(t.ret, 247.8 / (1000.0 + 1.0))
        self.assertAlmostEqual(L.cash, 10_247.8)
        self.assertAlmostEqual(L.check({}, 4), 10_247.8)

    def test_fifo_partial_close(self):
        L = Ledger(1_000)
        L.apply(Fill(2, "X", 10, 10.0, 0.0, 1, "moo"))
        L.apply(Fill(3, "X", 10, 20.0, 0.0, 2, "moo"))
        L.apply(Fill(4, "X", -15, 30.0, 0.0, 3, "moo"))
        self.assertEqual([(t.qty, t.entry_price, t.pnl) for t in L.trades], [(10, 10.0, 200.0), (5, 20.0, 50.0)])
        self.assertEqual(L.qty("X"), 5)
        self.assertAlmostEqual(L.check({"X": 30.0}, 4), 1_000 + 250 + 5 * 10)

    def test_same_bar_fill_is_rejected(self):
        with self.assertRaises(LedgerError):
            Ledger(1_000).apply(Fill(5, "X", 1, 10.0, 0.0, 5, "moo"))

    def test_overselling_is_rejected(self):
        L = Ledger(1_000)
        L.apply(Fill(2, "X", 1, 10.0, 0.0, 1, "moo"))
        with self.assertRaises(LedgerError):
            L.apply(Fill(3, "X", -2, 10.0, 0.0, 2, "moo"))

    def test_negative_cash_is_caught(self):
        L = Ledger(100)
        L.apply(Fill(2, "X", 20, 10.0, 0.0, 1, "moo"))
        with self.assertRaises(LedgerError):
            L.check({"X": 10.0}, 2)

    def test_tampering_breaks_reconciliation(self):
        # the invariant must detect a bookkeeping error of even one cent
        L = Ledger(10_000)
        L.apply(Fill(2, "X", 100, 10.0, 1.0, 1, "moo"))
        L.check({"X": 10.0}, 2)
        L.cash += 0.01
        with self.assertRaises(LedgerError):
            L.check({"X": 10.0}, 2)

if __name__ == "__main__":
    unittest.main()
