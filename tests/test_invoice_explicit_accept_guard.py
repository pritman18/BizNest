from pathlib import Path

SOURCE = Path(__file__).parents[1] / "biznest" / "ui" / "sales_page.py"


def _invoice_dialog_source():
    source = SOURCE.read_text(encoding="utf-8")
    return source.split("class SalesInvoiceDialog", 1)[1].split("class SalesReceiptDialog", 1)[0]


def test_parent_invoice_accept_is_guarded_by_explicit_authorization():
    code = _invoice_dialog_source()
    assert "def accept(self):" in code
    assert "if not self._explicit_save_authorized:" in code
    assert "super().accept()" in code


def test_only_validated_invoice_save_authorizes_parent_accept():
    code = _invoice_dialog_source()
    assert "self._explicit_save_authorized = True" in code
    assert code.count("self._explicit_save_authorized = True") == 1


def test_child_item_dialog_accept_does_not_authorize_parent():
    source = SOURCE.read_text(encoding="utf-8")
    child = source.split("class SaleLineDialog", 1)[1].split("class SalesInvoiceDialog", 1)[0]
    assert "self.accept()" in child
    assert "_explicit_save_authorized" not in child


def test_parent_invoice_done_accepted_is_guarded_too():
    code = _invoice_dialog_source()
    assert "def done(self, result):" in code
    assert "if result == QDialog.DialogCode.Accepted:" in code
    assert "if not self._explicit_save_authorized:" in code
    assert "super().done(result)" in code


def test_scan_field_consumes_enter_in_event_filter():
    code = _invoice_dialog_source()
    assert "self.barcode_input.installEventFilter(self)" in code
    assert "def eventFilter(self, watched, event):" in code
    assert "self.scan_product()" in code
    assert "return True" in code
    assert "self.barcode_input.returnPressed.connect(self.scan_product)" not in code
