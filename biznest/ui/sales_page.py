from decimal import Decimal

from PySide6.QtCore import QDate, Qt, QMarginsF, QEvent
from PySide6.QtGui import QTextDocument, QPageSize, QPageLayout
from PySide6.QtPrintSupport import QPrinter, QPrintDialog
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QSpinBox, QFormLayout, QFrame, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidget,
    QInputDialog, QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget, QFileDialog,
)
from .date_picker import BizNestDateEdit

from ..services.business_service import get_business
from .invoice_document import build_invoice_html
from ..services.sales_service import (
    SalesError, calculate_line, cancel_sales_invoice,
    create_sales_invoice, get_sales_invoice,
    list_active_customers, list_sale_products, list_sales_invoices,
    record_sales_receipt, sales_summary, find_product_by_barcode, product_price_history,
)


def _money(value):
    return f"₹ {float(value or 0):,.2f}"


def _qty(value):
    return f"{float(value or 0):,.3f}".rstrip("0").rstrip(".")


_DISCRETE_UNITS = {"pcs", "pc", "nos", "no", "number", "unit", "units", "box", "set", "pair", "dozen"}


def _unit_allows_fraction(unit):
    return str(unit or "pcs").strip().lower() not in _DISCRETE_UNITS


class SaleLineDialog(QDialog):
    def __init__(self, parent=None, line=None):
        super().__init__(parent)
        self.setWindowTitle("Edit sales item" if line else "Add sales item")
        self.setMinimumWidth(470)
        line = line or {}
        from ..services.preferences_service import get_preferences
        preferences = get_preferences()
        root = QVBoxLayout(self)
        form = QFormLayout()
        self.product = QComboBox()
        self.product.setMinimumWidth(285)
        products = list_sale_products()
        for product in products:
            self.product.addItem(
                f"{product['sku']} — {product['name']}  ·  Stock {_qty(product['stock_qty'])} {product['unit']}",
                product["id"],
            )
        if line:
            index = self.product.findData(line.get("product_id"))
            if index >= 0:
                self.product.setCurrentIndex(index)
        selected = next((p for p in products if p["id"] == self.product.currentData()), None)
        default_price = line.get("unit_price", selected["selling_price"] if selected else 0)
        self._products_by_id = {p["id"]: p for p in products}
        selected_unit = selected.get("unit", "pcs") if selected else "pcs"
        quantity_decimals = 3 if (_unit_allows_fraction(selected_unit) and preferences.get("allow_decimal_quantity", True)) else 0
        quantity_minimum = 0.001 if quantity_decimals else 1
        self.quantity = self._spin(line.get("quantity", 1), quantity_decimals, quantity_minimum, 999999999)
        self.product.currentIndexChanged.connect(self._update_quantity_precision)
        self.unit_price = self._spin(default_price, 2, 0, 999999999, "₹ ")
        self.unit_price.setEnabled(bool(preferences.get("allow_sale_price_change", True)))
        if not self.unit_price.isEnabled():
            self.unit_price.setToolTip("Sale price changes are disabled in General Settings.")
        self.discount = self._spin(line.get("discount_percent", 0), 2, 0, 100, "%")
        self.gst = self._spin(line.get("gst_rate", 0), 2, 0, 100, "%")
        form.addRow("Product", self.product)
        form.addRow("Quantity", self.quantity)
        price_label = "Unit selling price (including GST)" if preferences.get("sale_price_inclusive_tax", False) else "Unit selling price (before GST)"
        form.addRow(price_label, self.unit_price)
        form.addRow("Discount", self.discount)
        form.addRow("GST rate", self.gst)
        self.price_history_label = QLabel("")
        self.price_history_label.setObjectName("Muted")
        self.price_history_label.setWordWrap(True)
        form.addRow("Price history", self.price_history_label)
        self.product.currentIndexChanged.connect(self.refresh_price_history)
        self.refresh_price_history()
        root.addLayout(form)
        helper = QLabel("Sales reduce available stock. The invoice cannot be saved if total quantities exceed stock on hand.")
        helper.setObjectName("Muted")
        helper.setWordWrap(True)
        root.addWidget(helper)
        # Standalone buttons avoid nested QDialogButtonBox accept/reject roles.
        item_buttons = QHBoxLayout()
        item_buttons.addStretch(1)
        item_save_button = QPushButton("Save item")
        item_cancel_button = QPushButton("Cancel")
        for button in (item_save_button, item_cancel_button):
            button.setAutoDefault(False)
            button.setDefault(False)
        item_save_button.clicked.connect(self._validate)
        item_cancel_button.clicked.connect(self.reject)
        item_buttons.addWidget(item_save_button)
        item_buttons.addWidget(item_cancel_button)
        root.addLayout(item_buttons)
        if not products:
            item_save_button.setEnabled(False)
            root.insertWidget(0, QLabel("No products currently have available stock."))

    @staticmethod
    def _spin(value, decimals, minimum, maximum, prefix=""):
        spin = QDoubleSpinBox()
        spin.setRange(minimum, maximum)
        spin.setDecimals(decimals)
        spin.setValue(float(value or 0))
        spin.setGroupSeparatorShown(True)
        if prefix:
            spin.setPrefix(prefix if prefix.endswith(" ") else f"{prefix} ")
        return spin

    def _update_quantity_precision(self):
        from ..services.preferences_service import get_preferences
        product = self._products_by_id.get(self.product.currentData())
        fractional = bool(product and _unit_allows_fraction(product.get("unit"))) and bool(get_preferences().get("allow_decimal_quantity", True))
        decimals = 3 if fractional else 0
        value = self.quantity.value()
        self.quantity.setDecimals(decimals)
        self.quantity.setMinimum(0.001 if decimals else 1)
        self.quantity.setSingleStep(0.1 if decimals else 1)
        self.quantity.setValue(max(self.quantity.minimum(), value))

    def refresh_price_history(self):
        product_id = self.product.currentData()
        if product_id is None:
            self.price_history_label.setText("No price history available.")
            return
        try:
            history = product_price_history(product_id, limit=5)
            from ..services.preferences_service import get_preferences
            prefs = get_preferences()
            last_purchase = history.get("last_purchase_price")
            recent = history.get("recent_sale_prices", [])
            parts = []
            if prefs.get("show_last_purchase_price", True):
                parts.append(f"Last purchase: {_money(last_purchase) if last_purchase is not None else '—'}")
            if prefs.get("show_last_five_sale_prices", False):
                if recent:
                    values = ", ".join(_money(row["unit_price"]) for row in recent[:5])
                    parts.append(f"Recent sale prices: {values}")
                else:
                    parts.append("Recent sale prices: —")
            self.price_history_label.setVisible(bool(parts))
            self.price_history_label.setText("   ·   ".join(parts))
        except Exception:
            self.price_history_label.setText("Price history is currently unavailable.")

    def _validate(self):
        if self.product.currentData() is None:
            QMessageBox.warning(self, "Product required", "Select a product with available stock.")
            return
        self.accept()

    def values(self):
        return {
            "product_id": self.product.currentData(),
            "quantity": self.quantity.value(),
            "unit_price": self.unit_price.value(),
            "discount_percent": self.discount.value(),
            "gst_rate": self.gst.value(),
        }


class SalesInvoiceDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        # Fail closed: the parent invoice dialog may only be accepted by its
        # own validated Save action. Child item-dialog acceptance must never
        # be able to finish this parent dialog.
        self._explicit_save_authorized = False
        self.setWindowTitle("New sales invoice")
        from ..services.preferences_service import get_preferences
        preferences = get_preferences()
        self.pos_mode = preferences.get("billing_engine") == "Point of Sale"
        self.barcode_enabled = bool(preferences.get("barcode_quick_billing"))
        self.resize(1180, 820) if self.pos_mode else self.resize(1020, 760)
        self.lines = []
        self._allow_decimal_quantity = bool(preferences.get("allow_decimal_quantity", True))
        root = QVBoxLayout(self)

        header = QFormLayout()
        self.customer = QComboBox()
        self.customer.setMinimumWidth(320)
        customers = list_active_customers()
        for customer in customers:
            self.customer.addItem(f"{customer['code']} — {customer['name']}", customer["id"])
        self.customer_reference = QLineEdit()
        self.customer_reference.setPlaceholderText("Optional PO / customer reference")
        self.invoice_date = BizNestDateEdit(QDate.currentDate())
        self.invoice_date.setCalendarPopup(True)
        self.due_date = BizNestDateEdit(QDate.currentDate().addDays(30))
        self.due_date.setCalendarPopup(True)
        self.supply_type = QComboBox()
        self.supply_type.addItem("Intra-state · CGST + SGST", "INTRA")
        self.supply_type.addItem("Inter-state · IGST", "INTER")
        self.supply_type.currentIndexChanged.connect(self.refresh_lines)
        header.addRow("Customer *", self.customer)
        header.addRow("Customer reference", self.customer_reference)
        header.addRow("Invoice date", self.invoice_date)
        header.addRow("Due date", self.due_date)
        header.addRow("GST supply type", self.supply_type)
        root.addLayout(header)

        scan_bar = QHBoxLayout()
        self.barcode_input = QLineEdit()
        self.barcode_input.setPlaceholderText("Scan barcode or type SKU, then press Enter")
        # Consume Enter at the scan field itself so it cannot propagate to
        # a parent/default dialog button and accidentally accept the invoice.
        self.barcode_input.installEventFilter(self)
        self.barcode_input.setVisible(self.barcode_enabled or self.pos_mode)
        if self.pos_mode:
            self.barcode_input.setMinimumHeight(38)
            self.barcode_input.setStyleSheet("font-size: 12pt; font-weight: 600;")
        scan_bar.addWidget(QLabel("Quick scan" if not self.pos_mode else "POS · Scan item"))
        scan_bar.addWidget(self.barcode_input, 1)
        root.addLayout(scan_bar)

        line_bar = QHBoxLayout()
        add = QPushButton("Add product"); add.setObjectName("Primary"); add.clicked.connect(self.add_line)
        edit = QPushButton("Edit item"); edit.setObjectName("Secondary"); edit.clicked.connect(self.edit_line)
        remove = QPushButton("Remove item"); remove.setObjectName("Secondary"); remove.clicked.connect(self.remove_line)
        line_bar.addWidget(add); line_bar.addWidget(edit); line_bar.addWidget(remove); line_bar.addStretch(1)
        root.addLayout(line_bar)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["Product", "SKU", "Qty", "Unit price", "Discount", "GST", "Tax", "Line total"])
        hv = self.table.horizontalHeader(); hv.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, 8): hv.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        hv.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(2, 118)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.doubleClicked.connect(lambda *_: self.edit_line())
        root.addWidget(self.table, 1)

        self.totals_label = QLabel("Subtotal: ₹ 0.00   Discount: ₹ 0.00   Tax: ₹ 0.00   Grand total: ₹ 0.00")
        self.totals_label.setWordWrap(True)
        self.totals_label.setStyleSheet("font-size: 11pt; font-weight: 650; background: transparent;")
        root.addWidget(self.totals_label)

        payment = QFormLayout()
        self.initial_receipt = QDoubleSpinBox(); self.initial_receipt.setRange(0, 999999999); self.initial_receipt.setDecimals(2)
        self.initial_receipt.setPrefix("₹ "); self.initial_receipt.setGroupSeparatorShown(True)
        self.initial_receipt.setKeyboardTracking(False)
        self.receipt_method = QComboBox()
        self.receipt_method.addItem("Select payment method", None)
        for method in ["Cash", "Bank transfer", "UPI", "Cheque", "Card", "Other"]:
            self.receipt_method.addItem(method, method)
        from ..services.preferences_service import get_preferences
        default_account = str(get_preferences().get("default_receipt_account", "Cash Account"))
        default_method = {"Cash Account": "Cash", "Bank / UPI Account": "Bank transfer"}.get(default_account)
        if default_method:
            self.receipt_method.setCurrentIndex(self.receipt_method.findData(default_method))
        self.receipt_reference = QLineEdit(); self.receipt_reference.setPlaceholderText("Optional transaction reference")
        self.notes = QTextEdit(); self.notes.setFixedHeight(52)
        payment.addRow("Payment received now", self.initial_receipt)
        payment.addRow("Receipt method", self.receipt_method)
        payment.addRow("Receipt reference", self.receipt_reference)
        payment.addRow("Notes", self.notes)
        root.addLayout(payment)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Save sales invoice")
        # Invoice creation must require an explicit click on this dialog's
        # own Save button; never inherit Enter/default-button activation.
        self.save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        self.cancel_button = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        for button in (self.save_button, self.cancel_button):
            button.setAutoDefault(False)
            button.setDefault(False)
        self.save_button.clicked.connect(lambda _checked=False: self._validate_accept())
        self.cancel_button.clicked.connect(self.reject)
        root.addWidget(buttons)
        if not customers:
            self.save_button.setEnabled(False)
            root.insertWidget(0, QLabel("No active customers found. Add or reactivate a customer before creating an invoice."))
        if not list_sale_products():
            self.save_button.setEnabled(False)
            root.insertWidget(0, QLabel("No products have available stock. Receive stock before creating a sales invoice."))
        self.refresh_lines()
        if self.pos_mode or self.barcode_enabled:
            self.barcode_input.setFocus()

    def _run_line_dialog(self, dialog):
        """Run a child line editor while parent invoice actions are disabled."""
        previous_save = self.save_button.isEnabled()
        previous_cancel = self.cancel_button.isEnabled()
        self.save_button.setEnabled(False)
        self.cancel_button.setEnabled(False)
        try:
            return dialog.exec()
        finally:
            self.save_button.setEnabled(previous_save)
            self.cancel_button.setEnabled(previous_cancel)
            self.raise_()
            self.activateWindow()

    def eventFilter(self, watched, event):
        if watched is self.barcode_input and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.scan_product()
                return True
        return super().eventFilter(watched, event)

    def scan_product(self):
        code = self.barcode_input.text().strip()
        if not code:
            return
        product = find_product_by_barcode(code)
        if not product:
            QMessageBox.information(self, "Product not found", f"No product matches barcode/SKU {code}.")
            self.barcode_input.selectAll()
            self.barcode_input.setFocus()
            return
        if float(product.get("stock_qty") or 0) <= 0:
            QMessageBox.warning(self, "Out of stock", f"{product['name']} has no available stock.")
            self.barcode_input.clear()
            return
        # POS scanning is a quick-add action: do not open the item editor.
        # Opening a nested dialog from QLineEdit.returnPressed can interfere
        # with keyboard/default-button handling in the parent invoice dialog.
        # Use the product's configured selling price and the standard defaults
        # from SaleLineDialog (quantity 1, no discount, no GST override).
        self._add_or_merge_line({
            "product_id": product["id"],
            "quantity": 1.0,
            "unit_price": float(product.get("selling_price") or 0),
            "discount_percent": 0.0,
            "gst_rate": 0.0,
        })
        self.refresh_lines()
        self.barcode_input.clear()
        self.barcode_input.setFocus()

    @staticmethod
    def _same_price_and_terms(existing, incoming):
        # Keep rows separate if price, discount, or GST differ; merging those
        # would silently change the commercial terms of one of the entries.
        return (
            float(existing.get("unit_price", 0)) == float(incoming.get("unit_price", 0))
            and float(existing.get("discount_percent", 0)) == float(incoming.get("discount_percent", 0))
            and float(existing.get("gst_rate", 0)) == float(incoming.get("gst_rate", 0))
        )

    def _add_or_merge_line(self, incoming):
        match = next((line for line in self.lines
                      if line.get("product_id") == incoming.get("product_id")
                      and self._same_price_and_terms(line, incoming)), None)
        if match is not None:
            match["quantity"] = float(match.get("quantity", 0)) + float(incoming.get("quantity", 0))
        else:
            self.lines.append(dict(incoming))

    def _on_quantity_changed(self, row, value):
        if row < 0 or row >= len(self.lines):
            return
        self.lines[row]["quantity"] = float(value)
        self._refresh_totals()

    def add_line(self):
        dialog = SaleLineDialog(self)
        if self._run_line_dialog(dialog) == QDialog.DialogCode.Accepted:
            self._add_or_merge_line(dialog.values())
            self.refresh_lines()

    def edit_line(self):
        row = self.table.currentRow()
        if row < 0 or row >= len(self.lines):
            QMessageBox.information(self, "Select an item", "Select a sales item first.")
            return
        dialog = SaleLineDialog(self, self.lines[row])
        if self._run_line_dialog(dialog) == QDialog.DialogCode.Accepted:
            self.lines[row] = dialog.values()
            self.refresh_lines()

    def remove_line(self):
        row = self.table.currentRow()
        if row < 0 or row >= len(self.lines):
            QMessageBox.information(self, "Select an item", "Select a sales item first.")
            return
        del self.lines[row]
        self.refresh_lines()

    def refresh_lines(self):
        self.table.setRowCount(len(self.lines))
        products = {p["id"]: p for p in list_sale_products()}
        for row, line in enumerate(self.lines):
            product = products.get(line["product_id"])
            try:
                calc = calculate_line(line, self.supply_type.currentData())
                tax = calc["cgst_amount"] + calc["sgst_amount"] + calc["igst_amount"]
                vals = [product["name"] if product else "Unavailable", product["sku"] if product else "—",
                        "", _money(line["unit_price"]), f"{float(line['discount_percent']):g}%",
                        f"{float(line['gst_rate']):g}%", _money(tax), _money(calc["line_total"])]
            except SalesError as error:
                vals = [str(error), "", "", "", "", "", "", ""]
            for col, value in enumerate(vals):
                item = QTableWidgetItem(str(value))
                if col in (2, 3, 6, 7):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, col, item)

            # Quantity is directly editable in the invoice table. The maximum
            # is the product's current stock less quantities on other rows.
            unit = (product or {}).get("unit", "pcs")
            fractional = self._allow_decimal_quantity and _unit_allows_fraction(unit)
            decimals = 3 if fractional else 0
            minimum = 0.001 if fractional else 1
            qty = QDoubleSpinBox()
            qty.setDecimals(decimals)
            qty.setRange(minimum, 999999999)
            other_qty = sum(float(other.get("quantity", 0)) for i, other in enumerate(self.lines)
                            if i != row and other.get("product_id") == line.get("product_id"))
            available = max(0.0, float((product or {}).get("stock_qty", 0)) - other_qty)
            qty.setMaximum(max(minimum, available))
            qty.setSingleStep(0.1 if fractional else 1.0)
            qty.setKeyboardTracking(False)
            qty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            qty.setMinimumWidth(96)
            qty.setMinimumHeight(28)
            qty.setStyleSheet("QDoubleSpinBox { color: #172033; background: #ffffff; padding: 2px 22px 2px 4px; min-width: 88px; }")
            qty.setValue(min(float(line.get("quantity", minimum)), qty.maximum()))
            qty.setToolTip("Edit quantity directly. Whole-number units (pcs, Nos, box, set, pair) do not allow fractions. Total quantity cannot exceed available stock.")
            qty.valueChanged.connect(lambda value, r=row: self._on_quantity_changed(r, value))
            self.table.setCellWidget(row, 2, qty)
        self._refresh_totals()

    def _refresh_totals(self):
        supply_type = self.supply_type.currentData()
        totals = {k: Decimal("0.00") for k in ["subtotal", "discount_total", "taxable_total", "cgst_total", "sgst_total", "igst_total", "grand_total"]}
        for line in self.lines:
            try:
                calc = calculate_line(line, supply_type)
                totals["subtotal"] += calc["base_amount"]
                totals["discount_total"] += calc["discount_amount"]
                totals["taxable_total"] += calc["taxable_amount"]
                totals["cgst_total"] += calc["cgst_amount"]
                totals["sgst_total"] += calc["sgst_amount"]
                totals["igst_total"] += calc["igst_amount"]
                totals["grand_total"] += calc["line_total"]
            except SalesError:
                continue
        tax_total = totals["cgst_total"] + totals["sgst_total"] + totals["igst_total"]
        self.totals_label.setText(
            f"Subtotal: {_money(totals['subtotal'])}   Discount: {_money(totals['discount_total'])}   "
            f"Taxable: {_money(totals['taxable_total'])}   Tax: {_money(tax_total)}   "
            f"Grand total: {_money(totals['grand_total'])}"
        )
        self._current_total = totals["grand_total"]

    def accept(self):
        """Reject every implicit accept; only validated invoice Save may close."""
        if not self._explicit_save_authorized:
            return
        super().accept()

    def done(self, result):
        """Guard QDialog.done(Accepted), which can bypass accept() overrides."""
        if result == QDialog.DialogCode.Accepted:
            if not self._explicit_save_authorized:
                return
            self._explicit_save_authorized = False
        super().done(result)

    def _validate_accept(self):
        self.initial_receipt.interpretText()
        if self.customer.currentData() is None:
            QMessageBox.warning(self, "Customer required", "Select an active customer.")
            return
        if not self.lines:
            QMessageBox.warning(self, "Products required", "Add at least one product.")
            return
        if Decimal(str(self.initial_receipt.value())) > self._current_total:
            QMessageBox.warning(self, "Receipt too high", "Initial receipt cannot exceed the invoice total.")
            return
        if self.initial_receipt.value() > 0 and self.receipt_method.currentData() is None:
            QMessageBox.warning(self, "Payment method required", "Select the method used for the initial receipt.")
            self.receipt_method.setFocus()
            return
        self._explicit_save_authorized = True
        self.accept()

    def values(self):
        self.initial_receipt.interpretText()
        return {
            "customer_id": self.customer.currentData(),
            "customer_reference": self.customer_reference.text(),
            "invoice_date": self.invoice_date.date().toString("yyyy-MM-dd"),
            "due_date": self.due_date.date().toString("yyyy-MM-dd"),
            "supply_type": self.supply_type.currentData(),
            "items": list(self.lines),
            "initial_receipt": self.initial_receipt.value(),
            "initial_receipt_method": self.receipt_method.currentData(),
            "initial_receipt_reference": self.receipt_reference.text(),
            "notes": self.notes.toPlainText(),
        }


