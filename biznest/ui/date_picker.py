
"""BizNest 2.4.0 - Custom Modern Date Picker."""

from PySide6.QtCore import QPoint, QDate, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QDateEdit,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
)


CALENDAR_STYLE = """
QDialog#BizNestCalendar {
    background: #ffffff;
    border: 1px solid #dce4ef;
    border-radius: 13px;
}

QLabel#CalendarMonthLabel {
    color: #17243b;
    font-size: 13pt;
    font-weight: 700;
    background: transparent;
    padding: 5px;
}

QToolButton#CalendarNavigation {
    background: #f3f6fb;
    color: #30435e;
    border: 1px solid #e5eaf2;
    border-radius: 8px;
    min-width: 32px;
    max-width: 32px;
    min-height: 32px;
    max-height: 32px;
    font-size: 15pt;
    font-weight: 600;
    padding: 0px;
}

QToolButton#CalendarNavigation:hover {
    background: #e7f0fc;
    border-color: #b9cce6;
    color: #245b9b;
}

QLabel#CalendarWeekday {
    color: #7b8799;
    background: transparent;
    font-size: 9pt;
    font-weight: 600;
    padding: 5px 0px;
}

QPushButton#CalendarDay {
    background: transparent;
    color: #26364f;
    border: 1px solid transparent;
    border-radius: 8px;
    min-width: 36px;
    max-width: 36px;
    min-height: 34px;
    max-height: 34px;
    padding: 0px;
    font-weight: 500;
}

QPushButton#CalendarDay:hover {
    background: #eaf2fc;
    color: #1e528f;
    border-color: #d6e5f7;
}

QPushButton#CalendarDay[outsideMonth="true"] {
    color: #b6c0ce;
}

QPushButton#CalendarDay[today="true"] {
    border: 1px solid #8db2e3;
}

QPushButton#CalendarDay[selected="true"] {
    background: #2864ad;
    color: white;
    border: 1px solid #2864ad;
    font-weight: 700;
}

QPushButton#CalendarDay[selected="true"]:hover {
    background: #1f5597;
    color: white;
}

QPushButton#CalendarToday {
    background: #edf4fd;
    color: #245b9b;
    border: 1px solid #d5e4f7;
    border-radius: 8px;
    padding: 8px 15px;
    font-weight: 600;
}

QPushButton#CalendarToday:hover {
    background: #dfebfa;
}

QPushButton#CalendarCancel {
    background: white;
    color: #526078;
    border: 1px solid #dce3ed;
    border-radius: 8px;
    padding: 8px 15px;
}

QPushButton#CalendarCancel:hover {
    background: #f3f6fb;
    border-color: #b9c9dc;
}
"""


