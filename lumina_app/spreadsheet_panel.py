"""Halaman Spreadsheet (PySide6): tampilkan Google Spreadsheet (export CSV publik)."""

import io
import csv
import ssl
import datetime
import threading
import urllib.request

from PySide6.QtCore import Qt, QTimer, QEvent
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTableWidgetItem, QAbstractItemView,
    QApplication,
)
from qfluentwidgets import (
    PushButton, PrimaryPushButton, LineEdit, BodyLabel, CaptionLabel, TableWidget,
)

from .utils import to_csv_export_url
from .qt_utils import ui_call


class SpreadsheetPanel(QWidget):
    """Tab untuk menampilkan isi Google Spreadsheet (export CSV publik) sebagai tabel."""

    POLL_MS = 15000

    def __init__(self, parent, app, initial_url: str = ''):
        super().__init__(parent)
        self.app = app
        self.sheet_url = None
        self._last_header = None
        self._is_fetching = False

        self._timer = QTimer(self)
        self._timer.setInterval(self.POLL_MS)
        self._timer.timeout.connect(self.refresh)

        self._build_ui()
        if initial_url:
            self.url_edit.setText(initial_url)
            self.load_url()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(BodyLabel('Link Spreadsheet', self))
        self.url_edit = LineEdit(self)
        self.url_edit.setPlaceholderText('Tempel link Google Spreadsheet di sini...')
        self.url_edit.returnPressed.connect(self.load_url)
        self.url_edit.installEventFilter(self)
        top.addWidget(self.url_edit, 1)

        self.load_btn = PrimaryPushButton('Buka', self)
        self.load_btn.clicked.connect(self.load_url)
        top.addWidget(self.load_btn)

        self.refresh_btn = PushButton('Refresh', self)
        self.refresh_btn.setEnabled(False)
        self.refresh_btn.clicked.connect(self.refresh)
        top.addWidget(self.refresh_btn)
        layout.addLayout(top)

        self.table = TableWidget(self)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        layout.addWidget(self.table, 1)

        self.status = CaptionLabel('Tempel link Google Spreadsheet di atas, lalu klik "Buka".', self)
        layout.addWidget(self.status)

    def eventFilter(self, obj, event):
        if obj is self.url_edit and event.type() == QEvent.FocusIn:
            if not self.url_edit.text().strip():
                try:
                    clip = QApplication.clipboard().text().strip()
                    if clip.startswith('http') and 'docs.google.com/spreadsheets' in clip:
                        self.url_edit.setText(clip)
                except Exception:
                    pass
        return super().eventFilter(obj, event)

    # ---------------- logic ----------------

    def load_url(self):
        raw_url = self.url_edit.text().strip()
        if not raw_url:
            self.status.setText('Kolom link masih kosong.')
            return
        try:
            to_csv_export_url(raw_url)
        except ValueError as e:
            self.status.setText(str(e))
            return
        self.sheet_url = raw_url
        self.refresh_btn.setEnabled(True)
        self.refresh()
        self._timer.start()

    def refresh(self):
        if not self.sheet_url or self._is_fetching:
            return
        self._is_fetching = True
        self.status.setText('Memuat spreadsheet...')
        sheet_url = self.sheet_url

        def worker():
            try:
                csv_url = to_csv_export_url(sheet_url)
                try:
                    ctx = ssl._create_unverified_context()
                except Exception:
                    ctx = None
                with urllib.request.urlopen(csv_url, timeout=10, context=ctx) as resp:
                    raw = resp.read().decode('utf-8-sig')
                rows = list(csv.reader(io.StringIO(raw)))
            except Exception as e:
                ui_call(lambda msg=str(e): self._on_fetch_error(msg))
                return
            ui_call(lambda: self._on_rows_loaded(rows))

        threading.Thread(target=worker, daemon=True).start()

    def _on_fetch_error(self, msg):
        self._is_fetching = False
        self.status.setText(f'Gagal mengambil data: {msg}')

    def _on_rows_loaded(self, rows):
        self._is_fetching = False
        if not rows:
            self.status.setText('Spreadsheet kosong.')
            return
        header, *data_rows = rows
        ncols = len(header)

        if header != self._last_header:
            self._last_header = header
            self.table.clear()
            self.table.setColumnCount(ncols + 1)
            self.table.setHorizontalHeaderLabels(['#'] + [
                h or f'Kolom {i + 1}' for i, h in enumerate(header)
            ])

            cell_font = QFont(self.table.font())
            head_font = QFont(self.table.font())
            head_font.setBold(True)
            cell_metrics = QFontMetrics(cell_font)
            head_metrics = QFontMetrics(head_font)
            min_w, max_w = 60, 600

            row_num_w = max(min_w, cell_metrics.horizontalAdvance(str(len(data_rows))) + 30)
            self.table.setColumnWidth(0, row_num_w)
            for i, col_name in enumerate(header, start=1):
                heading = col_name or f'Kolom {i}'
                max_px = head_metrics.horizontalAdvance(heading)
                for row in data_rows[:300]:
                    val = str(row[i - 1]) if i - 1 < len(row) else ''
                    if val:
                        w = cell_metrics.horizontalAdvance(val)
                        if w > max_px:
                            max_px = w
                width = min(max_w, max(min_w, max_px + 30))
                self.table.setColumnWidth(i, width)

        self.table.setRowCount(len(data_rows))
        for r, row in enumerate(data_rows):
            padded = row + [''] * (ncols - len(row))
            num_item = QTableWidgetItem(str(r + 1))
            num_item.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(r, 0, num_item)
            for c in range(ncols):
                self.table.setItem(r, c + 1, QTableWidgetItem(str(padded[c])))

        now = datetime.datetime.now().strftime('%H:%M:%S')
        self.status.setText(
            f'{len(data_rows)} baris × {ncols} kolom · '
            f'auto-sync setiap {self.POLL_MS // 1000} dtk · terakhir {now}')