class SalesReceiptDialog(QDialog):
    def __init__(self, parent=None, invoice=None):
        super().__init__(parent)
        invoice = invoice or {}
        self.setWindowTitle(f"Record receipt — {invoice.get('invoice_number', '')}")
        root = QVBoxLayout(self)
        root.addWidget(QLabel(f"Customer: {invoice.get('customer', '')}"))
        root.addWidget(QLabel(f"Outstanding: {_money(invoice.get('balance', 0))}"))
        form = QFormLayout()
        self.amount = QDoubleSpinBox(); self.amount.setRange(0.01, max(0.01, float(invoice.get("balance", 0))))
        self.amount.setDecimals(2); self.amount.setPrefix("₹ "); self.amount.setValue(float(invoice.get("balance", 0)))
        self.receipt_date = BizNestDateEdit(QDate.currentDate()); self.receipt_date.setCalendarPopup(True)
        self.method = QComboBox()
        self.method.addItem("Select payment method", None)
        for method in ["Cash", "Bank transfer", "UPI", "Cheque", "Card", "Other"]:
            self.method.addItem(method, method)
        self.reference = QLineEdit(); self.reference.setPlaceholderText("Optional transaction reference")
        self.note = QLineEdit()
        form.addRow("Amount received", self.amount); form.addRow("Receipt date", self.receipt_date)
        form.addRow("Method", self.method); form.addRow("Reference", self.reference); form.addRow("Note", self.note)
        root.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._validate_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _validate_accept(self):
        if self.method.currentData() is None:
            QMessageBox.warning(self, "Payment method required", "Select the method used for this receipt.")
            self.method.setFocus()
            return
        self.accept()

    def values(self):
        return {"amount": self.amount.value(), "receipt_date": self.receipt_date.date().toString("yyyy-MM-dd"),
                "method": self.method.currentData(), "reference_number": self.reference.text(), "note": self.note.text()}



