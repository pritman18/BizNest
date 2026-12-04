
"""BizNest 2.4.0 — Modern Light UI Theme."""

from pathlib import Path

_ARROW_ICON_PATH = (
    Path(__file__).resolve().parent
    / "assets"
    / "chevron-down.svg"
).as_posix()

_UP_ARROW_ICON_PATH = (
    Path(__file__).resolve().parent
    / "assets"
    / "chevron-up.svg"
).as_posix()

APP_STYLE = r"""
/* Global */
* {
    font-family: 'Segoe UI';
    font-size: 10pt;
}

QWidget {
    background: #f5f7fb;
    color: #172033;
    selection-background-color: #dceafe;
    selection-color: #17345d;
}

QMainWindow, QDialog {
    background: #f5f7fb;
}

QLabel {
    background: transparent;
}

/* Sidebar and top bar */
QFrame#Sidebar {
    background: #17243b;
    border: none;
}

QFrame#TopBar {
    background: white;
    border: none;
    border-bottom: 1px solid #e5eaf2;
}

QLabel#Brand {
    color: white;
    font-size: 20pt;
    font-weight: 700;
    padding: 18px 16px 4px;
    background: transparent;
}

QLabel#BrandSub {
    color: #aebbd0;
    padding: 0 16px 18px;
    background: transparent;
}

QPushButton#NavButton {
    color: #d7dfed;
    background: transparent;
    border: none;
    text-align: left;
    padding: 11px 16px;
    margin: 2px 9px;
    border-radius: 8px;
}

QPushButton#NavButton:hover {
    background: #263955;
    color: white;
}

QPushButton#NavButton[active="true"],
QPushButton#NavButton:checked {
    background: #315d9a;
    color: white;
    font-weight: 600;
}

QLabel#PageTitle {
    font-size: 21pt;
    font-weight: 700;
    color: #172033;
    background: transparent;
}

QLabel#Muted {
    color: #6d7890;
    background: transparent;
}

/* Dashboard cards */
QFrame#Panel, QFrame#Metric {
    background: white;
    border: 1px solid #e4e9f1;
    border-radius: 12px;
}

QLabel#MetricValue {
    font-size: 23pt;
    font-weight: 700;
    color: #172033;
    background: transparent;
}

QLabel#MetricCaption {
    color: #69758c;
    background: transparent;
}

/* Buttons */
QPushButton {
    background: white;
    color: #26364f;
    border: 1px solid #d8e0ec;
    border-radius: 8px;
    padding: 9px 14px;
    min-height: 18px;
    font-weight: 500;
}

QPushButton:hover {
    background: #f1f6fd;
    border-color: #a9c4e8;
    color: #1e4f89;
}

QPushButton:pressed {
    background: #e6effb;
    border-color: #85a9d8;
}

QPushButton:disabled {
    background: #f0f2f6;
    color: #9aa4b4;
    border-color: #e4e8ef;
}

QPushButton#Primary {
    background: #2864ad;
    color: white;
    border: 1px solid #2864ad;
    border-radius: 8px;
    padding: 10px 17px;
    font-weight: 600;
}

QPushButton#Primary:hover {
    background: #1f5597;
    border-color: #1f5597;
    color: white;
}

QPushButton#Primary:pressed {
    background: #19477f;
}

QPushButton#Secondary {
    background: white;
    color: #26364f;
    border: 1px solid #d8dfeb;
    border-radius: 8px;
    padding: 9px 14px;
}

QPushButton#Secondary:hover {
    background: #f3f7fc;
    border-color: #b8c9df;
}

/* Text fields and input controls */
QLineEdit, QTextEdit, QPlainTextEdit,
QComboBox, QSpinBox, QDoubleSpinBox,
QDateEdit, QDateTimeEdit, QTimeEdit {
    background: white;
    color: #172033;
    border: 1px solid #d8dfeb;
    border-radius: 8px;
    padding: 8px 10px;
    selection-background-color: #d5e6fc;
    selection-color: #17345d;
}

QLineEdit:hover, QTextEdit:hover,
QPlainTextEdit:hover, QComboBox:hover,
QSpinBox:hover, QDoubleSpinBox:hover,
QDateEdit:hover, QDateTimeEdit:hover,
QTimeEdit:hover {
    border-color: #b7c9e0;
}

QLineEdit:focus, QTextEdit:focus,
QPlainTextEdit:focus, QComboBox:focus,
QSpinBox:focus, QDoubleSpinBox:focus,
QDateEdit:focus, QDateTimeEdit:focus,
QTimeEdit:focus {
    border: 1px solid #477fca;
    background: white;
}

QLineEdit:disabled, QTextEdit:disabled,
QPlainTextEdit:disabled, QComboBox:disabled {
    background: #f0f2f6;
    color: #929daf;
    border-color: #e3e8ef;
}

/* Dropdowns */
QComboBox {
    min-height: 20px;
    padding: 8px 36px 8px 10px;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 34px;
    border: none;
    border-left: 1px solid #edf0f5;
    border-top-right-radius: 8px;
    border-bottom-right-radius: 8px;
    background: transparent;
}

QComboBox::drop-down:hover {
    background: #edf4fd;
}

QComboBox::down-arrow {
    image: url("__BIZNEST_ARROW__");
    width: 12px;
    height: 12px;
}



QComboBox QAbstractItemView {
    background: white;
    color: #172033;
    border: 1px solid #dce3ee;
    border-radius: 8px;
    padding: 5px;
    outline: none;
    selection-background-color: #e8f1fd;
    selection-color: #173c6b;
}

QComboBox QAbstractItemView::item {
    min-height: 28px;
    padding: 6px 9px;
    border-radius: 5px;
}

QComboBox QAbstractItemView::item:hover {
    background: #f1f6fd;
}

QComboBox QAbstractItemView::item:selected {
    background: #e4effd;
    color: #173c6b;
}

/* Spin boxes */
/* Modern spin box controls */
QSpinBox, QDoubleSpinBox,
QDateEdit, QDateTimeEdit, QTimeEdit {
    padding-right: 25px;
}

QSpinBox::up-button, QDoubleSpinBox::up-button,
QDateEdit::up-button, QDateTimeEdit::up-button,
QTimeEdit::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 22px;
    border: none;
    border-left: 1px solid #edf0f5;
    border-top-right-radius: 7px;
    background: #fafbfd;
}

QSpinBox::down-button, QDoubleSpinBox::down-button,
QDateEdit::down-button, QDateTimeEdit::down-button,
QTimeEdit::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 22px;
    border: none;
    border-left: 1px solid #edf0f5;
    border-bottom-right-radius: 7px;
    background: #fafbfd;
}

QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QDateEdit::up-button:hover, QDateTimeEdit::up-button:hover,
QTimeEdit::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover,
QDateEdit::down-button:hover, QDateTimeEdit::down-button:hover,
QTimeEdit::down-button:hover {
    background: #edf4fd;
}

QSpinBox::up-arrow, QDoubleSpinBox::up-arrow,
QDateEdit::up-arrow, QDateTimeEdit::up-arrow,
QTimeEdit::up-arrow {
    image: url("__BIZNEST_UP_ARROW__");
    width: 9px;
    height: 9px;
}

QSpinBox::down-arrow, QDoubleSpinBox::down-arrow,
QDateEdit::down-arrow, QDateTimeEdit::down-arrow,
QTimeEdit::down-arrow {
    image: url("__BIZNEST_ARROW__");
    width: 9px;
    height: 9px;
}

QSpinBox::up-button, QDoubleSpinBox::up-button,
QDateEdit::up-button, QDateTimeEdit::up-button,
QTimeEdit::up-button, QSpinBox::down-button,
QDoubleSpinBox::down-button, QDateEdit::down-button,
QDateTimeEdit::down-button, QTimeEdit::down-button {
    width: 18px;
    border: none;
    background: #fafbfd;
}

/* Modern calendar dropdown for date fields */
QDateEdit {
    padding-right: 36px;
}

QDateEdit::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 34px;
    border: none;
    border-left: 1px solid #edf0f5;
    border-top-right-radius: 8px;
    border-bottom-right-radius: 8px;
    background: #fafbfd;
}

QDateEdit::drop-down:hover {
    background: #edf4fd;
}

QDateEdit::down-arrow {
    image: url("__BIZNEST_ARROW__");
    width: 12px;
    height: 12px;
}

/* Calendar popup */
QCalendarWidget {
    background: #ffffff;
    color: #20314a;
    border: 1px solid #dce4ef;
    border-radius: 10px;
    min-width: 280px;
    min-height: 235px;
}

QCalendarWidget QWidget#qt_calendar_navigationbar {
    background: #f1f5fb;
    border-bottom: 1px solid #e2e9f2;
}

QCalendarWidget QToolButton {
    color: #20314a;
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 6px;
    margin: 3px;
    font-weight: 600;
}

QCalendarWidget QToolButton:hover {
    background: #e2edfb;
}

QCalendarWidget QSpinBox {
    color: #20314a;
    background: #ffffff;
    border: 1px solid #dce4ef;
    border-radius: 6px;
    padding: 3px 6px;
}

QCalendarWidget QTableView {
    background: #ffffff;
    alternate-background-color: #f7f9fd;
    color: #26364d;
    gridline-color: #edf1f7;
    border: none;
    selection-background-color: #2d65a5;
    selection-color: #ffffff;
    outline: none;
    font-size: 10pt;
}

QCalendarWidget QTableView::item:selected {
    background: #2d65a5;
    color: #ffffff;
}

QCalendarWidget QTableView::item:hover {
    background: #e5effc;
    color: #1c4779;
}

QCalendarWidget QHeaderView::section {
    background: #f1f5fb;
    color: #687991;
    border: none;
    padding: 6px 3px;
    font-weight: 600;
}

QCalendarWidget QTableView::item:disabled {
    color: #c4ccd8;
}

/* Right-click context menus */
QMenu {
    background: white;
    color: #202c40;
    border: 1px solid #dfe5ee;
    border-radius: 9px;
    padding: 6px;
}

QMenu::item {
    background: transparent;
    padding: 8px 28px 8px 30px;
    margin: 2px 0;
    border-radius: 6px;
    min-height: 18px;
}

QMenu::item:selected {
    background: #edf4fd;
    color: #1e528f;
}

QMenu::item:disabled {
    color: #a1aaba;
}

QMenu::separator {
    height: 1px;
    background: #e9edf3;
    margin: 5px 8px;
}

QMenu::indicator {
    width: 14px;
    height: 14px;
    left: 8px;
}

/* Menu bar */
QMenuBar {
    background: white;
    color: #26364f;
    border: none;
}

QMenuBar::item {
    background: transparent;
    padding: 7px 10px;
    border-radius: 5px;
}

QMenuBar::item:selected {
    background: #edf4fd;
    color: #1e528f;
}

/* Tables */
QTableWidget, QTableView,
QTreeWidget, QTreeView {
    background: white;
    alternate-background-color: #f8faff;
    color: #202c40;
    border: 1px solid #e4e9f1;
    border-radius: 9px;
    gridline-color: #edf0f5;
    selection-background-color: #e3edfb;
    selection-color: #172033;
    outline: none;
}

QTableWidget::item, QTableView::item,
QTreeWidget::item, QTreeView::item {
    padding: 6px;
    border: none;
}

QTableWidget::item:hover,
QTableView::item:hover {
    background: #f3f7fd;
}

QHeaderView::section {
    background: #f2f5fa;
    color: #58657b;
    padding: 10px 9px;
    border: none;
    border-bottom: 1px solid #e4e9f1;
    font-weight: 600;
}

QTableCornerButton::section {
    background: #f2f5fa;
    border: none;
}

/* Tabs */
QTabWidget::pane {
    background: white;
    border: 1px solid #e4e9f1;
    border-radius: 8px;
    top: -1px;
}

QTabBar::tab {
    background: transparent;
    color: #66738a;
    padding: 9px 15px;
    margin-right: 3px;
    border: none;
    border-bottom: 2px solid transparent;
}

QTabBar::tab:hover {
    color: #285f9f;
    background: #f0f5fc;
}

QTabBar::tab:selected {
    color: #245b9b;
    font-weight: 600;
    border-bottom: 2px solid #3274bd;
}

/* Checkboxes and radio buttons */
QCheckBox, QRadioButton {
    background: transparent;
    color: #26364f;
    spacing: 8px;
}

QCheckBox::indicator, QRadioButton::indicator {
    width: 16px;
    height: 16px;
}

/* Group boxes */
QGroupBox {
    background: transparent;
    border: 1px solid #e2e8f1;
    border-radius: 9px;
    margin-top: 12px;
    padding: 12px 10px 10px;
    font-weight: 600;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
    color: #43516a;
    background: #f5f7fb;
}

/* Dialog buttons */
QDialogButtonBox QPushButton {
    min-width: 82px;
}

/* Scrollbars */
QScrollBar:vertical {
    background: transparent;
    width: 11px;
    margin: 3px 2px;
}

QScrollBar::handle:vertical {
    background: #cbd5e3;
    min-height: 28px;
    border-radius: 5px;
}

QScrollBar::handle:vertical:hover {
    background: #aebed2;
}

QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {
    height: 0;
    border: none;
}

QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical {
    background: transparent;
}

QScrollBar:horizontal {
    background: transparent;
    height: 11px;
    margin: 2px 3px;
}

QScrollBar::handle:horizontal {
    background: #cbd5e3;
    min-width: 28px;
    border-radius: 5px;
}

QScrollBar::handle:horizontal:hover {
    background: #aebed2;
}

/* Tooltips */
QToolTip {
    background: #17243b;
    color: white;
    border: 1px solid #263955;
    border-radius: 5px;
    padding: 6px 8px;
}

/* Progress bars */
QProgressBar {
    background: #e8edf5;
    color: #26364f;
    border: none;
    border-radius: 6px;
    text-align: center;
    min-height: 10px;
}

QProgressBar::chunk {
    background: #3274bd;
    border-radius: 6px;
}

/* Status bar */
QStatusBar {
    background: white;
    color: #66738a;
    border-top: 1px solid #e5eaf2;
}
""".replace(
    "__BIZNEST_ARROW__", _ARROW_ICON_PATH
).replace(
    "__BIZNEST_UP_ARROW__", _UP_ARROW_ICON_PATH
)
