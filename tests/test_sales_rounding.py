import unittest
from decimal import Decimal
from unittest.mock import patch

from biznest.services.sales_service import calculate_sales_totals


class SalesRoundingTests(unittest.TestCase):
    def test_round_off_adjustment_is_calculated_and_separate(self):
        line = {"quantity": "1", "unit_price": "100.40", "discount_percent": "0", "gst_rate": "0"}
        with patch("biznest.services.preferences_service.get_preferences", return_value={"round_off_total": True, "allow_decimal_quantity": True, "sale_price_inclusive_tax": False}):
            _, totals = calculate_sales_totals([line], "INTRA")
        self.assertEqual(totals["grand_total"], Decimal("100.00"))
        self.assertEqual(totals["round_off_amount"], Decimal("-0.40"))

    def test_round_off_can_be_disabled(self):
        line = {"quantity": "1", "unit_price": "100.40", "discount_percent": "0", "gst_rate": "0"}
        with patch("biznest.services.preferences_service.get_preferences", return_value={"round_off_total": False, "allow_decimal_quantity": True, "sale_price_inclusive_tax": False}):
            _, totals = calculate_sales_totals([line], "INTRA")
        self.assertEqual(totals["grand_total"], Decimal("100.40"))
        self.assertEqual(totals["round_off_amount"], Decimal("0.00"))


if __name__ == "__main__":
    unittest.main()
