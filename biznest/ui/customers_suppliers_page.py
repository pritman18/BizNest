from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFormLayout, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPushButton, QTabWidget, QTableWidget, QTableWidgetItem,
    QTextEdit, QVBoxLayout, QWidget,
)

from ..services.party_service import (
    PartyError, customer_history, customer_summary, delete_customer,
    delete_supplier, get_customer, get_supplier, list_customers, list_suppliers,
    save_customer, save_supplier, set_customer_active, set_supplier_active,
    supplier_history, supplier_summary,
)


class PartyDialog(QDialog):
    def __init__(self, kind, parent=None, party=None):
        super().__init__(parent)
        self.kind = kind
        self.party = party or {}
        self.is_new = party is None
        noun = "Customer" if kind == "customer" else "Supplier"
        self.setWindowTitle(f"Add {noun.lower()}" if self.is_new else f"Edit {noun.lower()}")
        self.setMinimumSize(620, 660)

        root = QVBoxLayout(self)
        heading = QLabel("Customer details" if kind == "customer" else "Supplier details")
        heading.setStyleSheet("font-size: 16pt; font-weight: 700; background: transparent;")
        root.addWidget(heading)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)

        details_tab = QWidget()
        details_form = QFormLayout(details_tab)
        details_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.code = QLineEdit(self.party.get("code", "Generated automatically" if self.is_new else ""))
        self.code.setReadOnly(True)
        self.name = QLineEdit(self.party.get("name", ""))
        self.name.setPlaceholderText("Enter full name or business name")
        self.party_type = QComboBox()
        self.party_type.addItems(["Business", "Individual", "Government", "Other"])
        self.party_type.setCurrentText(self.party.get("party_type", "Business"))
        self.contact_person = QLineEdit(self.party.get("contact_person", ""))
        self.phone = QLineEdit(self.party.get("phone", ""))
        self.alternate_phone = QLineEdit(self.party.get("alternate_phone", ""))
        self.email = QLineEdit(self.party.get("email", ""))
        self.gstin = QLineEdit(self.party.get("gstin", ""))
        self.gstin.setMaxLength(20)
        self.gstin.setPlaceholderText("GSTIN, if registered")
        for label, widget in [
            ("Party ID", self.code), ("Name *", self.name), ("Party type", self.party_type),
            ("Contact person", self.contact_person), ("Phone", self.phone),
            ("Alternate phone", self.alternate_phone), ("Email", self.email),
            ("GSTIN", self.gstin),
        ]:
            details_form.addRow(label, widget)
        self.tabs.addTab(details_tab, "Contact details")

        address_tab = QWidget()
        address_form = QFormLayout(address_tab)
        self.billing_address = QTextEdit(self.party.get("billing_address", ""))
        self.billing_address.setFixedHeight(86)
        self.shipping_address = QTextEdit(self.party.get("shipping_address", ""))
        self.shipping_address.setFixedHeight(86)
        self.city = QLineEdit(self.party.get("city", ""))
        self.state = QLineEdit(self.party.get("state", ""))
        self.pincode = QLineEdit(self.party.get("pincode", ""))
        self.pincode.setMaxLength(12)
        for label, widget in [
            ("Billing address", self.billing_address),
            ("Shipping address", self.shipping_address),
            ("City", self.city), ("State", self.state), ("PIN code", self.pincode),
        ]:
            address_form.addRow(label, widget)
        self.tabs.addTab(address_tab, "Address")

        balance_tab = QWidget()
        balance_form = QFormLayout(balance_tab)
        self.opening_balance = QDoubleSpinBox()
        self.opening_balance.setRange(0, 999999999999)
        self.opening_balance.setDecimals(2)
        self.opening_balance.setPrefix("₹ ")
        self.opening_balance.setGroupSeparatorShown(True)
        self.opening_balance.setValue(float(self.party.get("opening_balance", 0) or 0))
        self.balance_type = QComboBox()
        if kind == "customer":
            self.balance_type.addItem("Receivable from customer", "RECEIVABLE")
            self.balance_type.addItem("Advance held from customer", "ADVANCE")
        else:
            self.balance_type.addItem("Payable to supplier", "PAYABLE")
            self.balance_type.addItem("Advance paid to supplier", "ADVANCE")
        index = self.balance_type.findData(self.party.get("opening_balance_type"))
        if index >= 0:
            self.balance_type.setCurrentIndex(index)
        self.notes = QTextEdit(self.party.get("notes", ""))
        self.notes.setFixedHeight(110)
        balance_form.addRow("Opening balance", self.opening_balance)
        balance_form.addRow("Balance meaning", self.balance_type)
        balance_form.addRow("Notes", self.notes)
        helper = QLabel(
            "Opening balances are saved to the party ledger. Later invoices, receipts, "
            "purchases and payments will add their own ledger entries."
        )
        helper.setWordWrap(True)
        helper.setObjectName("Muted")
        balance_form.addRow(helper)
        self.tabs.addTab(balance_tab, "Opening balance & notes")

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setObjectName("Primary")
        self.buttons.accepted.connect(self._validate_and_accept)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

    def _validate_and_accept(self):
        if not self.name.text().strip():
            QMessageBox.warning(self, "Required field", "Please enter a name.")
            self.tabs.setCurrentIndex(0)
            self.name.setFocus()
            return
        self.accept()

    def values(self):
        return {
            "name": self.name.text(),
            "party_type": self.party_type.currentText(),
            "contact_person": self.contact_person.text(),
            "phone": self.phone.text(),
            "alternate_phone": self.alternate_phone.text(),
            "email": self.email.text(),
            "gstin": self.gstin.text().upper().strip(),
            "billing_address": self.billing_address.toPlainText(),
            "shipping_address": self.shipping_address.toPlainText(),
            "city": self.city.text(),
            "state": self.state.text(),
            "pincode": self.pincode.text(),
            "opening_balance": self.opening_balance.value(),
            "opening_balance_type": self.balance_type.currentData(),
            "notes": self.notes.toPlainText(),
        }


