from datetime import date
from decimal import Decimal
import csv
import html
from pathlib import Path

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QFileDialog, QLineEdit, QMessageBox, QPushButton, QTabWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from .date_picker import BizNestDateEdit

from ..services.accounting_service import (
    AccountingError, accounting_overview, balance_sheet, ensure_accounting_ready,
    general_ledger, journal_register, list_account_choices, list_accounts,
    list_manual_journal_account_choices,
    money, profit_and_loss, record_manual_journal, trial_balance,
)
from ..database import SessionLocal
from ..tenant_context import get_active_business_id
from ..models import AccountingSettings, JournalEntry
from ..services.business_service import get_business


def _fmt(value):
    return f"₹ {float(value or 0):,.2f}"


def _date_to_py(qdate):
    return date(qdate.year(), qdate.month(), qdate.day())


def _put(table, row, col, value, align_right=False):
    item = QTableWidgetItem(str(value))
    if align_right:
        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    table.setItem(row, col, item)


def _prepare_table(table, headers, stretch_column=None):
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setAlternatingRowColors(True)
    header = table.horizontalHeader()
    header.setMinimumSectionSize(82)
    for col in range(len(headers)):
        header.setSectionResizeMode(
            col, QHeaderView.ResizeMode.Stretch if col == stretch_column
            else QHeaderView.ResizeMode.ResizeToContents
        )


