from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QFormLayout, QLabel, QLineEdit, QTextEdit,
    QPushButton, QHBoxLayout, QMessageBox, QFileDialog
)
from ..services.business_service import (
    create_business, save_business, save_business_logo, remove_business_logo
)

class SetupDialog(QDialog):
    def __init__(self, parent=None, profile=None, create_new=False):
        super().__init__(parent)
        self.setWindowTitle("Set up your business")
        self.setMinimumWidth(500)
        profile = profile or {}
        self.create_new = bool(create_new)
        if self.create_new:
            self.setWindowTitle("Add a business")
        layout = QVBoxLayout(self)
        title = QLabel("Welcome to BizNest")
        title.setStyleSheet("font-size:22pt;font-weight:700;color:#172033;")
        subtitle = QLabel("Create an independent business workspace in this BizNest installation." if self.create_new else "Configure the business profile for this workspace.")
        subtitle.setObjectName("Muted")
        layout.addWidget(title)
        layout.addWidget(subtitle)
        form = QFormLayout()
        self.name = QLineEdit(profile.get("business_name", ""))
        self.owner = QLineEdit(profile.get("owner_name", ""))
        self.phone = QLineEdit(profile.get("phone", ""))
        self.email = QLineEdit(profile.get("email", ""))
        self.address = QTextEdit(profile.get("address", ""))
        self.address.setFixedHeight(76)
        self.gstin = QLineEdit(profile.get("gstin", ""))
        self.currency = QLineEdit(profile.get("currency", "INR"))
        self.currency.setMaxLength(8)
        self.logo_path = str(profile.get("logo_path", "") or "")
        self.logo_source = ""
        self.remove_logo = False
        logo_box = QHBoxLayout()
        self.logo_preview = QLabel("No business logo selected")
        self.logo_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.logo_preview.setFixedSize(112, 84)
        self.logo_preview.setStyleSheet("border: 1px dashed #b8c5d8; border-radius: 8px; color: #718096; background: #f8fafc;")
        if self.logo_path and Path(self.logo_path).is_file():
            self._show_logo(self.logo_path)
        self.logo_button = QPushButton("Choose logo…")
        self.logo_button.setObjectName("Secondary")
        self.logo_button.clicked.connect(self.choose_logo)
        self.remove_logo_button = QPushButton("Remove")
        self.remove_logo_button.setObjectName("Secondary")
        self.remove_logo_button.clicked.connect(self.clear_logo)
        logo_box.addWidget(self.logo_preview)
        logo_actions = QVBoxLayout()
        logo_actions.addWidget(self.logo_button)
        logo_actions.addWidget(self.remove_logo_button)
        logo_actions.addStretch(1)
        logo_box.addLayout(logo_actions)
        form.addRow("Business name *", self.name)
        form.addRow("Owner / contact person", self.owner)
        form.addRow("Phone", self.phone)
        form.addRow("Email", self.email)
        form.addRow("Address", self.address)
        form.addRow("GSTIN", self.gstin)
        form.addRow("Currency code", self.currency)
        form.addRow("Business logo", logo_box)
        layout.addLayout(form)
        buttons = QHBoxLayout()
        buttons.addStretch()
        save = QPushButton("Create business" if self.create_new else "Save business profile")
        save.setObjectName("Primary")
        save.clicked.connect(self.save)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def _show_logo(self, path):
        pixmap = QPixmap(path)
        if not pixmap.isNull():
            self.logo_preview.setPixmap(pixmap.scaled(104, 76, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def choose_logo(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose business logo", "",
            "Image files (*.png *.jpg *.jpeg);;All files (*.*)"
        )
        if path:
            pixmap = QPixmap(path)
            if pixmap.isNull():
                QMessageBox.warning(self, "Invalid image", "Choose a valid PNG, JPG, or JPEG image.")
                return
            self.logo_source = path
            self.remove_logo = False
            self._show_logo(path)

    def clear_logo(self):
        self.logo_source = ""
        self.logo_path = ""
        self.remove_logo = True
        self.logo_preview.clear()
        self.logo_preview.setText("No business logo selected")

    def save(self):
        if not self.name.text().strip():
            QMessageBox.warning(self, "Required field", "Please enter your business name.")
            self.name.setFocus()
            return
        values = {
            "business_name": self.name.text(),
            "owner_name": self.owner.text(),
            "phone": self.phone.text(),
            "email": self.email.text(),
            "address": self.address.toPlainText(),
            "gstin": self.gstin.text(),
            "currency": self.currency.text() or "INR",
        }
        try:
            if self.create_new:
                create_business(values)
            else:
                save_business(values)
            if self.logo_source:
                save_business_logo(self.logo_source)
            elif self.remove_logo:
                remove_business_logo()
        except Exception as error:
            QMessageBox.critical(self, "Could not save business", str(error))
            return
        self.accept()