class PartyHistoryDialog(QDialog):
    def __init__(self, kind, party, parent=None):
        super().__init__(parent)
        self.kind = kind
        noun = "Customer" if kind == "customer" else "Supplier"
        self.setWindowTitle(f"{noun} ledger — {party['name']}")
        self.resize(920, 500)
        root = QVBoxLayout(self)
        heading = QLabel(f"{party['name']}  ·  {party['code']}")
        heading.setStyleSheet("font-size: 15pt; font-weight: 700; background: transparent;")
        root.addWidget(heading)
        explanation = QLabel(
            "Positive balance means receivable from this customer."
            if kind == "customer"
            else "Positive balance means payable to this supplier."
        )
        explanation.setObjectName("Muted")
        root.addWidget(explanation)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["Date", "Entry", "Reference", "Debit", "Credit", "Balance", "Note"]
        )
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        root.addWidget(self.table, 1)

        entries = customer_history(party["id"]) if kind == "customer" else supplier_history(party["id"])
        self.table.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            date_text = entry["date"].strftime("%d %b %Y %H:%M") if entry["date"] else ""
            values = [
                date_text, entry["entry_type"].replace("_", " ").title(), entry["reference_number"],
                f"₹ {float(entry['debit']):,.2f}",
                f"₹ {float(entry['credit']):,.2f}",
                f"₹ {float(entry['balance']):,.2f}", entry["note"],
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column in (3, 4, 5):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, column, item)
        self.table.resizeRowsToContents()
        close = QPushButton("Close")
        close.setObjectName("Secondary")
        close.clicked.connect(self.accept)
        root.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)


