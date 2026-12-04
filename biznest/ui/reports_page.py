from __future__ import annotations

import csv
import html
from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget, QHeaderView,
)

from ..services.reporting_service import REPORTS, generate_report
from .date_picker import BizNestDateEdit
from ..services.business_service import get_business


class ReportsPage(QWidget):
    def __init__(self):
        super().__init__()
        self.current_report = None
        self.report_data = None
        self._filters_dirty = False
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)

        title = QLabel("Reports")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        subtitle = QLabel("Explore business performance, transactions, inventory and financial statements.")
        subtitle.setObjectName("Muted")
        root.addWidget(subtitle)

        filters = QFrame()
        filters.setObjectName("Panel")
        bar = QHBoxLayout(filters)
        bar.setContentsMargins(14, 12, 14, 12)
        bar.setSpacing(9)
        report_label = QLabel("Report")
        self.report_combo = QComboBox()
        self.report_combo.setMinimumWidth(220)
        for label, key in REPORTS:
            self.report_combo.addItem(label, key)
        self.report_combo.currentIndexChanged.connect(self._on_report_changed)
        self.start_date = BizNestDateEdit()
        self.start_date.setCalendarPopup(True)
        self.start_date.setDisplayFormat("dd MMM yyyy")
        self.start_date.setDate(QDate(date.today().year, date.today().month, 1))
        self.end_date = BizNestDateEdit()
        self.end_date.setCalendarPopup(True)
        self.end_date.setDisplayFormat("dd MMM yyyy")
        self.end_date.setDate(QDate.currentDate())
        self.start_date.dateChanged.connect(self._mark_filters_dirty)
        self.end_date.dateChanged.connect(self._mark_filters_dirty)
        self.run_button = QPushButton("Run report")
        self.run_button.setObjectName("Primary")
        self.run_button.clicked.connect(self.refresh)
        bar.addWidget(report_label)
        bar.addWidget(self.report_combo)
        bar.addSpacing(8)
        self.from_label = QLabel("From")
        self.to_label = QLabel("To")
        bar.addWidget(self.from_label)
        bar.addWidget(self.start_date)
        bar.addWidget(self.to_label)
        bar.addWidget(self.end_date)
        bar.addStretch(1)
        bar.addWidget(self.run_button)
        root.addWidget(filters)

        self.summary_frame = QFrame()
        self.summary_frame.setObjectName("Panel")
        self.summary_layout = QHBoxLayout(self.summary_frame)
        self.summary_layout.setContentsMargins(14, 10, 14, 10)
        self.summary_layout.setSpacing(10)
        root.addWidget(self.summary_frame)

        self.note_label = QLabel("")
        self.note_label.setObjectName("Muted")
        self.note_label.setWordWrap(True)
        root.addWidget(self.note_label)

        table_frame = QFrame()
        table_frame.setObjectName("Panel")
        table_layout = QVBoxLayout(table_frame)
        table_layout.setContentsMargins(10, 10, 10, 10)
        self.table = QTableWidget()
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        table_layout.addWidget(self.table)
        root.addWidget(table_frame, 1)

        actions = QHBoxLayout()
        self.row_count_label = QLabel("0 rows")
        self.row_count_label.setObjectName("Muted")
        actions.addWidget(self.row_count_label)
        actions.addStretch(1)
        csv_button = QPushButton("Export CSV")
        csv_button.clicked.connect(self.export_csv)
        excel_button = QPushButton("Export Excel")
        excel_button.clicked.connect(self.export_excel)
        pdf_button = QPushButton("Export PDF")
        pdf_button.clicked.connect(self.export_pdf)
        actions.addWidget(csv_button)
        actions.addWidget(excel_button)
        actions.addWidget(pdf_button)
        root.addLayout(actions)

    def _on_report_changed(self, _index=None):
        key = self.report_combo.currentData()
        date_filter_disabled = key in {"stock_valuation", "customer_balances", "supplier_balances"}
        as_of_report = key in {"balance_sheet", "trial_balance"}
        self.start_date.setEnabled(not date_filter_disabled and not as_of_report)
        self.end_date.setEnabled(not date_filter_disabled)
        self.from_label.setEnabled(not date_filter_disabled and not as_of_report)
        self.to_label.setEnabled(not date_filter_disabled)
        self.to_label.setText("As of" if as_of_report else "To")
        self._mark_filters_dirty()

    def _mark_filters_dirty(self, *_args):
        self._filters_dirty = True
        if self.report_data is not None:
            self.note_label.setText(
                "Report settings changed. Click Run report to apply the selected report and date range."
            )

    def refresh(self):
        key = self.report_combo.currentData()
        if not key:
            return
        start = self.start_date.date().toPython()
        end = self.end_date.date().toPython()
        if start > end and key not in {"stock_valuation", "customer_balances", "supplier_balances"}:
            QMessageBox.warning(self, "Invalid date range", "The start date cannot be later than the end date.")
            return
        try:
            self.report_data = generate_report(key, start, end)
            self.current_report = key
            self._filters_dirty = False
            self._render_report()
        except Exception as error:
            QMessageBox.critical(self, "Could not generate report", str(error))

    def _render_report(self):
        data = self.report_data
        while self.summary_layout.count():
            item = self.summary_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        summary = data.get("summary", [])
        for label, value in summary:
            card = QFrame()
            card.setObjectName("Metric")
            box = QVBoxLayout(card)
            box.setContentsMargins(12, 8, 12, 8)
            value_label = QLabel(self._display(value))
            value_label.setObjectName("MetricValue")
            value_label.setStyleSheet("font-size: 14pt;")
            caption = QLabel(str(label))
            caption.setObjectName("MetricCaption")
            box.addWidget(value_label)
            box.addWidget(caption)
            self.summary_layout.addWidget(card, 1)
        self.note_label.setText(data.get("note", ""))
        columns, rows = data["columns"], data["rows"]
        self.table.clear()
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels([str(x) for x in columns])
        self.table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            for col_index, value in enumerate(row):
                item = QTableWidgetItem(self._display(value))
                if isinstance(value, (int, float)) or hasattr(value, "as_tuple"):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row_index, col_index, item)
        self.table.resizeColumnsToContents()
        self.row_count_label.setText(f"{len(rows)} rows · {data['title']}")

    @staticmethod
    def _display(value):
        if value is None:
            return ""
        if hasattr(value, "strftime"):
            return value.strftime("%d %b %Y %H:%M" if getattr(value, "hour", 0) else "%d %b %Y")
        if hasattr(value, "as_tuple"):
            return f"{value:,.2f}"
        return str(value)

    def _export_rows(self):
        if self._filters_dirty:
            QMessageBox.information(
                self, "Run report first",
                "The report selection or date range has changed. Click Run report before exporting."
            )
            return None
        if not self.report_data:
            self.refresh()
        return self.report_data

    def export_csv(self):
        data = self._export_rows()
        if not data:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export report as CSV", f"{data['title'].lower().replace(' ', '_')}.csv", "CSV files (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle)
                writer.writerow([data["title"]])
                writer.writerow(data["columns"])
                for row in data["rows"]:
                    writer.writerow([self._display(x) for x in row])
                writer.writerow([])
                for label, value in data.get("summary", []):
                    writer.writerow([label, self._display(value)])
            QMessageBox.information(self, "Export complete", f"CSV report saved to:\n{path}")
        except Exception as error:
            QMessageBox.critical(self, "Export failed", str(error))

    def export_excel(self):
        data = self._export_rows()
        if not data:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export report as Excel", f"{data['title'].lower().replace(' ', '_')}.xlsx", "Excel workbook (*.xlsx)")
        if not path:
            return
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment
            from openpyxl.utils import get_column_letter
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Report"
            profile = get_business()
            sheet.append([profile.business_name if profile else "BizNest"])
            sheet.append([data["title"]])
            if profile and profile.logo_path and Path(profile.logo_path).is_file():
                from openpyxl.drawing.image import Image as ExcelImage
                logo = ExcelImage(profile.logo_path)
                scale = min(140 / max(logo.width, 1), 85 / max(logo.height, 1))
                logo.width = max(1, int(logo.width * scale))
                logo.height = max(1, int(logo.height * scale))
                sheet.add_image(logo, "D1")
            sheet.append([])
            sheet.append(data["columns"])
            for row in data["rows"]:
                sheet.append([self._excel_value(value) for value in row])
            sheet.append([])
            for label, value in data.get("summary", []):
                sheet.append([label, self._excel_value(value)])
            for cell in sheet[4]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="315D9A")
            for column in sheet.columns:
                letter = get_column_letter(column[0].column)
                max_len = max((len(str(c.value or "")) for c in column), default=10)
                sheet.column_dimensions[letter].width = min(max(max_len + 2, 12), 36)
            sheet.freeze_panes = "A5"
            sheet.auto_filter.ref = f"A4:{get_column_letter(len(data['columns']))}{4 + len(data['rows'])}"
            workbook.save(path)
            QMessageBox.information(self, "Export complete", f"Excel report saved to:\n{path}")
        except Exception as error:
            QMessageBox.critical(self, "Export failed", str(error))

    @staticmethod
    def _excel_value(value):
        if hasattr(value, "as_tuple"):
            return float(value)
        if hasattr(value, "isoformat"):
            return value.isoformat(sep=" ") if hasattr(value, "hour") else value.isoformat()
        return value

    def export_pdf(self):
        data = self._export_rows()
        if not data:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export report as PDF", f"{data['title'].lower().replace(' ', '_')}.pdf", "PDF files (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        try:
            profile = get_business()
            business_name = html.escape(profile.business_name if profile else "BizNest")
            logo_html = ""
            if profile and profile.logo_path and Path(profile.logo_path).is_file():
                logo_uri = html.escape(Path(profile.logo_path).resolve().as_uri(), quote=True)
                logo_html = f"<img src='{logo_uri}' style='max-width:140px; max-height:85px; width:auto; height:auto;'>"
            headers = "".join(f"<th>{html.escape(str(x))}</th>" for x in data["columns"])
            body_rows = []
            for row in data["rows"]:
                body_rows.append("<tr>" + "".join(f"<td>{html.escape(self._display(x))}</td>" for x in row) + "</tr>")
            summary = "".join(f"<p><b>{html.escape(str(label))}:</b> {html.escape(self._display(value))}</p>" for label, value in data.get("summary", []))
            note = f"<p class='note'>{html.escape(data.get('note', ''))}</p>" if data.get("note") else ""
            document = QTextDocument()
            document.setHtml(f"""
                <html><head><style>
                body {{ font-family: 'Segoe UI'; color: #172033; }} h1 {{ color: #172033; font-size: 18pt; }}
                .business {{ color: #315d9a; font-size: 12pt; }} table {{ border-collapse: collapse; width: 100%; font-size: 8pt; }}
                th {{ background: #eaf0f8; text-align: left; }} td, th {{ border: 1px solid #d8e0eb; padding: 5px; }}
                tr:nth-child(even) {{ background: #f7f9fc; }} .note {{ color: #66758e; font-size: 9pt; }}
                </style></head><body><table class='brand-header'><tr><td class='brand-logo'>{logo_html}</td><td><div class='business'>{business_name}</div></td></tr></table><h1>{html.escape(data['title'])}</h1>
                <p>Generated from BizNest · {date.today().strftime('%d %b %Y')}</p>
                {note}<table><thead><tr>{headers}</tr></thead><tbody>{''.join(body_rows)}</tbody></table>
                <br/>{summary}</body></html>""")
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(path)
            printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
            printer.setPageOrientation(QPageLayout.Orientation.Landscape)
            document.print_(printer)
            QMessageBox.information(self, "Export complete", f"PDF report saved to:\n{path}")
        except Exception as error:
            QMessageBox.critical(self, "Export failed", str(error))
