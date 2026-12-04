from pathlib import Path

SOURCE = Path(__file__).parents[1] / "biznest" / "ui" / "sales_page.py"


def test_item_dialog_uses_standalone_buttons_not_button_box():
    source = SOURCE.read_text(encoding="utf-8")
    child = source.split("class SaleLineDialog", 1)[1].split("class SalesInvoiceDialog", 1)[0]
    assert "QDialogButtonBox(" not in child
    assert 'QPushButton("Save item")' in child
    assert "item_save_button.clicked.connect(self._validate)" in child


def test_manual_add_and_edit_item_paths_use_parent_guard():
    source = SOURCE.read_text(encoding="utf-8")
    assert source.count("self._run_line_dialog(dialog)") == 2
    assert "self.save_button.setEnabled(False)" in source
    assert "self.cancel_button.setEnabled(False)" in source
    assert "self.save_button.setEnabled(previous_save)" in source
    assert "self.cancel_button.setEnabled(previous_cancel)" in source


def test_pos_scan_quick_adds_product_without_opening_child_dialog():
    source = SOURCE.read_text(encoding="utf-8")
    scan = source.split("    def scan_product(self):", 1)[1].split("    def add_line(self):", 1)[0]
    assert "self._add_or_merge_line({" in scan
    assert '"quantity": 1.0' in scan
    assert '"unit_price": float(product.get("selling_price") or 0)' in scan
    assert "self._run_line_dialog" not in scan
    assert "self.refresh_lines()" in scan


def test_pos_scan_increments_quantity_for_existing_product():
    source = SOURCE.read_text(encoding="utf-8")
    scan = source.split("    def scan_product(self):", 1)[1].split("    def add_line(self):", 1)[0]
    assert "self._add_or_merge_line({" in scan
    code = source.split("    def _add_or_merge_line", 1)[1].split("    def _on_quantity_changed", 1)[0]
    assert 'match["quantity"] = float(match.get("quantity", 0)) + float(incoming.get("quantity", 0))' in code