class PartyPage(QWidget):
    def __init__(self, kind):
        super().__init__()
        if kind not in {"customer", "supplier"}:
            raise ValueError("PartyPage kind must be customer or supplier.")
        self.kind = kind
        self.selected_party_id = None
        self.noun = "Customer" if kind == "customer" else "Supplier"
        self.noun_plural = "Customers" if kind == "customer" else "Suppliers"
        self.list_fn = list_customers if kind == "customer" else list_suppliers
        self.get_fn = get_customer if kind == "customer" else get_supplier
        self.save_fn = save_customer if kind == "customer" else save_supplier
        self.history_fn = customer_history if kind == "customer" else supplier_history
        self.delete_fn = delete_customer if kind == "customer" else delete_supplier
        self.toggle_fn = set_customer_active if kind == "customer" else set_supplier_active

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(13)
        title = QLabel(self.noun_plural)
        title.setObjectName("PageTitle")
        root.addWidget(title)
        subtitle = QLabel(
            f"Manage {self.noun.lower()} profiles, contact details, tax information and account balances."
        )
        subtitle.setObjectName("Muted")
        root.addWidget(subtitle)

        metrics = QHBoxLayout()
        self.count_value = QLabel("0")
        self.due_value = QLabel("₹ 0.00")
        self.advance_value = QLabel("₹ 0.00")
        due_caption = "Outstanding receivables" if kind == "customer" else "Outstanding payables"
        advance_caption = "Customer advances" if kind == "customer" else "Supplier advances paid"
        for caption, value in [
            (f"Active {self.noun_plural.lower()}", self.count_value),
            (due_caption, self.due_value),
            (advance_caption, self.advance_value),
        ]:
            card = QFrame()
            card.setObjectName("Metric")
            box = QVBoxLayout(card)
            box.setContentsMargins(16, 11, 16, 11)
            value.setObjectName("MetricValue")
            caption_label = QLabel(caption)
            caption_label.setObjectName("MetricCaption")
            box.addWidget(value)
            box.addWidget(caption_label)
            metrics.addWidget(card)
        root.addLayout(metrics)

        toolbar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by ID, name, phone, email, GSTIN or city…")
        self.search.textChanged.connect(self.refresh)
        toolbar.addWidget(self.search, 1)
        actions = [
            (f"Add {self.noun.lower()}", self.add_party, "Primary"),
            ("Edit", self.edit_party, "Secondary"),
            ("Ledger history", self.show_history, "Secondary"),
            ("Activate / deactivate", self.toggle_active, "Secondary"),
            ("Delete", self.delete_party, "Secondary"),
        ]
        for caption, callback, style in actions:
            button = QPushButton(caption)
            button.setObjectName(style)
            button.clicked.connect(callback)
            toolbar.addWidget(button)
        root.addLayout(toolbar)

        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(
            ["Party ID", "Name", "Contact person", "Phone", "City", "GSTIN", "Balance", "Balance type", "Status"]
        )
        header = self.table.horizontalHeader()
        header.setMinimumSectionSize(78)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(7, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(8, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(6, 132)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.doubleClicked.connect(lambda *_: self.edit_party())
        root.addWidget(self.table, 1)
        self.refresh()

    def _get_selected_party_id(self):
        selection = self.table.selectionModel()
        row = None
        if selection is not None:
            rows = selection.selectedRows()
            if rows:
                row = rows[0].row()
        if row is None:
            selected = self.table.selectedItems()
            if selected:
                row = selected[0].row()
        if row is None:
            current = self.table.currentItem()
            if current is not None and current.isSelected():
                row = current.row()
        if row is None:
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _selection_changed(self):
        self.selected_party_id = self._get_selected_party_id()

    def _require_selection(self):
        party_id = self._get_selected_party_id()
        self.selected_party_id = party_id
        if party_id is None:
            QMessageBox.information(self, f"Select a {self.noun.lower()}", f"Select a {self.noun.lower()} row first.")
        return party_id

    @staticmethod
    def _money(value):
        return f"₹ {float(value or 0):,.2f}"

    def refresh(self, *_):
        if not hasattr(self, "table"):
            return
        rows = self.list_fn(self.search.text())
        self.table.setRowCount(len(rows))
        for row_index, party in enumerate(rows):
            balance = party["balance"]
            values = [
                party["code"], party["name"], party["contact_person"], party["phone"],
                party["city"], party["gstin"], self._money(abs(balance)),
                party["balance_label"], "Active" if party["is_active"] else "Inactive",
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, party["id"])
                if column == 6:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row_index, column, item)
        self.table.resizeRowsToContents()
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)
        self.selected_party_id = None

        if self.kind == "customer":
            count, due, advances = customer_summary()
        else:
            count, due, advances = supplier_summary()
        self.count_value.setText(str(count))
        self.due_value.setText(self._money(due))
        self.advance_value.setText(self._money(advances))

    def add_party(self):
        dialog = PartyDialog(self.kind, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.save_fn(dialog.values())
                self.refresh()
            except PartyError as error:
                QMessageBox.warning(self, f"Could not save {self.noun.lower()}", str(error))

    def edit_party(self):
        party_id = self._require_selection()
        if party_id is None:
            return
        party = self.get_fn(party_id)
        if party is None:
            QMessageBox.warning(self, "Record unavailable", "This record no longer exists. Refresh and try again.")
            self.refresh()
            return
        dialog = PartyDialog(self.kind, self, party)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.save_fn(dialog.values(), party_id)
                self.refresh()
            except PartyError as error:
                QMessageBox.warning(self, f"Could not update {self.noun.lower()}", str(error))

    def show_history(self):
        party_id = self._require_selection()
        if party_id is None:
            return
        party = self.get_fn(party_id)
        if party is None:
            QMessageBox.warning(self, "Record unavailable", "This record no longer exists. Refresh and try again.")
            self.refresh()
            return
        PartyHistoryDialog(self.kind, party, self).exec()

    def toggle_active(self):
        party_id = self._require_selection()
        if party_id is None:
            return
        party = self.get_fn(party_id)
        if party is None:
            self.refresh()
            return
        active = not party["is_active"]
        action = "activate" if active else "deactivate"
        answer = QMessageBox.question(
            self, f"{action.title()} {self.noun.lower()}",
            f"{action.title()} {party['name']}? Historical ledger records will be retained."
        )
        if answer == QMessageBox.StandardButton.Yes:
            try:
                self.toggle_fn(party_id, active)
                self.refresh()
            except PartyError as error:
                QMessageBox.warning(self, "Status", str(error))

    def delete_party(self):
        party_id = self._require_selection()
        if party_id is None:
            return
        answer = QMessageBox.question(
            self, f"Delete {self.noun.lower()}",
            f"Delete this {self.noun.lower()}? Records with ledger history cannot be deleted."
        )
        if answer == QMessageBox.StandardButton.Yes:
            try:
                self.delete_fn(party_id)
                self.refresh()
            except PartyError as error:
                QMessageBox.warning(self, f"Cannot delete {self.noun.lower()}", str(error))
