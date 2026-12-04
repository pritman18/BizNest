from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..services.business_service import get_business
from ..services.inventory_service import inventory_summary
from ..services.sales_service import sales_summary


MODULES = [
    ("Sales", "Create invoices, record payments, and review sales."),
    ("Online Store", "Connect and manage online selling channels."),
    ("Purchases", "Record supplier purchases and incoming stock."),
    ("Inventory", "Manage products, categories, stock levels, and adjustments."),
    ("Manufacturing", "Plan production, materials, and finished goods."),
    ("Accounts", "Chart of accounts, journals, ledgers and financial statements."),
    ("Expenses", "Record and categorize business expenses."),
    ("Customers", "Maintain customer details and account history."),
    ("Suppliers", "Maintain supplier details, payables and account history."),
    ("Reports", "Review sales, stock, purchase, and financial reports."),
    ("Staff", "Manage staff profiles and access roles."),
    ("Settings", "Configure your business profile and application preferences."),
]


def panel():
    frame = QFrame()
    frame.setObjectName("Panel")
    return frame


class DashboardPage(QWidget):
    def __init__(self):
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(18)

        profile = get_business()
        business_name = profile.business_name if profile else "Your business"
        heading = QLabel("Good to see you")
        heading.setObjectName("PageTitle")
        root.addWidget(heading)
        subtitle = QLabel(f"Here's your {business_name} workspace at a glance.")
        subtitle.setObjectName("Muted")
        root.addWidget(subtitle)

        total_products, low_stock, stock_value = inventory_summary()
        sales_count, sales_value, sales_due = sales_summary()
        metrics = QHBoxLayout()
        metric_data = [
            (str(total_products), "Products in catalogue"),
            (str(low_stock), "Low-stock products"),
            (f"₹ {float(stock_value):,.2f}", "Stock valuation · cost"),
            (f"₹ {float(sales_value):,.2f}", "Sales value · all invoices"),
        ]
        for value, caption in metric_data:
            card = panel()
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(18, 16, 18, 16)
            value_label = QLabel(value)
            value_label.setObjectName("MetricValue")
            caption_label = QLabel(caption)
            caption_label.setObjectName("MetricCaption")
            card_layout.addWidget(value_label)
            card_layout.addWidget(caption_label)
            metrics.addWidget(card)
        root.addLayout(metrics)

        getting_started = panel()
        content = QVBoxLayout(getting_started)
        content.setContentsMargins(20, 18, 20, 18)
        title = QLabel("Getting started")
        title.setStyleSheet("font-size: 14pt; font-weight: 700; background: transparent;")
        content.addWidget(title)
        for line in [
            "1. Review your business profile in Settings.",
            "2. Add product categories and products in Inventory.",
            "3. Enter opening stock or record stock received.",
            "4. Record customer invoices in Sales and track receipts.",
            "5. Review stock movement history to audit quantity changes.",
        ]:
            label = QLabel(line)
            label.setObjectName("Muted")
            content.addWidget(label)
        root.addWidget(getting_started)
        root.addStretch(1)


class ModulePage(QWidget):
    def __init__(self, name, description):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        title = QLabel(name)
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        desc = QLabel(description)
        desc.setObjectName("Muted")
        layout.addWidget(desc)

        body = panel()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(22, 22, 22, 22)
        heading = QLabel(f"{name} workspace")
        heading.setStyleSheet("font-size: 15pt; font-weight: 650; background: transparent;")
        detail = QLabel(
            "This module is scaffolded in BizNest 2.0. Its complete workflow will be added "
            "in a later development milestone."
        )
        detail.setWordWrap(True)
        detail.setObjectName("Muted")
        body_layout.addWidget(heading)
        body_layout.addWidget(detail)
        body_layout.addStretch(1)
        body.setMinimumHeight(180)
        layout.addSpacing(18)
        layout.addWidget(body)
        layout.addStretch(1)


