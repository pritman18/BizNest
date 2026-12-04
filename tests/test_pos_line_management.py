from pathlib import Path

SOURCE = Path(__file__).parents[1] / "biznest" / "ui" / "sales_page.py"


def test_same_product_merges_only_when_price_and_terms_match():
    source = SOURCE.read_text(encoding="utf-8")
    helper = source.split("    def _add_or_merge_line", 1)[1].split("    def _on_quantity_changed", 1)[0]
    assert 'line.get("product_id") == incoming.get("product_id")' in helper
    terms = source.split("    def _same_price_and_terms", 1)[1].split("    def _add_or_merge_line", 1)[0]
    assert 'float(existing.get("unit_price", 0)) == float(incoming.get("unit_price", 0))' in terms
    assert 'float(existing.get("discount_percent", 0)) == float(incoming.get("discount_percent", 0))' in terms
    assert 'float(existing.get("gst_rate", 0)) == float(incoming.get("gst_rate", 0))' in terms


def test_quantity_is_editable_in_invoice_table_and_updates_totals():
    source = SOURCE.read_text(encoding="utf-8")
    refresh = source.split("    def refresh_lines(self):", 1)[1].split("    def _refresh_totals", 1)[0]
    assert "qty = QDoubleSpinBox()" in refresh
    assert "self.table.setCellWidget(row, 2, qty)" in refresh
    assert "qty.valueChanged.connect" in refresh
    assert "self._refresh_totals()" in refresh


def test_quantity_editor_limits_quantity_to_remaining_stock():
    source = SOURCE.read_text(encoding="utf-8")
    refresh = source.split("    def refresh_lines(self):", 1)[1].split("    def _refresh_totals", 1)[0]
    assert "other_qty = sum(" in refresh
    assert 'available = max(0.0, float((product or {}).get("stock_qty", 0)) - other_qty)' in refresh
    assert "qty.setMaximum(max(minimum, available))" in refresh


def test_version_is_2732():
    config = SOURCE.parents[1] / "config.py"
    assert 'APP_VERSION = "2.7.3.2"' in config.read_text(encoding="utf-8")



def test_discrete_and_fractional_unit_rules_are_explicit():
    source = SOURCE.read_text(encoding="utf-8")
    assert '_DISCRETE_UNITS = {"pcs", "pc", "nos", "no", "number", "unit", "units", "box", "set", "pair", "dozen"}' in source
    assert 'fractional = self._allow_decimal_quantity and _unit_allows_fraction(unit)' in source
    service = SOURCE.parents[1] / "services" / "sales_service.py"
    service_source = service.read_text(encoding="utf-8")
    assert 'quantity must be a whole number.' in service_source


def test_quantity_editor_has_visible_width_and_explicit_contrast():
    source = SOURCE.read_text(encoding="utf-8")
    assert 'qty.setMinimumWidth(96)' in source
    assert 'color: #172033; background: #ffffff' in source
    assert 'self.table.setColumnWidth(2, 118)' in source