class SalesDetailDialog(QDialog):
    def __init__(self, parent=None, invoice=None):
        super().__init__(parent)
        invoice = invoice or {}

        self.setWindowTitle(
            f"Sales invoice {invoice.get('invoice_number', '')}"
        )
        self.resize(1050, 700)
        self.setMinimumSize(900, 580)

        root = QVBoxLayout(self)

        heading = QLabel(
            f"{invoice.get('invoice_number', '')}  ·  "
            f"{invoice.get('customer', '')}"
        )
        heading.setStyleSheet(
            "font-size: 17pt; font-weight: 700; background: transparent;"
        )
        root.addWidget(heading)

        subtitle = QLabel(
            f"Customer ref: {invoice.get('customer_reference') or '—'}    "
            f"Invoice date: {invoice.get('invoice_date')}    "
            f"Due: {invoice.get('due_date') or '—'}"
        )
        subtitle.setObjectName("Muted")
        root.addWidget(subtitle)

        # Summary cards
        summary = QHBoxLayout()

        cards = [
            ("Grand total", invoice["grand_total"]),
            ("Received", invoice["received_total"]),
            ("Outstanding", invoice["balance"]),
        ]

        for caption, amount in cards:
            card = QFrame()
            card.setObjectName("Metric")

            layout = QVBoxLayout(card)
            layout.setContentsMargins(14, 11, 14, 11)

            value = QLabel(_money(amount))
            value.setObjectName("MetricValue")
            value.setStyleSheet(
                "font-size: 18pt; font-weight: 700; "
                "background: transparent;"
            )

            label = QLabel(caption)
            label.setObjectName("MetricCaption")

            layout.addWidget(value)
            layout.addWidget(label)
            summary.addWidget(card)

        root.addLayout(summary)

        # Invoice breakdown
        breakdown = QFrame()
        breakdown.setObjectName("Panel")
        breakdown_layout = QVBoxLayout(breakdown)

        breakdown_title = QLabel("Invoice breakdown")
        breakdown_title.setStyleSheet(
            "font-weight: 700; background: transparent;"
        )
        breakdown_layout.addWidget(breakdown_title)

        tax_total = (
            Decimal(str(invoice["cgst_total"]))
            + Decimal(str(invoice["sgst_total"]))
            + Decimal(str(invoice["igst_total"]))
        )

        breakdown_line = QLabel(
            f"Subtotal: {_money(invoice['subtotal'])}    "
            f"Discount: {_money(invoice['discount_total'])}    "
            f"Taxable: {_money(invoice['taxable_total'])}"
        )
        breakdown_line.setWordWrap(True)
        breakdown_layout.addWidget(breakdown_line)

        tax_line = QLabel(
            f"CGST: {_money(invoice['cgst_total'])}    "
            f"SGST: {_money(invoice['sgst_total'])}    "
            f"IGST: {_money(invoice['igst_total'])}    "
            f"Total tax: {_money(tax_total)}"
        )
        tax_line.setWordWrap(True)
        tax_line.setObjectName("Muted")
        breakdown_layout.addWidget(tax_line)

        root.addWidget(breakdown)

        # Invoice items
        items_title = QLabel("Invoice items")
        items_title.setStyleSheet("font-weight: 700;")
        root.addWidget(items_title)

        table = QTableWidget(0, 8)
        table.setHorizontalHeaderLabels([
            "Product", "SKU", "Qty", "Unit price",
            "Discount", "GST", "Tax", "Total"
        ])

        header = table.horizontalHeader()
        header.setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )

        item_widths = {
            1: 90,
            2: 65,
            3: 110,
            4: 85,
            5: 70,
            6: 100,
            7: 115,
        }

        for column, width in item_widths.items():
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.Fixed
            )
            table.setColumnWidth(column, width)

        table.setAlternatingRowColors(True)
        table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )

        table.setRowCount(len(invoice.get("items", [])))

        for row, line in enumerate(invoice.get("items", [])):
            tax = (
                Decimal(str(line["cgst_amount"]))
                + Decimal(str(line["sgst_amount"]))
                + Decimal(str(line["igst_amount"]))
            )

            values = [
                line["product"],
                line["sku"],
                _qty(line["quantity"]),
                _money(line["unit_price"]),
                f"{float(line['discount_percent']):g}%",
                f"{float(line['gst_rate']):g}%",
                _money(tax),
                _money(line["line_total"]),
            ]

            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))

                if column in (2, 3, 6, 7):
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight
                        | Qt.AlignmentFlag.AlignVCenter
                    )

                table.setItem(row, column, item)

        table.resizeRowsToContents()
        root.addWidget(table, 1)

        # Receipt history
        receipts_title = QLabel("Receipt history")
        receipts_title.setStyleSheet("font-weight: 700;")
        root.addWidget(receipts_title)

        receipts = QTableWidget(0, 5)
        receipts.setHorizontalHeaderLabels([
            "Date", "Amount", "Method", "Reference", "Note"
        ])

        receipt_header = receipts.horizontalHeader()

        receipt_widths = {
            0: 115,
            1: 115,
            2: 105,
            3: 190,
        }

        for column, width in receipt_widths.items():
            receipt_header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.Fixed
            )
            receipts.setColumnWidth(column, width)

        receipt_header.setSectionResizeMode(
            4, QHeaderView.ResizeMode.Stretch
        )

        receipts.setAlternatingRowColors(True)
        receipts.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )

        receipt_rows = invoice.get("receipts", [])
        receipts.setRowCount(len(receipt_rows))

        for row, receipt in enumerate(receipt_rows):
            values = [
                str(receipt["date"]),
                _money(receipt["amount"]),
                receipt["method"],
                receipt["reference_number"] or "—",
                receipt["note"] or "—",
            ]

            for column, value in enumerate(values):
                receipts.setItem(
                    row, column, QTableWidgetItem(str(value))
                )

        receipts.resizeRowsToContents()
        root.addWidget(receipts)

        close = QPushButton("Close")
        close.setObjectName("Secondary")
        close.clicked.connect(self.accept)

        root.addWidget(
            close, 0, Qt.AlignmentFlag.AlignRight
        )
