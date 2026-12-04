from datetime import date
from decimal import Decimal
import csv

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QTextEdit, QFileDialog,
)

from .date_picker import BizNestDateEdit
from ..services.expense_service import (
    ExpenseError, create_expense, expense_summary, get_expense_details, list_expense_categories, list_expenses, settle_expense, expense_category_summary,
)


def _money(value):
    return f"₹ {float(value or 0):,.2f}"


class ExpenseDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Record business expense")
        self.resize(560, 620)
        root = QVBoxLayout(self)
        form = QFormLayout()
        self.expense_date = BizNestDateEdit(QDate.currentDate())
        self.category = QComboBox()
        self.categories = list_expense_categories()
        for item in self.categories:
            self.category.addItem(f"{item['code']} — {item['name']}", item["id"])
        self.payee = QLineEdit(); self.payee.setPlaceholderText("Vendor, employee or service provider")
        self.description = QLineEdit(); self.description.setPlaceholderText("e.g. Office rent, electricity bill")
        self.reference = QLineEdit(); self.reference.setPlaceholderText("Bill / receipt number (optional)")
        self.amount = QDoubleSpinBox(); self.amount.setRange(0.01, 999999999); self.amount.setDecimals(2); self.amount.setPrefix("₹ "); self.amount.setGroupSeparatorShown(True)
        self.gst_rate = QComboBox()
        for rate in [0, 5, 12, 18, 28]: self.gst_rate.addItem(f"{rate}%", rate)
        self.gst_type = QComboBox()
        self.gst_type.addItem("No GST", "NONE")
        self.gst_type.addItem("Intra-state · CGST + SGST", "INTRA")
        self.gst_type.addItem("Inter-state · IGST", "INTER")
        self.status = QComboBox(); self.status.addItem("Paid immediately", "PAID"); self.status.addItem("Unpaid · Credit expense", "UNPAID")
        self.method = QComboBox()
        for method in ["Cash", "Bank transfer", "UPI", "Cheque", "Card", "Other"]: self.method.addItem(method, method)
        self.notes = QTextEdit(); self.notes.setFixedHeight(65)
        for label, widget in [
            ("Expense date *", self.expense_date), ("Expense category *", self.category),
            ("Payee", self.payee), ("Description *", self.description),
            ("Bill / reference", self.reference), ("Amount before GST *", self.amount),
            ("GST rate", self.gst_rate), ("GST type", self.gst_type),
            ("Payment status *", self.status), ("Payment method", self.method),
            ("Notes", self.notes),
        ]: form.addRow(label, widget)
        root.addLayout(form)
        info = QLabel("Paid expenses credit Cash / Bank. Unpaid expenses credit Accrued Expense Payables. Both create a balanced journal voucher.")
        info.setWordWrap(True); info.setObjectName("Muted")
        root.addWidget(info)
        self.status.currentIndexChanged.connect(self._payment_changed)
        self._payment_changed()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Save expense")
        buttons.accepted.connect(self._save); buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _payment_changed(self):
        unpaid = self.status.currentData() == "UNPAID"
        self.method.setEnabled(not unpaid)
        if unpaid:
            self.method.setToolTip("Unpaid expenses are posted to Accrued Expense Payables.")
        else:
            self.method.setToolTip("")

    def _save(self):
        if not self.category.currentData():
            QMessageBox.warning(self, "Expense category required", "No expense category is available in the Chart of Accounts.")
            return
        if not self.description.text().strip():
            QMessageBox.warning(self, "Description required", "Enter a short description for this expense.")
            return
        rate = int(self.gst_rate.currentData())
        gst_type = self.gst_type.currentData()
        if rate and gst_type == "NONE":
            QMessageBox.warning(self, "GST type required", "Choose Intra-state or Inter-state GST for a non-zero GST rate.")
            return
        try:
            create_expense(
                expense_date=date(self.expense_date.date().year(), self.expense_date.date().month(), self.expense_date.date().day()),
                category_account_id=self.category.currentData(), payee=self.payee.text(),
                description=self.description.text(), reference_number=self.reference.text(),
                taxable_amount=self.amount.value(), gst_rate=rate, gst_type=gst_type,
                payment_status=self.status.currentData(), payment_method=self.method.currentData(),
                notes=self.notes.toPlainText(),
            )
        except (ExpenseError, ValueError) as error:
            QMessageBox.warning(self, "Could not save expense", str(error))
            return
        except Exception as error:
            QMessageBox.critical(self, "Expense save failed", f"The expense could not be saved.\n\n{error}")
            return
        self.accept()


