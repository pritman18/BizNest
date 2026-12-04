import unittest
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory

from biznest.ui.invoice_document import build_invoice_html


class InvoiceDocumentTests(unittest.TestCase):
    def setUp(self):
        self.business = SimpleNamespace(
            business_name="Demo & Co", address="12 Main Street\nKolkata",
            phone="9000000000", email="demo@example.com", gstin="GSTIN123",
            currency="INR", logo_path="",
        )
        self.invoice = {
            "invoice_number": "SAL-000001", "invoice_date": "2026-11-27",
            "due_date": "2026-12-27", "customer": "Rahul Sharma",
            "customer_address": "Main Road", "customer_city": "Kolkata",
            "customer_state": "West Bengal", "customer_pincode": "700001",
            "customer_gstin": "", "customer_phone": "9999999999",
            "customer_email": "", "customer_reference": "PO-1",
            "supply_type": "INTRA", "subtotal": 300, "discount_total": 30,
            "taxable_total": 270, "cgst_total": 24.3, "sgst_total": 24.3,
            "igst_total": 0, "grand_total": 318.6, "received_total": 318.6,
            "balance": 0, "notes": "Thank you", "is_cancelled": False,
            "items": [{"product": "Test LED Bulb", "sku": "TEST-001",
                "quantity": 2, "unit": "pcs", "unit_price": 150,
                "discount_percent": 10, "taxable_amount": 270, "gst_rate": 18,
                "cgst_amount": 24.3, "sgst_amount": 24.3, "igst_amount": 0,
                "line_total": 318.6}],
        }

    def test_html_contains_business_invoice_and_tax_details(self):
        html = build_invoice_html(self.invoice, self.business)
        self.assertIn("Demo &amp; Co", html)
        self.assertIn("SAL-000001", html)
        self.assertIn("Test LED Bulb", html)
        self.assertIn("CGST", html)
        self.assertIn("318.60", html)


    def test_logo_is_referenced_when_business_has_one(self):
        with TemporaryDirectory() as directory:
            logo = Path(directory) / "business logo.png"
            logo.write_bytes(b"test-image")
            self.business.logo_path = str(logo)
            html = build_invoice_html(self.invoice, self.business)
            self.assertIn("file://", html)
            self.assertIn("business%20logo.png", html)

    def test_professional_layout_and_payment_history(self):
        self.invoice["receipts"] = [
            {"date": "2026-11-27", "amount": 100, "method": "UPI", "reference_number": "UPI-001", "note": ""},
            {"date": "2026-11-27", "amount": 218.6, "method": "UPI", "reference_number": "UPI-002", "note": ""},
        ]
        html = build_invoice_html(self.invoice, self.business)
        self.assertIn("TAX INVOICE", html)
        self.assertIn("BILLED TO", html)
        self.assertIn("PAYMENT TRANSACTIONS", html)
        self.assertIn("UPI-001", html)
        self.assertIn("PAID", html)
        self.assertIn("GRAND TOTAL", html)
        self.assertIn('class="summary-cell" align="right"', html)
        self.assertIn('<table class="totals" width="47%" align="right">', html)
        self.assertIn('.summary-cell { text-align:right; }', html)
        self.assertIn('.totals { width:100%; }', html)

    def test_html_escapes_customer_content(self):
        self.invoice["customer"] = "<script>alert(1)</script>"
        html = build_invoice_html(self.invoice, self.business)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)


if __name__ == "__main__":
    unittest.main()
