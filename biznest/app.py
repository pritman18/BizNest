import sys
from PySide6.QtWidgets import QApplication
from .config import APP_VERSION
from .database import initialize_database
from .services.business_service import get_business
from .ui.main_window import MainWindow
from .ui.setup_dialog import SetupDialog
from .ui.styles import APP_STYLE

def main():
    initialize_database()
    app = QApplication(sys.argv)
    app.setApplicationName("BizNest")
    app.setApplicationVersion(APP_VERSION)
    app.setStyleSheet(APP_STYLE)
    if get_business() is None or not (get_business().business_name or "").strip():
        dialog = SetupDialog()
        if dialog.exec() != dialog.DialogCode.Accepted:
            return 0
    window = MainWindow()
    window.show()
    return app.exec()