class SettingsPage(QWidget):
    """Professional settings workspace; each setting is scoped to the active business."""
    def __init__(self, on_edit):
        super().__init__()
        from PySide6.QtWidgets import QCheckBox, QComboBox, QGridLayout, QScrollArea, QStackedWidget
        from ..services.preferences_service import get_preferences, save_preferences

        self.on_edit = on_edit
        self._get_preferences = get_preferences
        self._save_preferences = save_preferences
        self._QCheckBox = QCheckBox
        self._QComboBox = QComboBox
        self._QGridLayout = QGridLayout
        self._QScrollArea = QScrollArea
        self._QStackedWidget = QStackedWidget
        self._current_section = "General"
        self._controls = {}
        self._build()

    def _build(self):
        from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QWidget
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        heading = QLabel("Settings")
        heading.setObjectName("PageTitle")
        subtitle = QLabel("Configure BizNest and manage preferences for the active business.")
        subtitle.setObjectName("Muted")
        root.addWidget(heading)
        root.addWidget(subtitle)

        body = QHBoxLayout()
        body.setSpacing(14)
        nav_frame = QFrame()
        nav_frame.setObjectName("Panel")
        nav_frame.setFixedWidth(205)
        nav = QVBoxLayout(nav_frame)
        nav.setContentsMargins(10, 12, 10, 12)
        nav.setSpacing(4)

        self.sections = [
            ("Company", "Business identity and branding"),
            ("General", "Application preferences"),
            ("Billing", "Sales and invoice behavior"),
            ("Taxation", "GST and tax preferences"),
            ("Sequences", "Document numbering"),
            ("Printing", "Print and PDF layout"),
            ("Payments", "Payment methods"),
            ("Email", "Email gateway and templates"),
            ("Users & Security", "Accounts and access control"),
            ("Backup & Restore", "Protect and recover data"),
            ("Reset Data", "Controlled data reset"),
            ("Staff Integration", "Attendance integrations"),
            ("Licensing", "Subscription and activation"),
        ]
        self.nav_buttons = {}
        for name, hint in self.sections:
            button = QPushButton(name)
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, section=name: self.show_section(section))
            nav.addWidget(button)
            self.nav_buttons[name] = button
        nav.addStretch(1)

        self.content = self._QStackedWidget()
        body.addWidget(nav_frame)
        body.addWidget(self.content, 1)
        root.addLayout(body, 1)

        self._section_widgets = {}
        for name, hint in self.sections:
            if name == "Company":
                widget = self._company_section()
            elif name == "General":
                widget = self._general_section()
            elif name == "Billing":
                widget = self._billing_section()
            elif name == "Printing":
                widget = self._printing_section()
            else:
                widget = self._planned_section(name, hint)
            self._section_widgets[name] = widget
            self.content.addWidget(widget)
        self.show_section("General")

    def _card(self, title, description, control):
        from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QLabel
        card = QFrame()
        card.setObjectName("Panel")
        layout = QHBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        text_box = QVBoxLayout()
        title_label = QLabel(title)
        title_label.setStyleSheet("font-weight: 700; font-size: 11pt; background: transparent;")
        description_label = QLabel(description)
        description_label.setObjectName("Muted")
        description_label.setWordWrap(True)
        text_box.addWidget(title_label)
        text_box.addWidget(description_label)
        layout.addLayout(text_box, 1)
        layout.addWidget(control)
        return card

    def _general_section(self):
        from PySide6.QtWidgets import QVBoxLayout, QLabel, QPushButton, QWidget
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        title = QLabel("General Settings")
        title.setStyleSheet("font-size: 17pt; font-weight: 700; color: #2864ad; background: transparent;")
        intro = QLabel("Set default behavior for this business workspace. Preferences are saved separately for each business.")
        intro.setObjectName("Muted")
        intro.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(intro)

        prefs = self._get_preferences()
        self._controls = {}
        grid = self._QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)

        def combo(key, options):
            control = self._QComboBox()
            control.addItems(options)
            control.setCurrentText(str(prefs.get(key, options[0])))
            self._controls[key] = control
            return control

        def check(key):
            control = self._QCheckBox()
            control.setChecked(bool(prefs.get(key, False)))
            self._controls[key] = control
            return control

        cards = [
            ("Default Unit", "Default measurement unit for newly created products.", combo("default_unit", ["pcs", "Nos", "kg", "g", "L", "m", "box", "set"])),
            ("Inventory Valuation", "Choose the valuation method used for stock reporting. Existing accounting entries are not changed by this preference.", combo("inventory_valuation", ["Weighted Average", "FIFO"])),
            ("Inventory Identifier", "Choose the primary identifier displayed in inventory workflows.", combo("inventory_identifier", ["SKU", "Product Name", "Barcode"])),
            ("Allow Negative Stock", "Permit sales that would take available stock below zero. This preference is saved but is not yet enforced by all workflows.", check("allow_negative_stock")),
            ("Manage Multi-Unit", "Enable multi-unit configuration for products. Multi-unit conversion workflows are planned separately.", check("manage_multi_unit")),
            ("Enable Manufacturing", "Show manufacturing as an enabled business preference. Production workflows are a later milestone.", check("enable_manufacturing")),
            ("Allow Decimal Quantity", "Allow fractional quantities such as 1.5 kg in supported entry screens.", check("allow_decimal_quantity")),
            ("Allow Sale Price Change", "Allow the operator to change the sale price while preparing an invoice.", check("allow_sale_price_change")),
            ("Round Off Total", "Round the final invoice total to the nearest rupee and post the adjustment to the ledger.", check("round_off_total")),
        ]
        for index, (title_text, description, control) in enumerate(cards):
            grid.addWidget(self._card(title_text, description, control), index // 2, index % 2)
        layout.addLayout(grid)
        note = QLabel("Note: These preferences are stored per business. Settings marked as planned are not represented as fully enforced application behavior yet.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        save = QPushButton("Save General Settings")
        save.setObjectName("Primary")
        save.clicked.connect(self._save_general)
        layout.addWidget(save, 0, Qt.AlignmentFlag.AlignRight)
        layout.addStretch(1)
        return page

    def _billing_section(self):
        from PySide6.QtWidgets import QVBoxLayout, QLabel, QPushButton, QWidget
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        title = QLabel("Billing Settings")
        title.setStyleSheet("font-size: 17pt; font-weight: 700; color: #2864ad; background: transparent;")
        intro = QLabel("Configure invoice entry behavior for the active business. Preferences are stored separately for each business.")
        intro.setObjectName("Muted")
        intro.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(intro)
        prefs = self._get_preferences()
        self._billing_controls = {}
        grid = self._QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)

        def combo(key, options):
            control = self._QComboBox()
            control.addItems(options)
            control.setCurrentText(str(prefs.get(key, options[0])))
            self._billing_controls[key] = control
            return control

        def check(key):
            control = self._QCheckBox()
            control.setChecked(bool(prefs.get(key, False)))
            self._billing_controls[key] = control
            return control

        cards = [
            ("Billing Engine", "Choose the invoice entry layout.", combo("billing_engine", ["Standard Billing", "Point of Sale"])),
            ("Default Document Type", "Default type for new sales documents. Only GST Invoice is currently supported.", combo("default_document_type", ["GST Invoice", "Bill of Supply", "Quotation", "Proforma Invoice"])),
            ("Default Item Search", "Choose the first field used when searching products.", combo("default_item_search", ["Item Name", "SKU", "Barcode", "Item Tag"])),
            ("Default Sale Linking", "Default account-linking preference for sales.", combo("default_sale_linking", ["Cash Account", "Bank Account", "UPI Account"])),
            ("Default Receipt Account", "Default account used when a receipt method is not explicitly selected.", combo("default_receipt_account", ["Cash Account", "Bank / UPI Account"])),
            ("Barcode Quick Billing", "Enable scanner-compatible barcode/SKU entry in the sales invoice window.", check("barcode_quick_billing")),
            ("Show Item Images", "Display product images in supported billing workflows.", check("show_item_images")),
            ("Sale Price Inclusive of Tax", "Treat entered sale prices as tax-inclusive and extract GST from the entered price.", check("sale_price_inclusive_tax")),
            ("Credit Limit Warning", "Warn when a customer's configured credit limit is crossed. Customer credit-limit enforcement is planned.", check("credit_limit_warning")),
            ("Show Last Purchase Price", "Show the most recent purchase cost in the sales item dialog.", check("show_last_purchase_price")),
            ("Show Last Five Sale Prices", "Show recent sales history for the selected item.", check("show_last_five_sale_prices")),
        ]
        for index, (label, description, control) in enumerate(cards):
            grid.addWidget(self._card(label, description, control), index // 2, index % 2)
        layout.addLayout(grid)
        note = QLabel("Enforced: POS entry layout, barcode/SKU quick scan, tax-inclusive pricing, price-history display, receipt-account defaults, decimal quantity, sale-price change, and invoice round-off. Item images and additional document types remain future work.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        save = QPushButton("Save Billing Settings")
        save.setObjectName("Primary")
        save.clicked.connect(self._save_billing)
        layout.addWidget(save, 0, Qt.AlignmentFlag.AlignRight)
        layout.addStretch(1)
        return page

    def _save_billing(self):
        from PySide6.QtWidgets import QMessageBox
        values = {}
        for key, control in self._billing_controls.items():
            if isinstance(control, self._QCheckBox):
                values[key] = control.isChecked()
            else:
                values[key] = control.currentText()
        try:
            current = self._get_preferences()
            current.update(values)
            self._save_preferences(current)
            QMessageBox.information(self, "Settings saved", "Billing preferences have been saved for the active business.")
        except Exception as error:
            QMessageBox.critical(self, "Could not save settings", str(error))


    def _printing_section(self):
        from PySide6.QtWidgets import QFormLayout, QComboBox, QSpinBox, QMessageBox
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        title = QLabel("Printing Settings")
        title.setStyleSheet("font-size: 17pt; font-weight: 700; color: #2864ad; background: transparent;")
        intro = QLabel("Configure the default page size and invoice copy count for this business.")
        intro.setObjectName("Muted")
        layout.addWidget(title); layout.addWidget(intro)
        prefs = self._get_preferences()
        form = QFormLayout()
        self._printing_page_size = QComboBox()
        self._printing_page_size.addItems(["A4", "A5", "72mm", "58mm"])
        self._printing_page_size.setCurrentText(str(prefs.get("print_page_size", "A4")))
        self._printing_copies = QSpinBox(); self._printing_copies.setRange(1, 5)
        self._printing_copies.setValue(int(prefs.get("print_invoice_copies", 1)))
        form.addRow("Default invoice page size", self._printing_page_size)
        form.addRow("Invoice copies", self._printing_copies)
        # Keep controls in a simple, accessible settings form.
        layout.addLayout(form)
        note = QLabel("Printer selection is still handled by the Windows print dialog. Advanced printer profiles, auto-cut and device-specific driver settings are not included yet.")
        note.setObjectName("Muted"); note.setWordWrap(True); layout.addWidget(note)
        save = QPushButton("Save Printing Settings"); save.setObjectName("Primary")
        def save_printing():
            try:
                current = self._get_preferences()
                current["print_page_size"] = self._printing_page_size.currentText()
                current["print_invoice_copies"] = self._printing_copies.value()
                self._save_preferences(current)
                QMessageBox.information(self, "Settings saved", "Printing preferences have been saved for the active business.")
            except Exception as error:
                QMessageBox.critical(self, "Could not save settings", str(error))
        save.clicked.connect(save_printing); layout.addWidget(save, 0, Qt.AlignmentFlag.AlignRight)
        layout.addStretch(1)
        return page

    def _company_section(self):
        from PySide6.QtWidgets import QVBoxLayout, QLabel, QPushButton, QWidget
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        title = QLabel("Company & Business Profile")
        title.setStyleSheet("font-size: 17pt; font-weight: 700; color: #2864ad; background: transparent;")
        layout.addWidget(title)
        profile = get_business()
        name = QLabel(profile.business_name if profile else "Business profile not configured")
        name.setStyleSheet("font-size: 15pt; font-weight: 700; background: transparent;")
        layout.addWidget(name)
        for caption, value in [
            ("Owner / Contact", profile.owner_name if profile else ""),
            ("Phone", profile.phone if profile else ""),
            ("Email", profile.email if profile else ""),
            ("Address", profile.address if profile else ""),
            ("GSTIN", profile.gstin if profile else ""),
            ("Currency", profile.currency if profile else "INR"),
        ]:
            label = QLabel(f"{caption}: {value or 'Not set'}")
            label.setObjectName("Muted")
            layout.addWidget(label)
        button = QPushButton("Edit Business Profile")
        button.setObjectName("Primary")
        button.clicked.connect(self.on_edit)
        layout.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)
        return page

    def _planned_section(self, name, hint):
        from PySide6.QtWidgets import QVBoxLayout, QLabel, QWidget, QFrame
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        title = QLabel(name)
        title.setStyleSheet("font-size: 17pt; font-weight: 700; color: #2864ad; background: transparent;")
        layout.addWidget(title)
        card = QFrame()
        card.setObjectName("Panel")
        box = QVBoxLayout(card)
        box.setContentsMargins(20, 20, 20, 20)
        heading = QLabel(f"{name} workspace")
        heading.setStyleSheet("font-size: 13pt; font-weight: 700; background: transparent;")
        desc = QLabel(hint)
        desc.setObjectName("Muted")
        desc.setWordWrap(True)
        status = QLabel("Planned for upcoming BizNest milestones")
        status.setStyleSheet("color: #2864ad; font-weight: 600; background: transparent;")
        box.addWidget(heading)
        box.addWidget(desc)
        box.addSpacing(8)
        box.addWidget(status)
        layout.addWidget(card)
        layout.addStretch(1)
        return page

    def _save_general(self):
        from PySide6.QtWidgets import QMessageBox
        values = {}
        for key, control in self._controls.items():
            if isinstance(control, self._QCheckBox):
                values[key] = control.isChecked()
            else:
                values[key] = control.currentText()
        try:
            self._save_preferences(values)
            QMessageBox.information(self, "Settings saved", "General preferences have been saved for the active business.")
        except Exception as error:
            QMessageBox.critical(self, "Could not save settings", str(error))

    def show_section(self, name):
        widget = self._section_widgets[name]
        self.content.setCurrentWidget(widget)
        for section, button in self.nav_buttons.items():
            button.setChecked(section == name)
            button.setProperty("active", section == name)
            button.style().unpolish(button)
            button.style().polish(button)
        self._current_section = name

    def refresh(self):
        current = self._current_section
        # Rebuild the company profile card so business switching/editing is reflected.
        old_company = self._section_widgets.get("Company")
        if old_company is not None:
            index = self.content.indexOf(old_company)
            self.content.removeWidget(old_company)
            old_company.deleteLater()
            new_company = self._company_section()
            self._section_widgets["Company"] = new_company
            self.content.insertWidget(index, new_company)
        old_general = self._section_widgets.get("General")
        if old_general is not None:
            index = self.content.indexOf(old_general)
            self.content.removeWidget(old_general)
            old_general.deleteLater()
            new_general = self._general_section()
            self._section_widgets["General"] = new_general
            self.content.insertWidget(index, new_general)
        old_billing = self._section_widgets.get("Billing")
        if old_billing is not None:
            index = self.content.indexOf(old_billing)
            self.content.removeWidget(old_billing)
            old_billing.deleteLater()
            new_billing = self._billing_section()
            self._section_widgets["Billing"] = new_billing
            self.content.insertWidget(index, new_billing)
        self.show_section(current if current in self._section_widgets else "General")