class SalesPage(QWidget):
    def __init__(self):
        super().__init__()
        root = QVBoxLayout(self); root.setContentsMargins(28, 24, 28, 24); root.setSpacing(13)
        title = QLabel("Sales"); title.setObjectName("PageTitle"); root.addWidget(title)
        subtitle = QLabel("Create customer invoices, reduce stock and track customer receipts.")
        subtitle.setObjectName("Muted"); root.addWidget(subtitle)
        metrics = QHBoxLayout()
        self.count_value = QLabel("0"); self.total_value = QLabel("₹ 0.00"); self.due_value = QLabel("₹ 0.00")
        for caption, value in [("Sales invoices", self.count_value), ("Sales value", self.total_value), ("Outstanding receivables", self.due_value)]:
            card = QFrame(); card.setObjectName("Metric"); box = QVBoxLayout(card); box.setContentsMargins(16, 11, 16, 11)
            value.setObjectName("MetricValue"); label = QLabel(caption); label.setObjectName("MetricCaption")
            box.addWidget(value); box.addWidget(label); metrics.addWidget(card)
        root.addLayout(metrics)
        toolbar = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Search invoice number, customer or reference…")
        self.search.textChanged.connect(self.refresh); toolbar.addWidget(self.search, 1)
        for caption, callback, style in [
            ("New invoice", self.new_invoice, "Primary"),
            ("View details", self.view_details, "Secondary"),
            ("Record receipt", self.record_receipt, "Secondary"),
            ("Cancel invoice", self.cancel_invoice, "Secondary"),
            ("Print invoice", self.print_invoice, "Secondary"),
            ("Export invoice PDF", self.export_invoice_pdf, "Secondary"),
        ]:
            button = QPushButton(caption); button.setObjectName(style); button.clicked.connect(callback); toolbar.addWidget(button)
        root.addLayout(toolbar)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["Invoice no.", "Date", "Customer", "Customer ref.", "Total", "Received", "Balance", "Status"])
        header = self.table.horizontalHeader(); header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for col in (0, 1, 3, 4, 5, 6, 7): header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.doubleClicked.connect(lambda *_: self.view_details())
        root.addWidget(self.table, 1)
        self.refresh()

    def _get_selected_invoice_id(self):
        selection = self.table.selectionModel()
        rows = selection.selectedRows() if selection else []
        row = rows[0].row() if rows else None
        if row is None:
            selected = self.table.selectedItems()
            row = selected[0].row() if selected else None
        if row is None:
            current = self.table.currentItem()
            row = current.row() if current is not None and current.isSelected() else None
        if row is None:
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _require_invoice(self):
        invoice_id = self._get_selected_invoice_id()
        if invoice_id is None:
            QMessageBox.information(self, "Select an invoice", "Select a sales invoice row first.")
        return invoice_id

    def refresh(self, *_):
        rows = list_sales_invoices(self.search.text())
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        for row, invoice in enumerate(rows):
            vals = [invoice["invoice_number"], str(invoice["invoice_date"]), invoice["customer"],
                    invoice["customer_reference"] or "—", _money(invoice["grand_total"]),
                    _money(invoice["received_total"]), _money(invoice["balance"]), invoice["status"]]
            for col, value in enumerate(vals):
                item = QTableWidgetItem(str(value))
                if col == 0: item.setData(Qt.ItemDataRole.UserRole, invoice["id"])
                if col in (4, 5, 6): item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, col, item)
        self.table.resizeRowsToContents(); self.table.clearSelection(); self.table.setCurrentCell(-1, -1)
        self.table.blockSignals(False)
        count, total, due = sales_summary()
        self.count_value.setText(str(count)); self.total_value.setText(_money(total)); self.due_value.setText(_money(due))

    def new_invoice(self):
        dialog = SalesInvoiceDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            invoice_id, number = create_sales_invoice(dialog.values())
            self.refresh()
            QMessageBox.information(self, "Sales invoice saved", f"Invoice {number} was saved. Inventory and customer ledger have been updated.")
        except SalesError as error:
            QMessageBox.warning(self, "Could not save sales invoice", str(error))

    def view_details(self):
        invoice_id = self._require_invoice()
        if invoice_id is None:
            return
        invoice = get_sales_invoice(invoice_id)
        if invoice is None:
            QMessageBox.warning(self, "Invoice unavailable", "The selected sales invoice could not be found.")
            self.refresh(); return
        SalesDetailDialog(self, invoice).exec()

    def record_receipt(self):
        invoice_id = self._require_invoice()
        if invoice_id is None:
            return
        invoice = get_sales_invoice(invoice_id)
        if invoice is None:
            return
        if invoice.get("is_cancelled"):
            QMessageBox.warning(self, "Cancelled invoice", "Cannot record a receipt for a cancelled invoice.")
            return
        if Decimal(str(invoice["balance"])) <= 0:
            QMessageBox.information(self, "Already paid", "This sales invoice has no outstanding balance.")
            return
        dialog = SalesReceiptDialog(self, invoice)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            remaining = record_sales_receipt(invoice_id, dialog.values())
            self.refresh()
            QMessageBox.information(self, "Receipt recorded", f"Customer receipt saved. Remaining balance: {_money(remaining)}")
        except SalesError as error:
            QMessageBox.warning(self, "Could not record receipt", str(error))


    def _selected_invoice_document(self):
        invoice_id = self._require_invoice()
        if invoice_id is None:
            return None
        invoice = get_sales_invoice(invoice_id)
        if invoice is None:
            QMessageBox.warning(self, "Invoice unavailable", "The selected sales invoice could not be found.")
            self.refresh()
            return None
        business = get_business()
        if business is None:
            QMessageBox.warning(self, "Business profile missing", "Configure the business profile before printing an invoice.")
            return None
        document = QTextDocument(self)
        document.setHtml(build_invoice_html(invoice, business))
        document.setDocumentMargin(0)
        return invoice, document

    @staticmethod
    def _configure_invoice_printer(printer):
        from PySide6.QtCore import QSizeF
        from ..services.preferences_service import get_preferences
        prefs = get_preferences()
        page = str(prefs.get("print_page_size", "A4"))
        if page == "A5":
            printer.setPageSize(QPageSize(QPageSize.PageSizeId.A5))
            margins = 8
        elif page in ("72mm", "58mm"):
            width = 72 if page == "72mm" else 58
            custom = QPageSize(QSizeF(width, 250), QPageSize.Unit.Millimeter, f"BizNest {page} receipt")
            printer.setPageSize(custom)
            margins = 3
        else:
            printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
            margins = 12
        printer.setPageOrientation(QPageLayout.Orientation.Portrait)
        printer.setPageMargins(QMarginsF(margins, margins, margins, margins), QPageLayout.Unit.Millimeter)
        printer.setResolution(300)
        printer.setCopyCount(int(prefs.get("print_invoice_copies", 1)))

    def print_invoice(self):
        result = self._selected_invoice_document()
        if result is None:
            return
        invoice, document = result
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        self._configure_invoice_printer(printer)
        dialog = QPrintDialog(printer, self)
        dialog.setWindowTitle(f"Print invoice {invoice['invoice_number']}")
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                document.print_(printer)
            except Exception as error:
                QMessageBox.critical(self, "Print failed", str(error))

    def export_invoice_pdf(self):
        result = self._selected_invoice_document()
        if result is None:
            return
        invoice, document = result
        default_name = f"{invoice['invoice_number']}.pdf"
        path, _ = QFileDialog.getSaveFileName(self, "Export invoice PDF", default_name, "PDF files (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        self._configure_invoice_printer(printer)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(path)
        try:
            document.print_(printer)
            QMessageBox.information(self, "Invoice exported", f"Invoice PDF saved successfully:\n{path}")
        except Exception as error:
            QMessageBox.critical(self, "PDF export failed", str(error))

    def cancel_invoice(self):
        invoice_id = self._require_invoice()
        if invoice_id is None:
            return

        invoice = get_sales_invoice(invoice_id)
        if invoice is None:
            QMessageBox.warning(
                self,
                "Invoice unavailable",
                "The selected sales invoice could not be found."
            )
            self.refresh()
            return


        if invoice.get("is_cancelled"):
            QMessageBox.warning(
            self,
            "Already cancelled",
            "This sales invoice has already been cancelled."
        )
            return


        reason, accepted = QInputDialog.getText(
            self,
            "Cancel sales invoice",
            f"Enter cancellation reason for {invoice['invoice_number']}:"
        )

        if not accepted:
            return

        reason = reason.strip()
        if not reason:
            QMessageBox.warning(
                self,
                "Reason required",
                "Enter a reason for cancelling this invoice."
            )
            return

        confirmation = QMessageBox.question(
            self,
            "Confirm invoice cancellation",
            f"Are you sure you want to cancel "
            f"{invoice['invoice_number']}?\n\n"
            f"Reason: {reason}\n\n"
            "This will restore inventory and reverse "
            "the accounting entries.",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if confirmation != QMessageBox.StandardButton.Yes:
            return

        try:
            number = cancel_sales_invoice(invoice_id, reason)
            self.refresh()
            QMessageBox.information(
                self,
                "Invoice cancelled",
                f"Sales invoice {number} was cancelled successfully."
            )
        except SalesError as error:
            QMessageBox.warning(
                self,
                "Could not cancel invoice",
                str(error)
            )