class JournalVoucherDetailsDialog(QDialog):
    """Read-only view of a posted journal voucher."""

    def __init__(self, entry_id, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Journal voucher details")
        self.resize(850, 520)
        self.setMinimumSize(700, 420)

        with SessionLocal() as session:
            entry = session.get(JournalEntry, int(entry_id))
            if entry is None:
                self.entry_data = None
            else:
                self.entry_data = {
                    "date": entry.entry_date,
                    "voucher": entry.voucher_number,
                    "type": entry.voucher_type,
                    "reference": entry.reference_number or "—",
                    "narration": entry.narration or "—",
                    "lines": [
                        {
                            "code": line.account.code,
                            "account": line.account.name,
                            "note": line.note or "",
                            "debit": money(line.debit),
                            "credit": money(line.credit),
                        }
                        for line in entry.lines
                    ],
                }

        root = QVBoxLayout(self)
        if self.entry_data is None:
            root.addWidget(QLabel("This voucher could not be found for the active business."))
        else:
            data = self.entry_data
            title = QLabel(f"{data['voucher']}  ·  {data['type']}")
            title.setStyleSheet("font-size: 17px; font-weight: 600;")
            root.addWidget(title)
            details = QFormLayout()
            details.addRow("Date:", QLabel(data["date"].strftime("%d %b %Y")))
            details.addRow("Reference:", QLabel(data["reference"]))
            details.addRow("Narration:", QLabel(data["narration"]))
            root.addLayout(details)

            table = QTableWidget(0, 5)
            _prepare_table(table, ["Account Code", "Account", "Line Note", "Debit", "Credit"], stretch_column=2)
            table.setRowCount(len(data["lines"]))
            total_debit = Decimal("0.00")
            total_credit = Decimal("0.00")
            for row, line in enumerate(data["lines"]):
                values = [line["code"], line["account"], line["note"], _fmt(line["debit"]), _fmt(line["credit"])]
                for col, value in enumerate(values):
                    _put(table, row, col, value, col in (3, 4))
                total_debit += Decimal(str(line["debit"]))
                total_credit += Decimal(str(line["credit"]))
            table.resizeRowsToContents()
            root.addWidget(table, 1)

            totals = QLabel(f"Total Debit: {_fmt(total_debit)}        Total Credit: {_fmt(total_credit)}")
            totals.setStyleSheet("font-weight: 600;")
            root.addWidget(totals)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        root.addWidget(buttons)


class JournalVoucherDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New journal voucher")
        # The journal grid hosts several input widgets inside table cells. Give
        # the dialog and rows enough room so Windows DPI scaling does not clip
        # the selected account or entered amounts.
        self.resize(960, 570)
        self.setMinimumSize(900, 540)
        self.accounts = list_manual_journal_account_choices()
        root = QVBoxLayout(self)
        form = QFormLayout()
        self.entry_date = BizNestDateEdit(QDate.currentDate())
        self.entry_date.setCalendarPopup(True)
        self.reference = QLineEdit()
        self.reference.setPlaceholderText("Optional reference")
        self.narration = QLineEdit()
        self.narration.setPlaceholderText("Describe the reason for this journal")
        form.addRow("Entry date", self.entry_date)
        form.addRow("Reference", self.reference)
        form.addRow("Narration *", self.narration)
        root.addLayout(form)

        help_text = QLabel(
            "Enter at least two lines. Each line must have either a debit or a credit. "
            "Total debits must equal total credits. Use this voucher to enter verified "
            "opening cash/bank balances or other properly supported adjustments."
        )
        help_text.setObjectName("Muted")
        help_text.setWordWrap(True)
        root.addWidget(help_text)

        actions = QHBoxLayout()
        add = QPushButton("Add line")
        add.setObjectName("Secondary")
        add.clicked.connect(self.add_line)
        remove = QPushButton("Remove selected line")
        remove.setObjectName("Secondary")
        remove.clicked.connect(self.remove_line)
        actions.addWidget(add)
        actions.addWidget(remove)
        actions.addStretch(1)
        root.addLayout(actions)

        self.table = QTableWidget(0, 4)
        _prepare_table(self.table, ["Account", "Debit (₹)", "Credit (₹)", "Line note"], stretch_column=0)
        self.table.setWordWrap(False)
        self.table.setMinimumHeight(190)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.verticalHeader().setMinimumSectionSize(40)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2, 3):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 145)
        self.table.setColumnWidth(2, 145)
        self.table.setColumnWidth(3, 170)
        root.addWidget(self.table, 1)
        self.total_label = QLabel("Total debit: ₹ 0.00     Total credit: ₹ 0.00")
        self.total_label.setStyleSheet("font-size: 11pt; font-weight: 650; background: transparent;")
        root.addWidget(self.total_label)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Post journal")
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        self.add_line()
        self.add_line()

    @staticmethod
    def _amount_widget():
        widget = QDoubleSpinBox()
        widget.setRange(0, 999999999)
        widget.setDecimals(2)
        widget.setGroupSeparatorShown(True)
        widget.setMinimumWidth(138)
        widget.setMinimumHeight(34)
        widget.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        # Override the page-wide 8px padding: table-cell editors need compact
        # padding or their text becomes clipped at normal row heights.
        widget.setStyleSheet(
            "QDoubleSpinBox { color: #172033; background: #ffffff; "
            "border: 1px solid #cbd5e1; border-radius: 5px; "
            "padding: 2px 5px; min-height: 28px; }"
        )
        return widget

    def add_line(self):
        row = self.table.rowCount()
        self.table.insertRow(row)
        account = QComboBox()
        account.setEditable(False)
        account.setMinimumHeight(34)
        account.setMinimumContentsLength(24)
        account.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        account.setStyleSheet(
            "QComboBox { color: #172033; background: #ffffff; "
            "border: 1px solid #cbd5e1; border-radius: 5px; "
            "padding: 2px 5px; min-height: 28px; } "
            "QComboBox::drop-down { width: 24px; } "
            "QComboBox QAbstractItemView { color: #172033; background: #ffffff; "
            "selection-background-color: #e3edfb; }"
        )
        for item in self.accounts:
            label = f"{item['code']} — {item['name']}"
            account.addItem(label, item["system_key"])
            account.setItemData(account.count() - 1, label, Qt.ItemDataRole.ToolTipRole)
        if account.count():
            account.setCurrentIndex(0)
            account.setToolTip(account.currentText())
        debit = self._amount_widget()
        credit = self._amount_widget()
        note = QLineEdit()
        note.setMinimumWidth(155)
        note.setMinimumHeight(34)
        note.setStyleSheet(
            "QLineEdit { color: #172033; background: #ffffff; "
            "border: 1px solid #cbd5e1; border-radius: 5px; "
            "padding: 2px 5px; min-height: 28px; }"
        )
        note.setPlaceholderText("Optional")
        debit.valueChanged.connect(self._update_totals)
        credit.valueChanged.connect(self._update_totals)
        self.table.setCellWidget(row, 0, account)
        self.table.setCellWidget(row, 1, debit)
        self.table.setCellWidget(row, 2, credit)
        self.table.setCellWidget(row, 3, note)
        self._update_totals()

    def remove_line(self):
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Select a line", "Select a journal line first.")
            return
        if self.table.rowCount() <= 2:
            QMessageBox.information(self, "Minimum lines", "A journal must have at least two lines.")
            return
        self.table.removeRow(row)
        self._update_totals()

    def _collect_lines(self):
        lines = []
        for row in range(self.table.rowCount()):
            account = self.table.cellWidget(row, 0)
            debit = self.table.cellWidget(row, 1)
            credit = self.table.cellWidget(row, 2)
            note = self.table.cellWidget(row, 3)
            lines.append({
                "account_key": account.currentData(),
                "debit": debit.value(),
                "credit": credit.value(),
                "note": note.text(),
            })
        return lines

    def _update_totals(self, *_):
        lines = self._collect_lines() if hasattr(self, "table") else []
        debit = sum((Decimal(str(x["debit"])) for x in lines), Decimal("0"))
        credit = sum((Decimal(str(x["credit"])) for x in lines), Decimal("0"))
        self.total_label.setText(
            f"Total debit: {_fmt(debit)}     Total credit: {_fmt(credit)}     "
            f"Difference: {_fmt(abs(debit-credit))}"
        )

    def _validate_and_accept(self):
        if not self.narration.text().strip():
            QMessageBox.warning(self, "Narration required", "Enter a narration for this journal voucher.")
            return
        lines = self._collect_lines()
        nonzero = [x for x in lines if x["debit"] > 0 or x["credit"] > 0]
        debit = sum((Decimal(str(x["debit"])) for x in nonzero), Decimal("0"))
        credit = sum((Decimal(str(x["credit"])) for x in nonzero), Decimal("0"))
        if len(nonzero) < 2 or debit <= 0 or debit != credit:
            QMessageBox.warning(
                self, "Journal not balanced",
                "Enter at least two non-zero lines and make sure total debit equals total credit."
            )
            return
        try:
            record_manual_journal(
                _date_to_py(self.entry_date.date()), self.narration.text(), nonzero,
                self.reference.text(),
            )
            self.accept()
        except AccountingError as error:
            QMessageBox.warning(self, "Could not post journal", str(error))


