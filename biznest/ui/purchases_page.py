from decimal import Decimal

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout, QHeaderView,
    QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget,
)

from .date_picker import BizNestDateEdit

from ..services.purchase_service import (
    PurchaseError, calculate_line, create_purchase_bill, get_purchase_bill,
    list_active_suppliers, list_purchase_bills,
    list_purchase_products, purchase_summary, record_purchase_payment,
)


def _money(value):
    return f"₹ {float(value or 0):,.2f}"


def _qty(value):
    return f"{float(value or 0):,.3f}".rstrip("0").rstrip(".")


class PurchaseLineDialog(QDialog):
    def __init__(self, parent=None, line=None):
        super().__init__(parent)
        self.setWindowTitle("Edit purchase item" if line else "Add purchase item")
        self.setMinimumWidth(450)
        line = line or {}
        root = QVBoxLayout(self)
        form = QFormLayout()
        self.product = QComboBox()
        self.product.setMinimumWidth(260)
        for product in list_purchase_products():
            label = f"{product['sku']} — {product['name']} ({product['unit']})"
            self.product.addItem(label, product["id"])
        if line:
            index = self.product.findData(line.get("product_id"))
            if index >= 0:
                self.product.setCurrentIndex(index)
        self.quantity = self._spin(line.get("quantity", 1), 3, 0.001, 999999999)
        product_id = self.product.currentData()
        selected = next((p for p in list_purchase_products() if p["id"] == product_id), None)
        default_cost = line.get("unit_cost", selected["purchase_price"] if selected else 0)
        self.unit_cost = self._spin(default_cost, 2, 0, 999999999, "₹ ")
        self.discount = self._spin(line.get("discount_percent", 0), 2, 0, 100, "%")
        self.gst = self._spin(line.get("gst_rate", 0), 2, 0, 100, "%")
        for caption, widget in [("Product", self.product), ("Quantity", self.quantity),
                                ("Unit cost (before GST)", self.unit_cost),
                                ("Discount", self.discount), ("GST rate", self.gst)]:
            form.addRow(caption, widget)
        root.addLayout(form)
        note = QLabel("GST is calculated on the line value after discount. Stock cost uses the discounted pre-GST rate.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        root.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    @staticmethod
    def _spin(value, decimals, minimum, maximum, suffix=""):
        widget = QDoubleSpinBox()
        widget.setRange(minimum, maximum)
        widget.setDecimals(decimals)
        widget.setValue(float(value or 0))
        widget.setGroupSeparatorShown(True)
        if suffix:
            widget.setSuffix(f" {suffix}")
        return widget

    def values(self):
        return {
            "product_id": self.product.currentData(),
            "quantity": self.quantity.value(),
            "unit_cost": self.unit_cost.value(),
            "discount_percent": self.discount.value(),
            "gst_rate": self.gst.value(),
        }


class PurchaseBillDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New purchase bill")
        self.resize(1000, 760)
        self.lines = []
        root = QVBoxLayout(self)

        header = QFormLayout()
        self.supplier = QComboBox()
        self.supplier.setMinimumWidth(300)
        suppliers = list_active_suppliers()
        for supplier in suppliers:
            self.supplier.addItem(f"{supplier['code']} — {supplier['name']}", supplier["id"])
        self.supplier_invoice = QLineEdit()
        self.supplier_invoice.setPlaceholderText("Supplier's invoice / reference number")
        self.bill_date = BizNestDateEdit(QDate.currentDate())
        self.bill_date.setCalendarPopup(True)
        self.due_date = BizNestDateEdit(QDate.currentDate().addDays(30))
        self.due_date.setCalendarPopup(True)
        self.supply_type = QComboBox()
        self.supply_type.addItem("Intra-state · CGST + SGST", "INTRA")
        self.supply_type.addItem("Inter-state · IGST", "INTER")
        header.addRow("Supplier *", self.supplier)
        header.addRow("Supplier invoice number", self.supplier_invoice)
        header.addRow("Bill date", self.bill_date)
        header.addRow("Due date", self.due_date)
        header.addRow("GST supply type", self.supply_type)
        root.addLayout(header)

        line_toolbar = QHBoxLayout()
        add = QPushButton("Add product"); add.setObjectName("Primary"); add.clicked.connect(self.add_line)
        edit = QPushButton("Edit item"); edit.setObjectName("Secondary"); edit.clicked.connect(self.edit_line)
        remove = QPushButton("Remove item"); remove.setObjectName("Secondary"); remove.clicked.connect(self.remove_line)
        line_toolbar.addWidget(add); line_toolbar.addWidget(edit); line_toolbar.addWidget(remove); line_toolbar.addStretch(1)
        root.addLayout(line_toolbar)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["Product", "SKU", "Qty", "Unit cost", "Discount", "GST", "Tax", "Line total"])
        header_view = self.table.horizontalHeader()
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, 8):
            header_view.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.doubleClicked.connect(lambda *_: self.edit_line())
        root.addWidget(self.table, 1)

        self.totals_label = QLabel("Subtotal: ₹ 0.00   Discount: ₹ 0.00   Tax: ₹ 0.00   Grand total: ₹ 0.00")
        self.totals_label.setStyleSheet("font-size: 11pt; font-weight: 650; background: transparent;")
        root.addWidget(self.totals_label)

        payment_form = QFormLayout()
        self.initial_payment = QDoubleSpinBox()
        self.initial_payment.setRange(0, 999999999)
        self.initial_payment.setDecimals(2)
        self.initial_payment.setPrefix("₹ ")
        self.initial_payment.setGroupSeparatorShown(True)
        self.payment_method = QComboBox()
        self.payment_method.addItem("Select payment method", None)
        for method in ["Cash", "Bank transfer", "UPI", "Cheque", "Card", "Other"]:
            self.payment_method.addItem(method, method)
        self.payment_reference = QLineEdit(); self.payment_reference.setPlaceholderText("Optional transaction reference")
        self.notes = QTextEdit(); self.notes.setFixedHeight(55)
        payment_form.addRow("Payment made now", self.initial_payment)
        payment_form.addRow("Payment method", self.payment_method)
        payment_form.addRow("Payment reference", self.payment_reference)
        payment_form.addRow("Notes", self.notes)
        root.addLayout(payment_form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Save purchase bill")
        buttons.accepted.connect(self._validate_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        if not suppliers:
            self.save_button.setEnabled(False)
            root.insertWidget(0, QLabel("No active suppliers found. Add or reactivate a supplier before recording a purchase."))
        self.refresh_lines()

    def add_line(self):
        dialog = PurchaseLineDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.lines.append(dialog.values())
            self.refresh_lines()

    def edit_line(self):
        row = self.table.currentRow()
        if row < 0 or row >= len(self.lines):
            QMessageBox.information(self, "Select an item", "Select a purchase item first.")
            return
        dialog = PurchaseLineDialog(self, self.lines[row])
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.lines[row] = dialog.values()
            self.refresh_lines()

    def remove_line(self):
        row = self.table.currentRow()
        if row < 0 or row >= len(self.lines):
            QMessageBox.information(self, "Select an item", "Select a purchase item first.")
            return
        del self.lines[row]
        self.refresh_lines()

    def refresh_lines(self):
        self.table.setRowCount(len(self.lines))
        supply_type = self.supply_type.currentData() if hasattr(self, "supply_type") else "INTRA"
        totals = {key: Decimal("0.00") for key in ["subtotal", "discount_total", "taxable_total", "cgst_total", "sgst_total", "igst_total", "grand_total"]}
        for row, line in enumerate(self.lines):
            try:
                product = next((p for p in list_purchase_products() if p["id"] == line["product_id"]), None)
                calc = calculate_line(line, supply_type)
                tax = calc["cgst_amount"] + calc["sgst_amount"] + calc["igst_amount"]
                base = calc["base_amount"]
                totals["subtotal"] += base
                totals["discount_total"] += calc["discount_amount"]
                totals["taxable_total"] += calc["taxable_amount"]
                totals["cgst_total"] += calc["cgst_amount"]
                totals["sgst_total"] += calc["sgst_amount"]
                totals["igst_total"] += calc["igst_amount"]
                totals["grand_total"] += calc["line_total"]
                values = [product["name"] if product else "Missing product", product["sku"] if product else "",
                          _qty(calc["quantity"]), _money(calc["unit_cost"]), f"{float(calc['discount_percent']):g}%",
                          f"{float(calc['gst_rate']):g}%", _money(tax), _money(calc["line_total"])]
                for col, value in enumerate(values):
                    item = QTableWidgetItem(str(value))
                    if col == 0:
                        item.setData(Qt.ItemDataRole.UserRole, line["product_id"])
                    if col >= 2:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    self.table.setItem(row, col, item)
            except PurchaseError as error:
                self.table.setItem(row, 0, QTableWidgetItem(str(error)))
        grand = totals["grand_total"]
        tax_total = totals["cgst_total"] + totals["sgst_total"] + totals["igst_total"]
        self.totals_label.setText(
            f"Subtotal: {_money(totals['subtotal'])}    Discount: {_money(totals['discount_total'])}    "
            f"GST: {_money(tax_total)}    Grand total: {_money(grand)}"
        )
        self.initial_payment.setMaximum(float(grand) if grand > 0 else 999999999)

    def _validate_accept(self):
        if self.supplier.currentData() is None:
            QMessageBox.warning(self, "Supplier required", "Select an active supplier.")
            return
        if not self.lines:
            QMessageBox.warning(self, "Products required", "Add at least one product to the bill.")
            return
        try:
            _, totals = __import__("biznest.services.purchase_service", fromlist=["calculate_purchase_totals"]).calculate_purchase_totals(self.lines, self.supply_type.currentData())
        except PurchaseError as error:
            QMessageBox.warning(self, "Invalid purchase", str(error))
            return
        if self.initial_payment.value() > float(totals["grand_total"]):
            QMessageBox.warning(self, "Payment too high", "Initial payment cannot exceed the purchase bill total.")
            return
        if self.initial_payment.value() > 0 and self.payment_method.currentData() is None:
            QMessageBox.warning(self, "Payment method required", "Select the method used for the initial payment.")
            self.payment_method.setFocus()
            return
        self.accept()

    def values(self):
        return {
            "supplier_id": self.supplier.currentData(),
            "supplier_invoice_number": self.supplier_invoice.text(),
            "bill_date": self.bill_date.date().toString("yyyy-MM-dd"),
            "due_date": self.due_date.date().toString("yyyy-MM-dd"),
            "supply_type": self.supply_type.currentData(),
            "items": list(self.lines),
            "initial_payment": self.initial_payment.value(),
            "initial_payment_method": self.payment_method.currentData(),
            "initial_payment_reference": self.payment_reference.text(),
            "notes": self.notes.toPlainText(),
        }


class PurchasePaymentDialog(QDialog):
    def __init__(self, parent=None, bill=None):
        super().__init__(parent)
        self.bill = bill or {}
        self.setWindowTitle("Record supplier payment")
        self.setMinimumWidth(430)
        root = QVBoxLayout(self)
        title = QLabel(f"{self.bill.get('bill_number', '')} · {self.bill.get('supplier', '')}")
        title.setStyleSheet("font-size: 14pt; font-weight: 700; background: transparent;")
        root.addWidget(title)
        form = QFormLayout()
        self.outstanding = QLabel(_money(self.bill.get("balance", 0)))
        self.amount = QDoubleSpinBox(); self.amount.setRange(0.01, max(float(self.bill.get("balance", 0)), 0.01))
        self.amount.setDecimals(2); self.amount.setPrefix("₹ "); self.amount.setValue(float(self.bill.get("balance", 0)))
        self.payment_date = BizNestDateEdit(QDate.currentDate()); self.payment_date.setCalendarPopup(True)
        self.method = QComboBox()
        self.method.addItem("Select payment method", None)
        for method in ["Cash", "Bank transfer", "UPI", "Cheque", "Card", "Other"]:
            self.method.addItem(method, method)
        self.reference = QLineEdit(); self.note = QLineEdit()
        form.addRow("Outstanding balance", self.outstanding)
        form.addRow("Payment amount", self.amount)
        form.addRow("Payment date", self.payment_date)
        form.addRow("Payment method", self.method)
        form.addRow("Reference", self.reference)
        form.addRow("Note", self.note)
        root.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._validate_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _validate_accept(self):
        if self.method.currentData() is None:
            QMessageBox.warning(self, "Payment method required", "Select the method used for this supplier payment.")
            self.method.setFocus()
            return
        self.accept()

    def values(self):
        return {"amount": self.amount.value(), "payment_date": self.payment_date.date().toString("yyyy-MM-dd"),
                "method": self.method.currentData(), "reference_number": self.reference.text(), "note": self.note.text()}



class PurchaseDetailDialog(QDialog):
    def __init__(self, parent=None, bill=None):
        super().__init__(parent)
        bill = bill or {}

        self.setWindowTitle(
            f"Purchase {bill.get('bill_number', '')}"
        )
        self.resize(1050, 700)
        self.setMinimumSize(900, 580)

        root = QVBoxLayout(self)

        # Heading
        heading = QLabel(
            f"{bill.get('bill_number', '')}  ·  "
            f"{bill.get('supplier', '')}"
        )
        heading.setStyleSheet(
            "font-size: 17pt; font-weight: 700; "
            "background: transparent;"
        )
        root.addWidget(heading)

        subtitle = QLabel(
            f"Supplier ref: "
            f"{bill.get('supplier_invoice_number') or '—'}    "
            f"Bill date: {bill.get('bill_date')}    "
            f"Due: {bill.get('due_date') or '—'}"
        )
        subtitle.setObjectName("Muted")
        root.addWidget(subtitle)

        # Summary cards
        summary = QHBoxLayout()

        cards = [
            ("Grand total", bill["grand_total"]),
            ("Paid", bill["paid_total"]),
            ("Outstanding", bill["balance"]),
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

        # Purchase and GST breakdown
        breakdown = QFrame()
        breakdown.setObjectName("Panel")
        breakdown_layout = QVBoxLayout(breakdown)

        breakdown_title = QLabel("Purchase breakdown")
        breakdown_title.setStyleSheet(
            "font-weight: 700; background: transparent;"
        )
        breakdown_layout.addWidget(breakdown_title)

        tax_total = (
            Decimal(str(bill["cgst_total"]))
            + Decimal(str(bill["sgst_total"]))
            + Decimal(str(bill["igst_total"]))
        )

        breakdown_line = QLabel(
            f"Subtotal: {_money(bill['subtotal'])}    "
            f"Discount: {_money(bill['discount_total'])}    "
            f"Taxable: {_money(bill['taxable_total'])}"
        )
        breakdown_line.setWordWrap(True)
        breakdown_layout.addWidget(breakdown_line)

        tax_line = QLabel(
            f"CGST: {_money(bill['cgst_total'])}    "
            f"SGST: {_money(bill['sgst_total'])}    "
            f"IGST: {_money(bill['igst_total'])}    "
            f"Total GST: {_money(tax_total)}"
        )
        tax_line.setWordWrap(True)
        tax_line.setObjectName("Muted")
        breakdown_layout.addWidget(tax_line)

        root.addWidget(breakdown)

        # Purchase items
        items_title = QLabel("Purchase items")
        items_title.setStyleSheet("font-weight: 700;")
        root.addWidget(items_title)

        table = QTableWidget(0, 8)
        table.setHorizontalHeaderLabels([
            "Product", "SKU", "Qty", "Unit cost",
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

        items = bill.get("items", [])
        table.setRowCount(len(items))

        for row, line in enumerate(items):
            tax = (
                Decimal(str(line["cgst_amount"]))
                + Decimal(str(line["sgst_amount"]))
                + Decimal(str(line["igst_amount"]))
            )

            values = [
                line["product"],
                line["sku"],
                _qty(line["quantity"]),
                _money(line["unit_cost"]),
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

        # Payment history
        payments_title = QLabel("Supplier payment history")
        payments_title.setStyleSheet("font-weight: 700;")
        root.addWidget(payments_title)

        payments = QTableWidget(0, 5)
        payments.setHorizontalHeaderLabels([
            "Date", "Amount", "Method", "Reference", "Note"
        ])

        payment_header = payments.horizontalHeader()

        payment_widths = {
            0: 115,
            1: 115,
            2: 105,
            3: 190,
        }

        for column, width in payment_widths.items():
            payment_header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.Fixed
            )
            payments.setColumnWidth(column, width)

        payment_header.setSectionResizeMode(
            4, QHeaderView.ResizeMode.Stretch
        )

        payments.setAlternatingRowColors(True)
        payments.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )

        payment_rows = bill.get("payments", [])
        payments.setRowCount(len(payment_rows))

        for row, payment in enumerate(payment_rows):
            values = [
                str(payment["date"]),
                _money(payment["amount"]),
                payment["method"],
                payment["reference_number"] or "—",
                payment["note"] or "—",
            ]

            for column, value in enumerate(values):
                payments.setItem(
                    row, column, QTableWidgetItem(str(value))
                )

        payments.resizeRowsToContents()
        root.addWidget(payments)

        # Close button
        close = QPushButton("Close")
        close.setObjectName("Secondary")
        close.clicked.connect(self.accept)

        root.addWidget(
            close, 0, Qt.AlignmentFlag.AlignRight
        )
class PurchasesPage(QWidget):
    def __init__(self):
        super().__init__()
        self.selected_bill_id = None
        root = QVBoxLayout(self); root.setContentsMargins(28, 24, 28, 24); root.setSpacing(13)
        title = QLabel("Purchases"); title.setObjectName("PageTitle"); root.addWidget(title)
        subtitle = QLabel("Record supplier bills, receive products into stock and track supplier payments.")
        subtitle.setObjectName("Muted"); root.addWidget(subtitle)
        metrics = QHBoxLayout()
        self.count_value = QLabel("0"); self.total_value = QLabel("₹ 0.00"); self.due_value = QLabel("₹ 0.00")
        for caption, value in [("Purchase bills", self.count_value), ("Purchase value", self.total_value), ("Outstanding payables", self.due_value)]:
            card = QFrame(); card.setObjectName("Metric"); box = QVBoxLayout(card); box.setContentsMargins(16, 11, 16, 11)
            value.setObjectName("MetricValue"); label = QLabel(caption); label.setObjectName("MetricCaption")
            box.addWidget(value); box.addWidget(label); metrics.addWidget(card)
        root.addLayout(metrics)
        toolbar = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Search bill number, supplier or supplier invoice…")
        self.search.textChanged.connect(self.refresh); toolbar.addWidget(self.search, 1)
        for caption, callback, style in [
            ("New purchase", self.new_purchase, "Primary"),
            ("View details", self.view_details, "Secondary"),
            ("Record payment", self.record_payment, "Secondary"),
        ]:
            button = QPushButton(caption); button.setObjectName(style); button.clicked.connect(callback); toolbar.addWidget(button)
        root.addLayout(toolbar)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["Bill no.", "Date", "Supplier", "Supplier ref.", "Total", "Paid", "Balance", "Status"])
        header = self.table.horizontalHeader(); header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for col in (0, 1, 3, 4, 5, 6, 7): header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.doubleClicked.connect(lambda *_: self.view_details())
        root.addWidget(self.table, 1)
        self.refresh()

    def _get_selected_bill_id(self):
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

    def _selection_changed(self):
        self.selected_bill_id = self._get_selected_bill_id()

    def refresh(self, *_):
        rows = list_purchase_bills(self.search.text())
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        for row, bill in enumerate(rows):
            values = [bill["bill_number"], str(bill["bill_date"]), bill["supplier"],
                      bill["supplier_invoice_number"] or "—", _money(bill["grand_total"]),
                      _money(bill["paid_total"]), _money(bill["balance"]), bill["status"]]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if col == 0: item.setData(Qt.ItemDataRole.UserRole, bill["id"])
                if col in (4, 5, 6): item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, col, item)
        self.table.resizeRowsToContents(); self.table.clearSelection(); self.table.setCurrentCell(-1, -1)
        self.table.blockSignals(False); self.selected_bill_id = None
        count, total, due = purchase_summary()
        self.count_value.setText(str(count)); self.total_value.setText(_money(total)); self.due_value.setText(_money(due))

    def _require_bill(self):
        bill_id = self._get_selected_bill_id()
        self.selected_bill_id = bill_id
        if bill_id is None:
            QMessageBox.information(self, "Select a purchase", "Select a purchase bill row first.")
        return bill_id

    def new_purchase(self):
        dialog = PurchaseBillDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted: return
        try:
            bill_id, bill_number = create_purchase_bill(dialog.values())
            self.refresh()
            QMessageBox.information(self, "Purchase saved", f"Purchase {bill_number} was saved. Inventory and supplier ledger have been updated.")
        except PurchaseError as error:
            QMessageBox.warning(self, "Could not save purchase", str(error))

    def view_details(self):
        bill_id = self._require_bill()
        if bill_id is None: return
        bill = get_purchase_bill(bill_id)
        if bill is None:
            QMessageBox.warning(self, "Purchase unavailable", "The selected purchase could not be found.")
            self.refresh(); return
        PurchaseDetailDialog(self, bill).exec()

    def record_payment(self):
        bill_id = self._require_bill()
        if bill_id is None: return
        bill = get_purchase_bill(bill_id)
        if bill is None: return
        if Decimal(str(bill["balance"])) <= 0:
            QMessageBox.information(self, "Already paid", "This purchase bill has no outstanding balance.")
            return
        dialog = PurchasePaymentDialog(self, bill)
        if dialog.exec() != QDialog.DialogCode.Accepted: return
        try:
            remaining = record_purchase_payment(bill_id, dialog.values())
            self.refresh()
            QMessageBox.information(self, "Payment recorded", f"Supplier payment saved. Remaining balance: {_money(remaining)}")
        except PurchaseError as error:
            QMessageBox.warning(self, "Could not record payment", str(error))