class ExpensePaymentDialog(QDialog):
    def __init__(self, outstanding, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settle unpaid expense")
        self.resize(420, 190)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.payment_date = BizNestDateEdit(QDate.currentDate())
        self.amount = QDoubleSpinBox()
        self.amount.setRange(0.01, float(outstanding))
        self.amount.setDecimals(2)
        self.amount.setValue(float(outstanding))
        self.amount.setPrefix("₹ ")
        self.amount.setGroupSeparatorShown(True)
        self.method = QComboBox()
        for method in ["Cash", "Bank transfer", "UPI", "Cheque", "Card", "Other"]:
            self.method.addItem(method, method)
        form.addRow("Outstanding *", QLabel(_money(outstanding)))
        form.addRow("Payment amount *", self.amount)
        form.addRow("Payment date *", self.payment_date)
        form.addRow("Payment method *", self.method)
        layout.addLayout(form)
        note = QLabel("This records a separate payment voucher and clears the accrued expense payable. The original expense voucher remains unchanged.")
        note.setWordWrap(True); note.setObjectName("Muted")
        layout.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Record payment")
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class ExpenseDetailsDialog(QDialog):
    def __init__(self, expense_id, parent=None):
        super().__init__(parent)
        self.expense_id = expense_id
        self.setWindowTitle("Expense details")
        self.resize(560, 430)
        self.root = QVBoxLayout(self)
        self.refresh_details()

    def refresh_details(self):
        while self.root.count():
            item = self.root.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        try:
            data = get_expense_details(self.expense_id)
        except ExpenseError as error:
            QMessageBox.warning(self, "Expense unavailable", str(error))
            self.reject()
            return
        heading = QLabel(f"{data['number']}  ·  {data['status']}")
        heading.setStyleSheet("font-size: 14pt; font-weight: 700; background: transparent;")
        self.root.addWidget(heading)
        form = QFormLayout()
        fields = [
            ("Date", data["date"].strftime("%d %b %Y")),
            ("Category", f"{data['category_code']} — {data['category']}"),
            ("Payee", data["payee"] or "—"),
            ("Description", data["description"]),
            ("Bill / reference", data["reference"] or "—"),
            ("Taxable amount", _money(data["taxable"])),
            ("GST", _money(data["gst"])),
            ("Total", _money(data["total"])),
            ("Paid", _money(data.get("paid", 0))),
            ("Outstanding", _money(data.get("outstanding", data["total"]))),
            ("Payment method", data["method"] or "Credit / unpaid"),
            ("Expense voucher", data["voucher"]),
            ("Settlement voucher", data["settlement_voucher"] or "Not settled"),
        ]
        for label, value in fields:
            form.addRow(f"{label}:", QLabel(str(value)))
        self.root.addLayout(form)
        if data["notes"]:
            notes = QLabel(f"Notes: {data['notes']}"); notes.setWordWrap(True)
            self.root.addWidget(notes)
        self.root.addStretch(1)
        actions = QHBoxLayout()
        actions.addStretch(1)
        if data["status"] in {"UNPAID", "PARTIAL"}:
            settle = QPushButton("Record payment"); settle.setObjectName("Primary")
            settle.clicked.connect(self.record_payment)
            actions.addWidget(settle)
        for payment in data.get("payments", []):
            self.root.addWidget(QLabel(
                f"Payment: {payment['date']:%d %b %Y} · {_money(payment['amount'])} · "
                f"{payment['method']} · {payment['voucher']}"
            ))
        close = QPushButton("Close"); close.setObjectName("Secondary")
        close.clicked.connect(self.accept)
        actions.addWidget(close)
        self.root.addLayout(actions)

    def record_payment(self):
        dialog = ExpensePaymentDialog(get_expense_details(self.expense_id)["outstanding"], self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        qdate = dialog.payment_date.date()
        payment_date = date(qdate.year(), qdate.month(), qdate.day())
        try:
            voucher = settle_expense(
                expense_id=self.expense_id,
                payment_date=payment_date,
                payment_method=dialog.method.currentData(),
                amount=dialog.amount.value(),
            )
        except (ExpenseError, ValueError) as error:
            QMessageBox.warning(self, "Payment not recorded", str(error))
            return
        except Exception as error:
            QMessageBox.critical(self, "Settlement failed", f"The payment could not be recorded.\n\n{error}")
            return
        QMessageBox.information(self, "Payment recorded", f"Expense payment posted successfully.\n\nVoucher: {voucher}")
        self.accept()


class ExpensesPage(QWidget):
    def __init__(self):
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        title = QLabel("Expenses"); title.setObjectName("PageTitle")
        desc = QLabel("Record operating expenses, track unpaid bills and post transactions to Accounts automatically."); desc.setObjectName("Muted")
        root.addWidget(title); root.addWidget(desc)
        toolbar = QHBoxLayout()
        self.from_date = BizNestDateEdit(QDate.currentDate().addMonths(-1))
        self.to_date = BizNestDateEdit(QDate.currentDate())
        self.status_filter = QComboBox()
        self.status_filter.addItem("All statuses", "ALL")
        self.status_filter.addItem("Paid", "PAID")
        self.status_filter.addItem("Part-paid", "PARTIAL")
        self.status_filter.addItem("Unpaid", "UNPAID")
        self.summary = QLabel("Expenses: ₹ 0.00")
        self.summary.setStyleSheet("font-size: 12pt; font-weight: 650; background: transparent;")
        add = QPushButton("+ Record expense"); add.setObjectName("Primary"); add.clicked.connect(self.add_expense)
        refresh = QPushButton("Refresh"); refresh.setObjectName("Secondary"); refresh.clicked.connect(self.refresh)
        self.export_button = QPushButton("Export CSV"); self.export_button.setObjectName("Secondary")
        self.export_button.clicked.connect(self.export_csv)
        self.category_button = QPushButton("Category summary"); self.category_button.setObjectName("Secondary")
        self.category_button.clicked.connect(self.show_category_summary)
        toolbar.addWidget(self.summary); toolbar.addStretch(1)
        toolbar.addWidget(QLabel("From")); toolbar.addWidget(self.from_date)
        toolbar.addWidget(QLabel("To")); toolbar.addWidget(self.to_date)
        toolbar.addWidget(self.status_filter); toolbar.addWidget(self.category_button)
        toolbar.addWidget(self.export_button); toolbar.addWidget(refresh); toolbar.addWidget(add)
        self.from_date.dateChanged.connect(self.refresh)
        self.to_date.dateChanged.connect(self.refresh)
        self.status_filter.currentIndexChanged.connect(self.refresh)
        root.addLayout(toolbar)
        self.table = QTableWidget(0, 11)
        self.table.setHorizontalHeaderLabels(["Date", "Expense No.", "Category", "Payee", "Description", "Reference", "Total", "Paid", "Outstanding", "Status", "Voucher"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.cellDoubleClicked.connect(self.open_expense)
        root.addWidget(self.table, 1)
        self.refresh()

    def open_expense(self, row, column):
        item = self.table.item(row, 0)
        if item is None:
            return
        expense_id = item.data(Qt.ItemDataRole.UserRole)
        if not expense_id:
            return
        dialog = ExpenseDetailsDialog(expense_id, self)
        dialog.exec()
        self.refresh()

    def add_expense(self):
        dialog = ExpenseDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            QMessageBox.information(self, "Expense recorded", "The expense and its accounting journal were saved successfully.")

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export expenses", "BizNest_Expenses.csv", "CSV files (*.csv)")
        if not path:
            return
        headers = ["Date", "Expense No.", "Category", "Payee", "Description", "Reference",
                   "Total", "Paid", "Outstanding", "Status", "Voucher"]
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle)
                writer.writerow(headers)
                for row in range(self.table.rowCount()):
                    writer.writerow([self.table.item(row, col).text() if self.table.item(row, col) else ""
                                     for col in range(self.table.columnCount())])
            QMessageBox.information(self, "Export complete", f"Expense register exported to:\\n{path}")
        except OSError as error:
            QMessageBox.critical(self, "Export failed", str(error))

    def show_category_summary(self):
        qfrom, qto = self.from_date.date(), self.to_date.date()
        start = date(qfrom.year(), qfrom.month(), qfrom.day())
        end = date(qto.year(), qto.month(), qto.day())
        if start > end:
            QMessageBox.warning(self, "Invalid date range", "Start date must not be after end date.")
            return
        rows = expense_category_summary(start, end)
        if not rows:
            QMessageBox.information(self, "Category summary", "No expenses in this date range.")
            return
        lines = [f"{r['category']}: {_money(r['total'])} total · {_money(r['paid'])} paid · "
                 f"{_money(r['outstanding'])} outstanding ({r['count']} records)" for r in rows]
        QMessageBox.information(self, "Expense category summary", "\\n".join(lines))

    def refresh(self):
        qfrom, qto = self.from_date.date(), self.to_date.date()
        start = date(qfrom.year(), qfrom.month(), qfrom.day())
        end = date(qto.year(), qto.month(), qto.day())
        if start > end:
            self.table.setRowCount(0)
            self.summary.setText("Start date must not be after end date.")
            return
        rows = list_expenses(start, end)
        status = self.status_filter.currentData()
        if status != "ALL":
            rows = [row for row in rows if row["status"] == status]
        summary = {"total": sum((x["total"] for x in rows), Decimal("0")),
                   "paid": sum((x["paid"] for x in rows), Decimal("0")),
                   "unpaid": sum((x["outstanding"] for x in rows), Decimal("0")),
                   "count": len(rows)}
        self.summary.setText(
            f"Total: {_money(summary['total'])}     Paid: {_money(summary['paid'])}     Unpaid: {_money(summary['unpaid'])}     Records: {summary['count']}"
        )
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            values = [row["date"].strftime("%d %b %Y"), row["number"], row["category"], row["payee"],
                      row["description"], row["reference"], _money(row["total"]), _money(row["paid"]),
                      _money(row["outstanding"]), row["status"], row["voucher"]]
            for c, value in enumerate(values):
                item = QTableWidgetItem(str(value or "—"))
                if c == 0:
                    item.setData(Qt.ItemDataRole.UserRole, row["id"])
                if c == 6:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setStretchLastSection(True)
