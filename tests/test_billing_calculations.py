import unittest
from decimal import Decimal
from unittest.mock import patch

from biznest.services.sales_service import calculate_line


class BillingCalculationTests(unittest.TestCase):
    @patch('biznest.services.preferences_service.get_preferences', return_value={
        'allow_decimal_quantity': True,
        'sale_price_inclusive_tax': False,
    })
    def test_tax_exclusive_price_keeps_existing_calculation(self, _prefs):
        result = calculate_line({
            'quantity': 1, 'unit_price': 118, 'discount_percent': 0, 'gst_rate': 18,
        }, 'INTRA')
        self.assertEqual(result['taxable_amount'], Decimal('118.00'))
        self.assertEqual(result['cgst_amount'], Decimal('10.62'))
        self.assertEqual(result['sgst_amount'], Decimal('10.62'))
        self.assertEqual(result['line_total'], Decimal('139.24'))

    @patch('biznest.services.preferences_service.get_preferences', return_value={
        'allow_decimal_quantity': True,
        'sale_price_inclusive_tax': True,
    })
    def test_tax_inclusive_price_extracts_tax(self, _prefs):
        result = calculate_line({
            'quantity': 1, 'unit_price': 118, 'discount_percent': 0, 'gst_rate': 18,
        }, 'INTRA')
        self.assertEqual(result['taxable_amount'], Decimal('100.00'))
        self.assertEqual(result['cgst_amount'], Decimal('9.00'))
        self.assertEqual(result['sgst_amount'], Decimal('9.00'))
        self.assertEqual(result['line_total'], Decimal('118.00'))

    @patch('biznest.services.preferences_service.get_preferences', return_value={
        'allow_decimal_quantity': True,
        'sale_price_inclusive_tax': True,
    })
    def test_tax_inclusive_price_with_discount(self, _prefs):
        result = calculate_line({
            'quantity': 2, 'unit_price': 118, 'discount_percent': 10, 'gst_rate': 18,
        }, 'INTRA')
        self.assertEqual(result['base_amount'], Decimal('200.00'))
        self.assertEqual(result['discount_amount'], Decimal('20.00'))
        self.assertEqual(result['taxable_amount'], Decimal('180.00'))
        self.assertEqual(result['line_total'], Decimal('212.40'))


if __name__ == '__main__':
    unittest.main()
