import unittest

from app.money import cents


class MoneyTest(unittest.TestCase):
    def test_d01(self):
        self.assertEqual(cents("3 500,00") + cents("1\u00a0800"), 530000)

    def test_kopecks(self):
        self.assertEqual(cents("125,50") * 3, 37650)
        with self.assertRaises(ValueError):
            cents("0,001")
