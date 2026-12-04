from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..services.business_service import get_business, list_businesses, switch_business
from ..config import APP_VERSION
from .inventory_page import InventoryPage
from .customers_suppliers_page import PartyPage
from .pages import DashboardPage, MODULES, ModulePage, SettingsPage
from .purchases_page import PurchasesPage
from .sales_page import SalesPage
from .accounts_page import AccountsPage
from .reports_page import ReportsPage
from .expenses_page import ExpensesPage
from .setup_dialog import SetupDialog


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"BizNest {APP_VERSION}")
        self.resize(1320, 840)

        central = QWidget()
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(238)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(0, 0, 0, 14)
        side.setSpacing(3)

        brand = QLabel("BizNest")
        brand.setObjectName("Brand")
        subtitle = QLabel("BUSINESS MANAGEMENT")
        subtitle.setObjectName("BrandSub")
        side.addWidget(brand)
        side.addWidget(subtitle)

        self.stack = QStackedWidget()
        self.pages = {}
        self.nav_buttons = {}
        self.add_page("Dashboard", DashboardPage(), side)
        for name, description in MODULES:
            if name == "Inventory":
                page = InventoryPage()
            elif name == "Settings":
                page = SettingsPage(self.edit_business)
            elif name == "Purchases":
                page = PurchasesPage()
            elif name == "Sales":
                page = SalesPage()
            elif name == "Accounts":
                page = AccountsPage()
            elif name == "Customers":
                page = PartyPage("customer")
            elif name == "Suppliers":
                page = PartyPage("supplier")
            elif name == "Reports":
                page = ReportsPage()
            elif name == "Expenses":
                page = ExpensesPage()
            else:
                page = ModulePage(name, description)
            self.add_page(name, page, side)

        side.addStretch(1)
        version = QLabel(f"BizNest {APP_VERSION}")
        version.setStyleSheet("color: #8292aa; padding: 12px 16px; background: transparent;")
        side.addWidget(version)

        outer.addWidget(sidebar)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        topbar = QFrame()
        topbar.setObjectName("TopBar")
        top_layout = QHBoxLayout(topbar)
        top_layout.setContentsMargins(22, 12, 22, 12)
        active_label = QLabel("BUSINESS WORKSPACE")
        active_label.setObjectName("Muted")
        self.business_combo = QComboBox()
        self.business_combo.setMinimumWidth(230)
        self.business_combo.setToolTip("Switch between independent business workspaces")
        self.business_combo.currentIndexChanged.connect(self.on_business_changed)
        add_business = QPushButton("+ Add business")
        add_business.setObjectName("Secondary")
        add_business.clicked.connect(self.add_business)
        top_layout.addWidget(active_label)
        top_layout.addWidget(self.business_combo)
        top_layout.addStretch(1)
        top_layout.addWidget(add_business)
        content_layout.addWidget(topbar)
        content_layout.addWidget(self.stack, 1)
        outer.addWidget(content, 1)
        self.setCentralWidget(central)
        self.populate_business_switcher()
        self.navigate("Dashboard")

    def populate_business_switcher(self):
        current_business = get_business()
        current_id = current_business.id if current_business else None
        self._updating_business_combo = True
        self.business_combo.clear()
        for item in list_businesses():
            self.business_combo.addItem(item["business_name"], item["id"])
        index = self.business_combo.findData(current_id)
        if index >= 0:
            self.business_combo.setCurrentIndex(index)
        self._updating_business_combo = False

    def on_business_changed(self, index):
        if getattr(self, "_updating_business_combo", False) or index < 0:
            return
        business_id = self.business_combo.itemData(index)
        if not business_id:
            return
        try:
            switch_business(int(business_id))
        except Exception as error:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(self, "Business switch failed", str(error))
            self.populate_business_switcher()
            return
        current_page = next(
            (name for name, (_, page) in self.pages.items() if page is self.stack.currentWidget()),
            "Dashboard",
        )
        if current_page == "Dashboard":
            self.refresh_dashboard()
        else:
            page = self.pages[current_page][1]
            if hasattr(page, "refresh"):
                page.refresh()

    def add_business(self):
        dialog = SetupDialog(self, {}, create_new=True)
        if dialog.exec() == SetupDialog.DialogCode.Accepted:
            self.populate_business_switcher()
            self.refresh_dashboard()
            self.navigate("Dashboard")

    def add_page(self, name, page, sidebar_layout):
        index = self.stack.addWidget(page)
        self.pages[name] = (index, page)
        prefix = "⌂  " if name == "Dashboard" else "•  "
        button = QPushButton(prefix + name)
        button.setObjectName("NavButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda checked=False, page_name=name: self.navigate(page_name))
        sidebar_layout.addWidget(button)
        self.nav_buttons[name] = button

    def navigate(self, name):
        page = self.pages[name][1]
        self.stack.setCurrentWidget(page)
        for page_name, button in self.nav_buttons.items():
            button.setProperty("active", page_name == name)
            button.style().unpolish(button)
            button.style().polish(button)
        if name == "Settings":
            page.refresh()
        elif name == "Inventory":
            page.refresh()
        elif name in {"Customers", "Suppliers", "Purchases", "Sales", "Accounts", "Reports", "Expenses"}:
            page.refresh()
        elif name == "Dashboard":
            self.refresh_dashboard()

    def refresh_dashboard(self):
        old_page = self.pages["Dashboard"][1]
        current_index = self.stack.indexOf(old_page)
        self.stack.removeWidget(old_page)
        old_page.deleteLater()
        new_page = DashboardPage()
        new_index = self.stack.insertWidget(max(current_index, 0), new_page)
        self.pages["Dashboard"] = (new_index, new_page)
        self.stack.setCurrentWidget(new_page)

    def edit_business(self):
        profile = get_business()
        values = {
            key: getattr(profile, key, "")
            for key in ["business_name", "owner_name", "phone", "email", "address", "gstin", "currency", "logo_path"]
        } if profile else {}
        dialog = SetupDialog(self, values)
        if dialog.exec() == SetupDialog.DialogCode.Accepted:
            self.refresh_dashboard()
            self.pages["Settings"][1].refresh()
            self.navigate("Settings")
