from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QComboBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    QTextEdit,
    QFrame,
    QMenu,
)

from ..services.inventory_service import (
    InventoryError,
    add_category,
    adjust_stock,
    delete_category,
    delete_product,
    inventory_summary,
    list_categories,
    list_products,
    list_stock_movements,
    rename_category,
    save_product,
)


class ProductDialog(QDialog):
    def __init__(self, parent=None, product=None):
        super().__init__(parent)
        self.product = product or {}
        self.is_new = product is None
        self.setWindowTitle("Add product" if self.is_new else "Edit product")
        self.setMinimumWidth(510)

        root = QVBoxLayout(self)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.sku = QLineEdit(self.product.get("sku", ""))
        self.sku.setPlaceholderText("e.g. PRD-0001")
        self.name = QLineEdit(self.product.get("name", ""))
        self.name.setPlaceholderText("Enter product name")

        self.category = QComboBox()
        self.category.addItem("Uncategorized", None)
        for category in list_categories():
            self.category.addItem(category["name"], category["id"])
        category_index = self.category.findData(self.product.get("category_id"))
        if category_index >= 0:
            self.category.setCurrentIndex(category_index)

        self.unit = QComboBox()
        self.unit.addItems(["pcs", "Nos", "kg", "g", "ltr", "ml", "m", "box", "set", "pair"])
        self.unit.setCurrentText(self.product.get("unit", "pcs"))

        self.purchase_price = self._number_spin(self.product.get("purchase_price", 0), 4, "₹ ")
        self.selling_price = self._number_spin(self.product.get("selling_price", 0), 2, "₹ ")
        self.low_stock = self._number_spin(self.product.get("low_stock_level", 0), 3)
        self.opening_stock = self._number_spin(0, 3)
        self.opening_stock.setToolTip("Opening stock is recorded in stock history when the product is first created.")
        self.barcode = QLineEdit(self.product.get("barcode", ""))
        self.description = QTextEdit(self.product.get("description", ""))
        self.description.setFixedHeight(72)

        rows = [
            ("SKU *", self.sku),
            ("Product name *", self.name),
            ("Category", self.category),
            ("Unit", self.unit),
            ("Purchase price", self.purchase_price),
            ("Selling price", self.selling_price),
            ("Low-stock alert at", self.low_stock),
        ]
        if self.is_new:
            rows.append(("Opening stock", self.opening_stock))
        rows.extend([("Barcode", self.barcode), ("Description", self.description)])
        for label, widget in rows:
            form.addRow(label, widget)
        root.addLayout(form)

        note = QLabel("Stock quantities are changed through stock adjustments so every change is recorded.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        root.addWidget(note)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("Secondary")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save product")
        save.setObjectName("Primary")
        save.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        root.addLayout(buttons)

    @staticmethod
    def _number_spin(value, decimals, prefix=""):
        widget = QDoubleSpinBox()
        widget.setRange(0, 999999999)
        widget.setDecimals(decimals)
        widget.setValue(float(value or 0))
        widget.setPrefix(prefix)
        widget.setGroupSeparatorShown(True)
        return widget

    def values(self):
        return {
            "sku": self.sku.text(),
            "name": self.name.text(),
            "category_id": self.category.currentData(),
            "unit": self.unit.currentText(),
            "purchase_price": self.purchase_price.value(),
            "selling_price": self.selling_price.value(),
            "low_stock_level": self.low_stock.value(),
            "opening_stock": self.opening_stock.value() if self.is_new else 0,
            "barcode": self.barcode.text(),
            "description": self.description.toPlainText(),
        }


class CategoryDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Product categories")
        self.setMinimumSize(440, 390)
        root = QVBoxLayout(self)
        root.addWidget(QLabel("Organize products into categories."))
        self.table = QTableWidget(0, 1)
        self.table.setHorizontalHeaderLabels(["Category name"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        root.addWidget(self.table, 1)
        buttons = QHBoxLayout()
        for caption, callback, style in [
            ("Add", self.add, "Primary"),
            ("Rename", self.rename, "Secondary"),
            ("Delete", self.remove, "Secondary"),
        ]:
            button = QPushButton(caption)
            button.setObjectName(style)
            button.clicked.connect(callback)
            buttons.addWidget(button)
        close = QPushButton("Close")
        close.setObjectName("Secondary")
        close.clicked.connect(self.accept)
        buttons.addStretch(1)
        buttons.addWidget(close)
        root.addLayout(buttons)
        self.refresh()

    def refresh(self):
        categories = list_categories()
        self.table.setRowCount(len(categories))
        for row, category in enumerate(categories):
            item = QTableWidgetItem(category["name"])
            item.setData(Qt.ItemDataRole.UserRole, category["id"])
            self.table.setItem(row, 0, item)

    def selected_category_id(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        return self.table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole)

    def add(self):
        name, accepted = QInputDialog.getText(self, "Add category", "Category name:")
        if accepted:
            try:
                add_category(name)
                self.refresh()
            except InventoryError as error:
                QMessageBox.warning(self, "Category", str(error))

    def rename(self):
        category_id = self.selected_category_id()
        if category_id is None:
            QMessageBox.information(self, "Select category", "Select a category first.")
            return
        current = self.table.item(self.table.currentRow(), 0).text()
        name, accepted = QInputDialog.getText(self, "Rename category", "New category name:", text=current)
        if accepted:
            try:
                rename_category(category_id, name)
                self.refresh()
            except InventoryError as error:
                QMessageBox.warning(self, "Category", str(error))

    def remove(self):
        category_id = self.selected_category_id()
        if category_id is None:
            QMessageBox.information(self, "Select category", "Select a category first.")
            return
        answer = QMessageBox.question(
            self,
            "Delete category",
            "Delete this category? Its products will be retained as Uncategorized.",
        )
        if answer == QMessageBox.StandardButton.Yes:
            delete_category(category_id)
            self.refresh()


class StockHistoryDialog(QDialog):
    def __init__(self, parent=None, product_id=None):
        super().__init__(parent)
        self.setWindowTitle("Stock movement history")
        self.resize(1050, 540)
        self.setMinimumSize(900, 480)
        root = QVBoxLayout(self)
        subtitle = QLabel("A record of opening stock, stock received and stock issued.")
        subtitle.setObjectName("Muted")
        root.addWidget(subtitle)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            ["Date", "SKU", "Product", "Type", "Quantity", "Before", "After", "Note"]
        )
        header = self.table.horizontalHeader()

        for column in range(7):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.Fixed
            )

        header.setSectionResizeMode(
            7, QHeaderView.ResizeMode.Stretch
        )

        column_widths = {
            0: 145,  # Date
            1: 100,  # SKU
            2: 150,  # Product
            3: 120,  # Type
            4: 85,   # Quantity
            5: 85,   # Before
            6: 85,   # After
        }

        for column, width in column_widths.items():
            self.table.setColumnWidth(column, width)

        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.table.setAlternatingRowColors(True)
        root.addWidget(self.table, 1)

        close = QPushButton("Close")
        close.setObjectName("Secondary")
        close.clicked.connect(self.accept)
        root.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)

        movements = list_stock_movements(product_id=product_id)
        self.table.setRowCount(len(movements))
        for row, movement in enumerate(movements):
            date_text = movement["date"].strftime("%d %b %Y %H:%M") if movement["date"] else ""
            values = [
                date_text,
                movement["sku"],
                movement["product"],
                movement["type"],
                self._qty(movement["quantity"]),
                self._qty(movement["before"]),
                self._qty(movement["after"]),
                movement["note"],
            ]
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(str(value)))
        self.table.resizeRowsToContents()

    @staticmethod
    def _qty(value):
        return f"{float(value or 0):,.3f}".rstrip("0").rstrip(".")


