"""The owner, 22 Dec 2026: sessions run on Opus 5.6 and Sonnet 5.6. A model the price table lacks has
no cost in call_cost, so the reports and the 3x money stop would not see its spend. Prices are the
published ones (platform.claude.com pricing, read 22 Dec 2026)."""
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentlog  # noqa: E402


class Model56Prices(unittest.TestCase):
    def test_the_56_models_are_priced_as_published(self):
        prices = {p[0]: p[1:6] for p in agentlog.PRICES}
        self.assertEqual(prices.get('claude-opus-5-6'), (4, 5, 8, 0.2, 20))
        self.assertEqual(prices.get('claude-sonnet-5-6'), (2, 2.5, 4, 0.1, 10))


if __name__ == '__main__':
    unittest.main()