class AccountsPage(QWidget):
    def __init__(self):
        super().__init__()
        ensure_accounting_ready()
        self.tabs = QTabWidget()
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        title = QLabel("Accounts & Financial Management")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        subtitle = QLabel("Double-entry journals, account balances and financial statements.")
        subtitle.setObjectName("Muted")
        root.addWidget(subtitle)

        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.notice.setObjectName("Muted")
        self.notice.setStyleSheet(
            "background: #eef4fb; color: #36516f; border: 1px solid #d8e5f3; "
            "border-radius: 8px; padding: 10px;"
        )
        root.addWidget(self.notice)

        self.tabs.addTab(self._overview_tab(), "Overview")
        self.tabs.addTab(self._chart_tab(), "Chart of Accounts")
        self.tabs.addTab(self._ledger_tab(), "General Ledger")
        self.tabs.addTab(self._trial_balance_tab(), "Trial Balance")
        self.tabs.addTab(self._profit_loss_tab(), "Profit & Loss")
        self.tabs.addTab(self._balance_sheet_tab(), "Balance Sheet")
        self.tabs.addTab(self._journals_tab(), "Journal Vouchers")
        root.addWidget(self.tabs, 1)

    def _card(self, caption):
        card = QFrame()
        card.setObjectName("Metric")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 12, 16, 12)
        value = QLabel("₹ 0.00")
        value.setObjectName("MetricValue")
        label = QLabel(caption)
        label.setObjectName("MetricCaption")
        layout.addWidget(value)
        layout.addWidget(label)
        return card, value

    def _overview_tab(self):
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(12, 14, 12, 12)
        metrics = QHBoxLayout()
        self.asset_value = QLabel("₹ 0.00")
        self.liability_value = QLabel("₹ 0.00")
        self.profit_value = QLabel("₹ 0.00")
        for label, caption in [
            (self.asset_value, "Total assets"),
            (self.liability_value, "Total liabilities"),
            (self.profit_value, "Net profit / (loss)"),
        ]:
            card = QFrame(); card.setObjectName("Metric")
            box = QVBoxLayout(card); box.setContentsMargins(16, 12, 16, 12)
            label.setObjectName("MetricValue")
            cap = QLabel(caption); cap.setObjectName("MetricCaption")
            box.addWidget(label); box.addWidget(cap); metrics.addWidget(card)
        root.addLayout(metrics)

        cash = QFrame(); cash.setObjectName("Panel")
        cash_layout = QVBoxLayout(cash); cash_layout.setContentsMargins(18, 14, 18, 14)
        cash_title = QLabel("Cash & bank position")
        cash_title.setStyleSheet("font-size: 13pt; font-weight: 700; background: transparent;")
        cash_layout.addWidget(cash_title)
        self.cash_bank_label = QLabel("Cash in Hand: ₹ 0.00     Bank / UPI: ₹ 0.00")
        self.cash_bank_label.setObjectName("Muted")
        cash_layout.addWidget(self.cash_bank_label)
        root.addWidget(cash)

        actions = QHBoxLayout()
        journal = QPushButton("New journal voucher")
        journal.setObjectName("Primary")
        journal.clicked.connect(self.new_journal)
        refresh = QPushButton("Refresh accounts")
        refresh.setObjectName("Secondary")
        refresh.clicked.connect(self.refresh)
        actions.addWidget(journal); actions.addWidget(refresh); actions.addStretch(1)
        root.addLayout(actions)

        self.overview_tb = QTableWidget(0, 4)
        _prepare_table(self.overview_tb, ["Code", "Account", "Type", "Balance"], stretch_column=1)
        root.addWidget(QLabel("Account balances"))
        root.addWidget(self.overview_tb, 1)
        return page

    def _chart_tab(self):
        page = QWidget(); root = QVBoxLayout(page)
        root.setContentsMargins(12, 14, 12, 12)
        desc = QLabel("System accounts are created automatically. Their balances come from posted journal entries.")
        desc.setObjectName("Muted"); root.addWidget(desc)
        self.chart_table = QTableWidget(0, 5)
        _prepare_table(self.chart_table, ["Code", "Account name", "Type", "Balance", "Side"], stretch_column=1)
        root.addWidget(self.chart_table, 1)
        return page

    def _ledger_tab(self):
        page = QWidget(); root = QVBoxLayout(page)
        root.setContentsMargins(12, 14, 12, 12)
        filters = QHBoxLayout()
        self.ledger_account = QComboBox()
        self.ledger_from = BizNestDateEdit(QDate(2000, 1, 1)); self.ledger_from.setCalendarPopup(True)
        self.ledger_to = BizNestDateEdit(QDate.currentDate()); self.ledger_to.setCalendarPopup(True)
        load = QPushButton("Show ledger"); load.setObjectName("Primary"); load.clicked.connect(self.refresh_ledger)
        filters.addWidget(QLabel("Account")); filters.addWidget(self.ledger_account, 2)
        filters.addWidget(QLabel("From")); filters.addWidget(self.ledger_from)
        filters.addWidget(QLabel("To")); filters.addWidget(self.ledger_to)
        filters.addWidget(load)
        root.addLayout(filters)
        self.ledger_table = QTableWidget(0, 7)
        _prepare_table(self.ledger_table, ["Date", "Voucher", "Type", "Reference", "Narration", "Debit", "Credit"], stretch_column=4)
        root.addWidget(self.ledger_table, 1)
        self.ledger_balance = QLabel("Closing balance: ₹ 0.00")
        self.ledger_balance.setStyleSheet("font-weight: 650; background: transparent;")
        root.addWidget(self.ledger_balance)
        return page

    def _trial_balance_tab(self):
        page = QWidget(); root = QVBoxLayout(page)
        root.setContentsMargins(12, 14, 12, 12)
        bar = QHBoxLayout()
        self.tb_date = BizNestDateEdit(QDate.currentDate()); self.tb_date.setCalendarPopup(True)
        btn = QPushButton("Refresh trial balance"); btn.setObjectName("Primary"); btn.clicked.connect(self.refresh_trial_balance)
        bar.addWidget(QLabel("As of")); bar.addWidget(self.tb_date); bar.addWidget(btn); bar.addStretch(1)
        root.addLayout(bar)
        self.tb_table = QTableWidget(0, 5)
        _prepare_table(self.tb_table, ["Code", "Account", "Type", "Debit", "Credit"], stretch_column=1)
        root.addWidget(self.tb_table, 1)
        self.tb_total = QLabel("Total debit: ₹ 0.00     Total credit: ₹ 0.00")
        self.tb_total.setStyleSheet("font-weight: 700; background: transparent;")
        root.addWidget(self.tb_total)
        return page

    def _profit_loss_tab(self):
        page = QWidget(); root = QVBoxLayout(page)
        root.setContentsMargins(12, 14, 12, 12)
        bar = QHBoxLayout()
        self.pl_from = BizNestDateEdit(QDate.currentDate().addMonths(-12)); self.pl_from.setCalendarPopup(True)
        self.pl_to = BizNestDateEdit(QDate.currentDate()); self.pl_to.setCalendarPopup(True)
        btn = QPushButton("Generate P&L"); btn.setObjectName("Primary"); btn.clicked.connect(self.refresh_profit_loss)
        bar.addWidget(QLabel("From")); bar.addWidget(self.pl_from)
        bar.addWidget(QLabel("To")); bar.addWidget(self.pl_to); bar.addWidget(btn); bar.addStretch(1)
        root.addLayout(bar)
        self.pl_table = QTableWidget(0, 3)
        _prepare_table(self.pl_table, ["Code", "Account", "Amount"], stretch_column=1)
        root.addWidget(self.pl_table, 1)
        self.pl_total = QLabel("Income: ₹ 0.00     Expenses: ₹ 0.00     Net profit: ₹ 0.00")
        self.pl_total.setStyleSheet("font-weight: 700; background: transparent;")
        root.addWidget(self.pl_total)
        return page

    def _balance_sheet_tab(self):
        page = QWidget(); root = QVBoxLayout(page)
        root.setContentsMargins(12, 14, 12, 12)
        bar = QHBoxLayout()
        self.bs_date = BizNestDateEdit(QDate.currentDate()); self.bs_date.setCalendarPopup(True)
        btn = QPushButton("Generate balance sheet"); btn.setObjectName("Primary"); btn.clicked.connect(self.refresh_balance_sheet)
        bar.addWidget(QLabel("As of")); bar.addWidget(self.bs_date); bar.addWidget(btn); bar.addStretch(1)
        root.addLayout(bar)
        self.bs_table = QTableWidget(0, 3)
        _prepare_table(self.bs_table, ["Section / Code", "Account", "Balance"], stretch_column=1)
        root.addWidget(self.bs_table, 1)
        self.bs_total = QLabel("Assets: ₹ 0.00     Liabilities & equity: ₹ 0.00     Difference: ₹ 0.00")
        self.bs_total.setStyleSheet("font-weight: 700; background: transparent;")
        root.addWidget(self.bs_total)
        exports = QHBoxLayout()
        exports.addStretch(1)
        csv_btn = QPushButton("Export CSV"); csv_btn.clicked.connect(self.export_balance_sheet_csv)
        excel_btn = QPushButton("Export Excel"); excel_btn.clicked.connect(self.export_balance_sheet_excel)
        pdf_btn = QPushButton("Export PDF"); pdf_btn.clicked.connect(self.export_balance_sheet_pdf)
        exports.addWidget(csv_btn); exports.addWidget(excel_btn); exports.addWidget(pdf_btn)
        root.addLayout(exports)
        self.bs_result = None
        return page

    def _journals_tab(self):
        page = QWidget(); root = QVBoxLayout(page)
        root.setContentsMargins(12, 14, 12, 12)
        bar = QHBoxLayout()
        add = QPushButton("New journal voucher"); add.setObjectName("Primary"); add.clicked.connect(self.new_journal)
        refresh = QPushButton("Refresh"); refresh.setObjectName("Secondary"); refresh.clicked.connect(self.refresh_journals)
        bar.addWidget(add); bar.addWidget(refresh); bar.addStretch(1); root.addLayout(bar)
        self.journal_table = QTableWidget(0, 7)
        _prepare_table(self.journal_table, ["Date", "Voucher", "Type", "Reference", "Narration", "Debit", "Credit"], stretch_column=4)
        self.journal_table.itemActivated.connect(self.open_journal_details)
        root.addWidget(self.journal_table, 1)
        return page

    def refresh(self):
        ensure_accounting_ready()
        with SessionLocal() as session:
            settings = session.get(AccountingSettings, get_active_business_id())
            cutover = settings.cutover_date if settings else date.today()
        self.notice.setText(
            f"Accounts opening position was carried forward on {cutover:%d %b %Y} from current customer balances, "
            "supplier balances and on-hand inventory. Earlier invoices and bills remain in their original modules; "
            "new activity is posted to the double-entry ledger. Cash and bank opening balances start at zero—use a "
            "journal voucher to enter balances verified from your statements."
        )
        self._refresh_summary_and_chart()
        self.refresh_ledger_choices()
        self.refresh_trial_balance()
        self.refresh_profit_loss()
        self.refresh_balance_sheet()
        self.refresh_journals()

    def _refresh_summary_and_chart(self):
        summary = accounting_overview()
        self.asset_value.setText(_fmt(summary["total_assets"]))
        self.liability_value.setText(_fmt(summary["total_liabilities"]))
        self.profit_value.setText(_fmt(summary["net_profit"]))
        rows = list_accounts()
        cash = next((x for x in rows if x["system_key"] == "cash"), None)
        bank = next((x for x in rows if x["system_key"] == "bank"), None)
        self.cash_bank_label.setText(
            f"Cash in Hand: {_fmt(cash['balance'] if cash else 0)} {cash['balance_side'] if cash else ''}     "
            f"Bank / UPI: {_fmt(bank['balance'] if bank else 0)} {bank['balance_side'] if bank else ''}"
        )
        for table in (self.overview_tb, self.chart_table):
            table.setRowCount(len(rows))
            for row, account in enumerate(rows):
                _put(table, row, 0, account["code"])
                _put(table, row, 1, account["name"])
                _put(table, row, 2, account["account_type"])
                if table is self.overview_tb:
                    _put(table, row, 3, f"{_fmt(account['balance'])} {account['balance_side']}", True)
                else:
                    _put(table, row, 3, _fmt(account["balance"]), True)
                    _put(table, row, 4, account["balance_side"])
            table.resizeRowsToContents()

    def refresh_ledger_choices(self):
        selected = self.ledger_account.currentData() if self.ledger_account.count() else None
        self.ledger_account.clear()
        for account in list_account_choices():
            self.ledger_account.addItem(f"{account['code']} — {account['name']}", account["id"])
        if selected is not None:
            index = self.ledger_account.findData(selected)
            if index >= 0:
                self.ledger_account.setCurrentIndex(index)
        if self.ledger_account.count():
            self.refresh_ledger()

    def refresh_ledger(self):
        account_id = self.ledger_account.currentData()
        if account_id is None:
            self.ledger_table.setRowCount(0); return
        rows = general_ledger(account_id, _date_to_py(self.ledger_from.date()), _date_to_py(self.ledger_to.date()))
        self.ledger_table.setRowCount(len(rows))
        for row, item in enumerate(rows):
            values = [item["date"].strftime("%d %b %Y"), item["voucher"], item["type"],
                      item["reference"], item["narration"], _fmt(item["debit"]), _fmt(item["credit"])]
            for col, value in enumerate(values): _put(self.ledger_table, row, col, value, col in (5, 6))
        self.ledger_table.resizeRowsToContents()
        if rows:
            last = rows[-1]
            self.ledger_balance.setText(f"Closing balance: {_fmt(last['balance'])} {last['balance_side']}")
        else:
            self.ledger_balance.setText("No journal entries for this account and date range.")

    def refresh_trial_balance(self):
        rows, debit, credit = trial_balance(_date_to_py(self.tb_date.date()))
        self.tb_table.setRowCount(len(rows))
        for row, item in enumerate(rows):
            vals = [item["code"], item["name"], item["account_type"], _fmt(item["debit"]), _fmt(item["credit"])]
            for col, value in enumerate(vals): _put(self.tb_table, row, col, value, col in (3, 4))
        self.tb_table.resizeRowsToContents()
        self.tb_total.setText(f"Total debit: {_fmt(debit)}     Total credit: {_fmt(credit)}     Difference: {_fmt(debit-credit)}")

    def refresh_profit_loss(self):
        result = profit_and_loss(_date_to_py(self.pl_from.date()), _date_to_py(self.pl_to.date()))
        rows = [("INCOME", x) for x in result["income_rows"]] + [("EXPENSE", x) for x in result["expense_rows"]]
        self.pl_table.setRowCount(len(rows) + 2)
        for row, (section, item) in enumerate(rows):
            _put(self.pl_table, row, 0, f"{section} · {item['code']}")
            _put(self.pl_table, row, 1, item["name"])
            _put(self.pl_table, row, 2, _fmt(item["amount"]), True)
        footer = len(rows)
        _put(self.pl_table, footer, 1, "Total income")
        _put(self.pl_table, footer, 2, _fmt(result["total_income"]), True)
        _put(self.pl_table, footer + 1, 1, "Total expenses")
        _put(self.pl_table, footer + 1, 2, _fmt(result["total_expenses"]), True)
        self.pl_total.setText(
            f"Income: {_fmt(result['total_income'])}     Expenses: {_fmt(result['total_expenses'])}     "
            f"Net profit / (loss): {_fmt(result['net_profit'])}"
        )

    def refresh_balance_sheet(self):
        result = balance_sheet(_date_to_py(self.bs_date.date()))
        self.bs_result = result
        sections = [("ASSETS", result["assets"]), ("LIABILITIES", result["liabilities"]), ("EQUITY", result["equity"])]
        values = []
        for title, rows in sections:
            values.append((title, title, None))
            values.extend((x["code"], x["name"], x["amount"]) for x in rows)
        self.bs_table.setRowCount(len(values))
        for row, (code, name, amount) in enumerate(values):
            _put(self.bs_table, row, 0, code)
            _put(self.bs_table, row, 1, name)
            if amount is not None: _put(self.bs_table, row, 2, _fmt(amount), True)
        self.bs_table.resizeRowsToContents()
        self.bs_total.setText(
            f"Assets: {_fmt(result['total_assets'])}     "
            f"Liabilities & equity: {_fmt(result['liabilities_and_equity'])}     "
            f"Difference: {_fmt(result['difference'])}"
        )

    def refresh_journals(self):
        rows = journal_register()
        self.journal_table.setRowCount(len(rows))
        for row, item in enumerate(rows):
            values = [item["date"].strftime("%d %b %Y"), item["voucher"], item["type"],
                      item["reference"], item["narration"], _fmt(item["debit"]), _fmt(item["credit"])]
            for col, value in enumerate(values): _put(self.journal_table, row, col, value, col in (5, 6))
            self.journal_table.item(row, 0).setData(Qt.ItemDataRole.UserRole, item["id"])
        self.journal_table.resizeRowsToContents()

    def open_journal_details(self, item=None):
        row = item.row() if item is not None else self.journal_table.currentRow()
        if row < 0:
            return
        date_item = self.journal_table.item(row, 0)
        entry_id = date_item.data(Qt.ItemDataRole.UserRole) if date_item else None
        if entry_id is None:
            return
        JournalVoucherDetailsDialog(entry_id, self).exec()

    def new_journal(self):
        dialog = JournalVoucherDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()


    def _balance_sheet_export_data(self):
        if self.bs_result is None:
            self.refresh_balance_sheet()
        result = self.bs_result
        rows = []
        for section, key in (("ASSETS", "assets"), ("LIABILITIES", "liabilities"), ("EQUITY", "equity")):
            rows.append((section, section, None))
            rows.extend((item["code"], item["name"], item["amount"]) for item in result.get(key, []))
        return result, rows, _date_to_py(self.bs_date.date())

    def _balance_sheet_profile(self):
        profile = get_business()
        return profile, (profile.business_name if profile and profile.business_name else "BizNest")

    def export_balance_sheet_csv(self):
        result, rows, report_date = self._balance_sheet_export_data()
        profile, business_name = self._balance_sheet_profile()
        path, _ = QFileDialog.getSaveFileName(self, "Export balance sheet as CSV", f"balance_sheet_{report_date:%Y%m%d}.csv", "CSV files (*.csv)")
        if not path: return
        if not path.lower().endswith(".csv"): path += ".csv"
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle)
                writer.writerow([business_name]); writer.writerow(["GSTIN", profile.gstin if profile else ""])
                writer.writerow(["Address", profile.address if profile else ""])
                writer.writerow(["Balance Sheet", f"As of {report_date:%d %b %Y}"]); writer.writerow([])
                writer.writerow(["Section / Code", "Account", "Balance"])
                for code, name, amount in rows:
                    writer.writerow([code, name, "" if amount is None else f"{Decimal(str(amount)):.2f}"])
                writer.writerow([])
                for label, key in (("Total assets", "total_assets"), ("Liabilities & equity", "liabilities_and_equity"), ("Difference", "difference")):
                    writer.writerow([label, f"{Decimal(str(result[key])):.2f}"])
            QMessageBox.information(self, "Export complete", f"Balance Sheet CSV saved to:\n{path}")
        except Exception as error:
            QMessageBox.critical(self, "Export failed", str(error))

    def export_balance_sheet_excel(self):
        result, rows, report_date = self._balance_sheet_export_data()
        profile, business_name = self._balance_sheet_profile()
        path, _ = QFileDialog.getSaveFileName(self, "Export balance sheet as Excel", f"balance_sheet_{report_date:%Y%m%d}.xlsx", "Excel workbook (*.xlsx)")
        if not path: return
        if not path.lower().endswith(".xlsx"): path += ".xlsx"
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            from openpyxl.utils import get_column_letter
            from openpyxl.drawing.image import Image as ExcelImage
            workbook = Workbook(); sheet = workbook.active; sheet.title = "Balance Sheet"
            sheet.append([business_name]); sheet["A1"].font = Font(bold=True, size=16, color="172033")
            sheet.append([f"GSTIN: {profile.gstin or '—'}" if profile else "GSTIN: —"])
            sheet.append([profile.address if profile and profile.address else ""])
            sheet.append([f"Balance Sheet · As of {report_date:%d %b %Y}"]); sheet["A4"].font = Font(bold=True, size=13, color="315D9A")
            sheet.append([]); sheet.append(["Section / Code", "Account", "Balance"])
            for cell in sheet[6]: cell.font = Font(bold=True, color="FFFFFF"); cell.fill = PatternFill("solid", fgColor="315D9A")
            for code, name, amount in rows:
                sheet.append([code, name, None if amount is None else float(amount)])
                if amount is not None: sheet.cell(sheet.max_row, 3).number_format = '"₹" #,##0.00'
            sheet.append([])
            for label, key in (("Total assets", "total_assets"), ("Liabilities & equity", "liabilities_and_equity"), ("Difference", "difference")):
                sheet.append([label, None, float(result[key])]); sheet.cell(sheet.max_row, 3).number_format = '"₹" #,##0.00'; sheet.cell(sheet.max_row, 1).font = Font(bold=True)
            for col in sheet.columns:
                letter = get_column_letter(col[0].column); max_len = max((len(str(c.value or "")) for c in col), default=10)
                sheet.column_dimensions[letter].width = min(max(max_len + 3, 14), 42)
            sheet.freeze_panes = "A7"; sheet.column_dimensions["A"].width = max(sheet.column_dimensions["A"].width, 22); sheet.column_dimensions["B"].width = max(sheet.column_dimensions["B"].width, 34)
            if profile and profile.logo_path and Path(profile.logo_path).is_file():
                logo = ExcelImage(profile.logo_path)
                scale = min(140 / max(logo.width, 1), 85 / max(logo.height, 1))
                logo.width = max(1, int(logo.width * scale))
                logo.height = max(1, int(logo.height * scale))
                sheet.add_image(logo, "D1")
            workbook.save(path)
            QMessageBox.information(self, "Export complete", f"Balance Sheet Excel saved to:\n{path}")
        except Exception as error:
            QMessageBox.critical(self, "Export failed", str(error))

    def export_balance_sheet_pdf(self):
        result, rows, report_date = self._balance_sheet_export_data()
        profile, business_name = self._balance_sheet_profile()
        path, _ = QFileDialog.getSaveFileName(self, "Export balance sheet as PDF", f"balance_sheet_{report_date:%Y%m%d}.pdf", "PDF files (*.pdf)")
        if not path: return
        if not path.lower().endswith(".pdf"): path += ".pdf"
        try:
            logo_html = ""
            if profile and profile.logo_path and Path(profile.logo_path).is_file():
                logo_html = f"<img src='{html.escape(Path(profile.logo_path).resolve().as_uri(), quote=True)}' style='width:auto; height:auto; max-width:140px; max-height:85px;'>"
            address = html.escape(profile.address if profile and profile.address else "")
            gstin = html.escape(profile.gstin if profile and profile.gstin else "—")
            body_rows = []
            for code, name, amount in rows:
                amount_text = "" if amount is None else _fmt(amount)
                cls = "section" if amount is None else ""
                body_rows.append(f"<tr class='{cls}'><td>{html.escape(str(code))}</td><td>{html.escape(str(name))}</td><td class='amount'>{html.escape(amount_text)}</td></tr>")
            document = QTextDocument()
            document.setHtml(f"""<html><head><style>body{{font-family:'Segoe UI';color:#172033;font-size:10pt}}.header{{width:100%;border-collapse:collapse}}.header td{{border:0;vertical-align:middle}}.header .logo-cell{{width:155px;height:95px}}.header img{{max-width:140px;max-height:85px}}.brand{{font-size:16pt;font-weight:bold}}.meta{{color:#52627a;font-size:8.5pt}}h2{{color:#315d9a;font-size:14pt}}table.data{{width:100%;border-collapse:collapse;font-size:9pt}}.data th{{background:#eaf0f8;text-align:left}}.data td,.data th{{border:1px solid #d8e0eb;padding:6px}}.data tr.section td{{background:#f0f4fa;font-weight:bold}}.amount{{text-align:right}}</style></head><body>
            <table class='header'><tr><td class='logo-cell'>{logo_html}</td><td><div class='brand'>{html.escape(business_name)}</div><div class='meta'>{address}<br/>GSTIN: {gstin}</div></td></tr></table>
            <h2>Balance Sheet</h2><p>As of {report_date:%d %b %Y}</p>
            <table class='data'><thead><tr><th>Section / Code</th><th>Account</th><th>Balance</th></tr></thead><tbody>{''.join(body_rows)}</tbody></table><br/>
            <p><b>Total assets:</b> {_fmt(result['total_assets'])}</p><p><b>Liabilities &amp; equity:</b> {_fmt(result['liabilities_and_equity'])}</p><p><b>Difference:</b> {_fmt(result['difference'])}</p></body></html>""")
            printer = QPrinter(QPrinter.PrinterMode.HighResolution); printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat); printer.setOutputFileName(path)
            printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4)); printer.setPageOrientation(QPageLayout.Orientation.Portrait)
            document.print_(printer)
            QMessageBox.information(self, "Export complete", f"Balance Sheet PDF saved to:\n{path}")
        except Exception as error:
            QMessageBox.critical(self, "Export failed", str(error))