class StockAdjustmentDialog(QDialog):
    """Show product context and a live projected stock balance."""

    def __init__(self, parent=None, product=None, direction="IN"):
        super().__init__(parent)
        self.product = product or {}
        self.direction = direction
        self.current_stock = float(self.product.get("stock_qty") or 0)
        self.unit = self.product.get("unit", "pcs")
        self.setWindowTitle("Stock in" if direction == "IN" else "Stock out")
        self.setMinimumWidth(440)

        root = QVBoxLayout(self)

        product_title = QLabel(self.product.get("name", "Selected product"))
        product_title.setStyleSheet(
            "font-size: 15pt; font-weight: 700; background: transparent;"
        )
        sku = QLabel(f"SKU: {self.product.get('sku', '—')}")
        sku.setObjectName("Muted")
        root.addWidget(product_title)
        root.addWidget(sku)

        details = QFrame()
        details.setObjectName("Panel")
        details_layout = QFormLayout(details)
        self.current_value = QLabel(self._format_quantity(self.current_stock))
        self.current_value.setStyleSheet("font-weight: 650; background: transparent;")
        self.projected_value = QLabel()
        self.projected_value.setStyleSheet(
            "font-size: 13pt; font-weight: 700; background: transparent;"
        )
        details_layout.addRow("Current available stock", self.current_value)
        details_layout.addRow("Stock after adjustment", self.projected_value)
        root.addWidget(details)

        form = QFormLayout()
        self.quantity_input = QDoubleSpinBox()
        self.quantity_input.setRange(0.001, 999999999)
        self.quantity_input.setDecimals(3)
        self.quantity_input.setValue(1.0)
        self.quantity_input.setGroupSeparatorShown(True)
        self.quantity_input.setSuffix(f" {self.unit}")
        self.note_input = QLineEdit()
        self.note_input.setPlaceholderText("Optional reason or reference")
        form.addRow("Quantity", self.quantity_input)
        form.addRow("Reason / reference", self.note_input)
        root.addLayout(form)

        self.warning_label = QLabel()
        self.warning_label.setWordWrap(True)
        self.warning_label.setStyleSheet(
            "color: #b54708; background: transparent; font-weight: 600;"
        )
        root.addWidget(self.warning_label)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(
            "Record stock in" if direction == "IN" else "Record stock out"
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

        self.quantity_input.valueChanged.connect(self._update_preview)
        self._update_preview()

    @staticmethod
    def _format_quantity(value):
        return f"{value:,.3f}".rstrip("0").rstrip(".")

    def _update_preview(self, *_):
        quantity = self.quantity_input.value()
        if self.direction == "IN":
            projected = self.current_stock + quantity
            self.warning_label.setText("")
            self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(True)
            self.projected_value.setStyleSheet(
                "font-size: 13pt; font-weight: 700; color: #067647; background: transparent;"
            )
            self.projected_value.setText(
                f"{self._format_quantity(projected)} {self.unit}"
            )
        else:
            projected = self.current_stock - quantity
            if projected < 0:
                self.warning_label.setText(
                    "Insufficient stock. Reduce the quantity to continue."
                )
                self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
                self.projected_value.setStyleSheet(
                    "font-size: 13pt; font-weight: 700; color: #b42318; background: transparent;"
                )
                self.projected_value.setText("Not enough stock")
            else:
                self.warning_label.setText("")
                self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(True)
                self.projected_value.setStyleSheet(
                    "font-size: 13pt; font-weight: 700; color: #067647; background: transparent;"
                )
                self.projected_value.setText(
                    f"{self._format_quantity(projected)} {self.unit}"
                )

    def values(self):
        return self.quantity_input.value(), self.note_input.text()


class InventoryPage(QWidget):
    def __init__(self):
        super().__init__()
        self.selected_product_id = None
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)

        title = QLabel("Inventory")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        subtitle = QLabel("Manage your product catalogue, pricing, categories and stock movements.")
        subtitle.setObjectName("Muted")
        root.addWidget(subtitle)

        metrics = QHBoxLayout()
        self.total_value = QLabel("0")
        self.low_value = QLabel("0")
        self.stock_value = QLabel("₹ 0.00")
        for caption, value_label in [
            ("Total products", self.total_value),
            ("Low-stock products", self.low_value),
            ("Stock valuation · cost", self.stock_value),
        ]:
            card = QFrame()
            card.setObjectName("Metric")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(16, 12, 16, 12)
            value_label.setObjectName("MetricValue")
            caption_label = QLabel(caption)
            caption_label.setObjectName("MetricCaption")
            card_layout.addWidget(value_label)
            card_layout.addWidget(caption_label)
            metrics.addWidget(card)
        root.addLayout(metrics)

        toolbar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by product name, SKU or barcode…")
        self.search.textChanged.connect(self.refresh)
        toolbar.addWidget(self.search, 1)

        actions = [
            ("Add product", self.add_product, "Primary"),
            ("Categories", self.manage_categories, "Secondary"),
            ("Stock in", lambda: self.adjust_stock("IN"), "Secondary"),
            ("Stock out", lambda: self.adjust_stock("OUT"), "Secondary"),
            ("History", self.show_history, "Secondary"),
            ("Edit", self.edit_product, "Secondary"),
            ("Delete", self.delete_selected, "Secondary"),
        ]
        for caption, callback, object_name in actions:
            button = QPushButton(caption)
            button.setObjectName(object_name)
            button.clicked.connect(callback)
            toolbar.addWidget(button)
        root.addLayout(toolbar)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            ["SKU", "Product", "Category", "Unit", "Purchase price", "Selling price", "Stock", "Status"]
        )
        header = self.table.horizontalHeader()
        header.setMinimumSectionSize(82)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(7, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(4, 142)
        self.table.setColumnWidth(5, 132)
        self.table.setColumnWidth(6, 88)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.currentCellChanged.connect(lambda *_: self._selection_changed())
        self.table.cellClicked.connect(lambda *_: self._selection_changed())
        self.table.doubleClicked.connect(lambda *_: self.edit_product())
        # Enable the product right-click context menu.
        self.table.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu
        )
        self.table.customContextMenuRequested.connect(
            self._show_product_context_menu
        )
        root.addWidget(self.table, 1)

        self.refresh()

    def _show_product_context_menu(self, position):
        """Show actions for the product row under the right-click cursor."""
        item = self.table.itemAt(position)
        if item is None:
            return

        # Select the row under the cursor before executing an action.
        row = item.row()
        self.table.setCurrentCell(row, item.column())
        self.table.selectRow(row)
        self._selection_changed()

        menu = QMenu(self)

        edit_action = menu.addAction("Edit product")
        menu.addSeparator()

        stock_in_action = menu.addAction("Stock in")
        stock_out_action = menu.addAction("Stock out")
        history_action = menu.addAction("Stock movement history")

        menu.addSeparator()
        delete_action = menu.addAction("Delete product")

        chosen_action = menu.exec(
            self.table.viewport().mapToGlobal(position)
        )

        if chosen_action is edit_action:
            self.edit_product()
        elif chosen_action is stock_in_action:
            self.adjust_stock("IN")
        elif chosen_action is stock_out_action:
            self.adjust_stock("OUT")
        elif chosen_action is history_action:
            self.show_history()
        elif chosen_action is delete_action:
            self.delete_selected()

    
    def _get_selected_product_id(self):
        """Read the product ID from the table's live selection.

        The cached ``selected_product_id`` can become stale while Qt is
        updating selection signals. Action handlers therefore query the
        selection model directly when the user clicks an action button.
        """
        if not hasattr(self, "table"):
            return None

        selection_model = self.table.selectionModel()
        row = None
        if selection_model is not None:
            selected_rows = selection_model.selectedRows(0)
            if selected_rows:
                row = selected_rows[0].row()
            elif selection_model.hasSelection():
                selected_indexes = selection_model.selectedIndexes()
                if selected_indexes:
                    row = selected_indexes[0].row()

        # QTableWidget can report the current cell before selectedRows() is
        # refreshed. Use it only if that row actually has selected items.
        if row is None:
            current_row = self.table.currentRow()
            if current_row >= 0 and self.table.selectedItems():
                row = current_row

        if row is None or row < 0:
            return None

        sku_item = self.table.item(row, 0)
        if sku_item is None:
            return None
        return sku_item.data(Qt.ItemDataRole.UserRole)

    def _selection_changed(self, *_):
        # Kept in sync for compatibility; actions use the live table selection.
        self.selected_product_id = self._get_selected_product_id()

    @staticmethod
    def _quantity(value):
        return f"{float(value or 0):,.3f}".rstrip("0").rstrip(".")

    def refresh(self, *_):
        if not hasattr(self, "table"):
            return

        # Block selection callbacks while rows are being rebuilt. Otherwise Qt
        # can emit selection changes against a half-populated table.
        self.table.blockSignals(True)
        try:
            self.table.clearSelection()
            self.table.setCurrentCell(-1, -1)
            products = list_products(self.search.text())
            self.table.setRowCount(len(products))
            for row, product in enumerate(products):
                quantity = float(product["stock_qty"] or 0)
                threshold = float(product["low_stock_level"] or 0)
                if quantity <= 0:
                    status = "Out of stock"
                elif threshold > 0 and quantity <= threshold:
                    status = "Low stock"
                else:
                    status = "In stock"
                values = [
                    product["sku"],
                    product["name"],
                    product["category"],
                    product["unit"],
                    f'₹ {float(product["purchase_price"] or 0):,.4f}',
                    f'₹ {float(product["selling_price"] or 0):,.2f}',
                    self._quantity(product["stock_qty"]),
                    status,
                ]
                for column, value in enumerate(values):
                    item = QTableWidgetItem(str(value))
                    if column == 0:
                        item.setData(Qt.ItemDataRole.UserRole, product["id"])
                    if column in (4, 5, 6):
                        item.setTextAlignment(
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                        )
                    self.table.setItem(row, column, item)
            self.table.resizeRowsToContents()
        finally:
            self.table.blockSignals(False)

        self.selected_product_id = None
        total, low_stock, valuation = inventory_summary()
        self.total_value.setText(str(total))
        self.low_value.setText(str(low_stock))
        self.stock_value.setText(f"₹ {float(valuation):,.2f}")

    def add_product(self):
        dialog = ProductDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                save_product(dialog.values())
                self.refresh()
            except InventoryError as error:
                QMessageBox.warning(self, "Could not save product", str(error))

    def edit_product(self):
        product_id = self._require_selection()
        if product_id is None:
            return

        product = next(
            (item for item in list_products() if item["id"] == product_id), None
        )
        if product is None:
            QMessageBox.warning(
                self, "Product unavailable",
                "That product could not be found. Refresh and try again."
            )
            self.refresh()
            return

        dialog = ProductDialog(self, product)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                save_product(dialog.values(), product_id)
                self.refresh()
            except InventoryError as error:
                QMessageBox.warning(self, "Could not update product", str(error))

    def manage_categories(self):
        CategoryDialog(self).exec()
        self.refresh()

    def _require_selection(self):
        """Return the product ID selected at the moment an action is invoked."""
        product_id = self._get_selected_product_id()
        self.selected_product_id = product_id
        if product_id is None:
            QMessageBox.information(
                self, "Select a product", "Select a product row first."
            )
            return None
        return product_id

    def adjust_stock(self, direction):
        product_id = self._require_selection()
        if product_id is None:
            return

        selected = next(
            (p for p in list_products() if p["id"] == product_id), None
        )
        if selected is None:
            QMessageBox.warning(
                self, "Product unavailable",
                "That product could not be found. Refresh and try again."
            )
            self.refresh()
            return

        dialog = StockAdjustmentDialog(self, selected, direction)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        quantity, note = dialog.values()
        try:
            # Keep the ID captured before the dialog is shown so an adjustment
            # can never drift to a different product if the table is refreshed.
            adjust_stock(product_id, quantity, direction, note)
            self.refresh()
        except InventoryError as error:
            QMessageBox.warning(
                self, "Stock in" if direction == "IN" else "Stock out", str(error)
            )

    def show_history(self):
        product_id = self._require_selection()
        if product_id is None:
            return
        StockHistoryDialog(self, product_id).exec()

    def delete_selected(self):
        product_id = self._require_selection()
        if product_id is None:
            return

        answer = QMessageBox.question(
            self,
            "Delete product",
            "Delete this product? Products with stock movement history are protected and cannot be deleted.",
        )
        if answer == QMessageBox.StandardButton.Yes:
            try:
                delete_product(product_id)
                self.refresh()
            except InventoryError as error:
                QMessageBox.warning(self, "Cannot delete product", str(error))