class BizNestCalendarPopup(QDialog):
    """Custom calendar popup with a modern BizNest interface."""

    def __init__(self, selected_date=None, parent=None):
        super().__init__(
            parent,
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
        )

        self.setObjectName("BizNestCalendar")
        self.setStyleSheet(CALENDAR_STYLE)
        self.setFixedWidth(326)

        if selected_date is None or not selected_date.isValid():
            selected_date = QDate.currentDate()

        self.selected_date = None
        self._selected_date = selected_date
        self._display_month = QDate(
            selected_date.year(), selected_date.month(), 1
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(9)

        # Month navigation
        navigation = QHBoxLayout()
        navigation.setSpacing(8)

        previous = QToolButton()
        previous.setObjectName("CalendarNavigation")
        previous.setText("‹")
        previous.setCursor(Qt.CursorShape.PointingHandCursor)
        previous.clicked.connect(lambda: self._change_month(-1))

        self.month_label = QLabel()
        self.month_label.setObjectName("CalendarMonthLabel")
        self.month_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        next_month = QToolButton()
        next_month.setObjectName("CalendarNavigation")
        next_month.setText("›")
        next_month.setCursor(Qt.CursorShape.PointingHandCursor)
        next_month.clicked.connect(lambda: self._change_month(1))

        navigation.addWidget(previous)
        navigation.addWidget(self.month_label, 1)
        navigation.addWidget(next_month)

        root.addLayout(navigation)

        # Weekday and date grid
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(3)
        self.grid.setVerticalSpacing(4)

        weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

        for column, day in enumerate(weekdays):
            label = QLabel(day)
            label.setObjectName("CalendarWeekday")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.grid.addWidget(label, 0, column)

        root.addLayout(self.grid)

        # Footer
        footer = QHBoxLayout()
        footer.addStretch(1)

        today = QPushButton("Today")
        today.setObjectName("CalendarToday")
        today.setCursor(Qt.CursorShape.PointingHandCursor)
        today.clicked.connect(
            lambda: self._choose_date(QDate.currentDate())
        )

        cancel = QPushButton("Cancel")
        cancel.setObjectName("CalendarCancel")
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.clicked.connect(self.reject)

        footer.addWidget(today)
        footer.addWidget(cancel)
        root.addLayout(footer)

        self._refresh_calendar()

    def _change_month(self, offset):
        self._display_month = self._display_month.addMonths(offset)
        self._refresh_calendar()

    def _refresh_calendar(self):
        self.month_label.setText(
            self._display_month.toString("MMMM yyyy")
        )

        # Remove the previous month's date buttons.
        while self.grid.count() > 7:
            item = self.grid.takeAt(7)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        first_day = QDate(
            self._display_month.year(),
            self._display_month.month(),
            1
        )

        start_date = first_day.addDays(
            -(first_day.dayOfWeek() - 1)
        )

        for index in range(42):
            current_date = start_date.addDays(index)
            row = 1 + index // 7
            column = index % 7

            button = QPushButton(str(current_date.day()))
            button.setObjectName("CalendarDay")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)

            button.setProperty(
                "outsideMonth",
                current_date.month() != self._display_month.month()
            )
            button.setProperty(
                "selected",
                current_date == self._selected_date
            )
            button.setProperty(
                "today",
                current_date == QDate.currentDate()
            )

            button.clicked.connect(
                lambda checked=False, date=current_date:
                self._choose_date(date)
            )

            self.grid.addWidget(button, row, column)

    def _choose_date(self, date):
        self.selected_date = date
        self.accept()


class BizNestDateEdit(QDateEdit):
    """QDateEdit with the custom BizNest calendar popup.

    Retains the standard QDateEdit date(), setDate() and
    dateChanged interfaces for existing BizNest forms.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setCalendarPopup(True)

    def _open_custom_calendar(self):
        popup = BizNestCalendarPopup(
            self.date(),
            self.window()
        )

        popup.adjustSize()

        # Position the popup below the date field.
        anchor = self.mapToGlobal(
            QPoint(0, self.height() + 5)
        )

        screen = QGuiApplication.screenAt(anchor)

        if screen is not None:
            available = screen.availableGeometry()

            x = min(
                max(anchor.x(), available.left()),
                available.right() - popup.width() + 1
            )

            y = anchor.y()

            if y + popup.height() > available.bottom():
                y = self.mapToGlobal(
                    QPoint(0, -popup.height() - 5)
                ).y()

            popup.move(x, y)
        else:
            popup.move(anchor)

        if popup.exec() == QDialog.DialogCode.Accepted:
            if popup.selected_date is not None:
                self.setDate(popup.selected_date)

    def mousePressEvent(self, event):
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.calendarPopup()
            and event.position().x() >= self.width() - 38
        ):
            self._open_custom_calendar()
            event.accept()
            return

        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        opens_calendar = (
            event.key() == Qt.Key.Key_F4
            or (
                event.key() == Qt.Key.Key_Down
                and event.modifiers() & Qt.KeyboardModifier.AltModifier
            )
        )

        if opens_calendar:
            self._open_custom_calendar()
            event.accept()
            return

        super().keyPressEvent(event)
