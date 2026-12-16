"""Halaman Tugas & Catat (PySide6 + Fluent Widgets) — layout ala To Do List."""

import io
import re
import csv
import json
import ssl
import datetime
import threading
import urllib.request
import webbrowser

from PySide6.QtCore import Qt, QTimer, QDate
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QSplitter,
    QTableWidgetItem, QAbstractItemView, QMessageBox, QHeaderView,
    QApplication,
)
from qfluentwidgets import (
    PushButton, PrimaryPushButton, ComboBox, TextEdit, PlainTextEdit,
    BodyLabel, StrongBodyLabel, CaptionLabel, SimpleCardWidget, TableWidget,
    RoundMenu, Action, FluentIcon as FIF,
)
try:
    from qfluentwidgets import RadioButton
except Exception:
    from PySide6.QtWidgets import QRadioButton as RadioButton
try:
    from qfluentwidgets import EditableComboBox
except Exception:
    EditableComboBox = ComboBox

from .constants import (
    STUDYLOG_SPREADSHEET_ID,
    STUDYLOG_APPS_SCRIPT_URL,
    STUDYLOG_CHAT_ID,
    STUDYLOG_SHEET_GID_TUGAS,
)
from .calendar_dialog import create_date_picker, picker_text, set_picker_date
from .qt_utils import ui_call


class TaskNotePanel(QWidget):
    """Panel untuk mencatat Tugas & Catatan kuliah langsung ke Google Sheets & Telegram Bot."""
    MATKUL_LIST = [
        'Sistem Cerdas', 'Mobile Robot', 'PLC 2', 'CNC & CAD/CAM',
        'Internet of Things', 'Desain Mekatronika',
    ]
    PRIORITIES_DUMMY = None  # tidak dipakai (tugas tidak punya prioritas)

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.is_sending = False
        self._tugas_items = []
        self._tugas_loading = False
        self._sort_key = 'id'      # 'id' | 'date'
        self._sort_desc = True     # True = terbaru/terbesar dulu
        self._build_ui()
        QTimer.singleShot(450, self.refresh_tugas)

    # ---------------- UI ----------------

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 10)
        layout.setSpacing(8)

        header = QVBoxLayout()
        header.setSpacing(2)
        header.addWidget(StrongBodyLabel('Pencatat Tugas & Catatan Kuliah', self))
        header.addWidget(CaptionLabel(
            'Data otomatis tersimpan ke Google Spreadsheet & notifikasi dikirim ke Telegram.', self))
        layout.addLayout(header)

        splitter = QSplitter(Qt.Horizontal, self)
        splitter.setChildrenCollapsible(False)

        # ===== KIRI: FORM + TABEL + DETAIL =====
        left = QWidget(splitter)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(8)

        # --- Form ---
        form_card = SimpleCardWidget(left)
        form_layout = QVBoxLayout(form_card)
        form_layout.setContentsMargins(14, 10, 14, 12)
        form_layout.setSpacing(6)
        form_layout.addWidget(StrongBodyLabel('Formulir Tugas / Catatan', form_card))

        type_row = QHBoxLayout()
        type_row.setSpacing(8)
        type_row.addWidget(BodyLabel('Kategori', form_card))
        self.rb_tugas = RadioButton('Tugas Kuliah', form_card)
        self.rb_tugas.setChecked(True)
        self.rb_tugas.toggled.connect(self._on_mode_change)
        type_row.addWidget(self.rb_tugas)
        self.rb_catat = RadioButton('Catatan / Materi', form_card)
        self.rb_catat.toggled.connect(self._on_mode_change)
        type_row.addWidget(self.rb_catat)
        type_row.addStretch(1)
        form_layout.addLayout(type_row)

        mk_row = QHBoxLayout()
        mk_row.setSpacing(6)
        mk_row.addWidget(BodyLabel('Mata Kuliah', form_card))
        self.matkul_cb = EditableComboBox(form_card)
        self.matkul_cb.addItems(self.MATKUL_LIST)
        mk_row.addWidget(self.matkul_cb, 2)
        mk_row.addWidget(BodyLabel('Jenis', form_card))
        self.jenis_cb = ComboBox(form_card)
        self.jenis_cb.addItems(['Teori', 'Praktek'])
        mk_row.addWidget(self.jenis_cb, 1)
        form_layout.addLayout(mk_row)

        self.deadline_widget = QWidget(form_card)
        dl_row = QHBoxLayout(self.deadline_widget)
        dl_row.setContentsMargins(0, 0, 0, 0)
        dl_row.setSpacing(6)
        dl_row.addWidget(BodyLabel('Deadline', self.deadline_widget))
        self.date_picker = create_date_picker('', default_offset=1)
        dl_row.addWidget(self.date_picker)
        btn_besok = PushButton('Besok', self.deadline_widget)
        btn_besok.clicked.connect(lambda: self._set_date_offset(1))
        dl_row.addWidget(btn_besok)
        btn_3 = PushButton('+3 Hari', self.deadline_widget)
        btn_3.clicked.connect(lambda: self._set_date_offset(3))
        dl_row.addWidget(btn_3)
        btn_7 = PushButton('+7 Hari', self.deadline_widget)
        btn_7.clicked.connect(lambda: self._set_date_offset(7))
        dl_row.addWidget(btn_7)
        dl_row.addStretch(1)
        form_layout.addWidget(self.deadline_widget)

        self.msg_lbl = BodyLabel('Keterangan Tugas', form_card)
        form_layout.addWidget(self.msg_lbl)
        self.msg_edit = TextEdit(form_card)
        self.msg_edit.setPlaceholderText('Tulis keterangan tugas atau isi catatan di sini...')
        self.msg_edit.setFixedHeight(72)
        form_layout.addWidget(self.msg_edit)

        action_row = QHBoxLayout()
        action_row.setSpacing(6)
        self.submit_btn = PrimaryPushButton('Simpan Tugas Baru', form_card)
        self.submit_btn.clicked.connect(self.submit_data)
        action_row.addWidget(self.submit_btn)
        self.clear_btn = PushButton('Bersihkan Form', form_card)
        self.clear_btn.clicked.connect(self.clear_form)
        action_row.addWidget(self.clear_btn)
        self.status_var = CaptionLabel('Siap mencatat.', form_card)
        action_row.addWidget(self.status_var, 1)
        form_layout.addLayout(action_row)
        left_layout.addWidget(form_card)

        # --- Tabel Daftar Tugas ---
        table_card = SimpleCardWidget(left)
        table_layout = QVBoxLayout(table_card)
        table_layout.setContentsMargins(14, 10, 14, 12)
        table_layout.setSpacing(6)
        table_head = QHBoxLayout()
        table_head.addWidget(StrongBodyLabel('Daftar Tugas', table_card))
        table_head.addStretch(1)
        self.tugas_status_var = CaptionLabel('Memuat...', table_card)
        table_head.addWidget(self.tugas_status_var)
        table_layout.addLayout(table_head)

        self.table = TableWidget(table_card)
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels(
            ['Status', 'ID', 'Tanggal', 'Mata Kuliah', 'Jenis', 'Deadline', 'Keterangan'])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(6, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.cellDoubleClicked.connect(self._on_double_clicked)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_context_menu)
        table_layout.addWidget(self.table, 1)
        table_layout.addWidget(CaptionLabel(
            'Klik = lihat detail · Klik 2x = ubah status · Klik kanan = menu', table_card))
        left_layout.addWidget(table_card, 1)

        # --- Detail Tugas ---
        detail_card = SimpleCardWidget(left)
        detail_layout = QVBoxLayout(detail_card)
        detail_layout.setContentsMargins(14, 10, 14, 12)
        detail_layout.setSpacing(4)
        detail_layout.addWidget(StrongBodyLabel('Detail Tugas', detail_card))
        self.detail_info_lbl = BodyLabel('Klik pada item di daftar untuk melihat detail...', detail_card)
        self.detail_info_lbl.setWordWrap(True)
        detail_layout.addWidget(self.detail_info_lbl)
        self.detail_text = PlainTextEdit(detail_card)
        self.detail_text.setReadOnly(True)
        self.detail_text.setFixedHeight(72)
        detail_layout.addWidget(self.detail_text)
        left_layout.addWidget(detail_card)

        # ===== KANAN: STATISTIK + FILTER/SORT + AKSI + LOG =====
        right = QWidget(splitter)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)

        # Statistik
        stats_card = SimpleCardWidget(right)
        stats_layout = QVBoxLayout(stats_card)
        stats_layout.setContentsMargins(14, 10, 14, 12)
        stats_layout.setSpacing(6)
        stats_layout.addWidget(StrongBodyLabel('Statistik', stats_card))
        self.stats_label = BodyLabel('Memuat data...', stats_card)
        self.stats_label.setWordWrap(True)
        stats_layout.addWidget(self.stats_label)
        right_layout.addWidget(stats_card)

        # Filter & Urutkan
        filter_card = SimpleCardWidget(right)
        filter_layout = QVBoxLayout(filter_card)
        filter_layout.setContentsMargins(14, 10, 14, 12)
        filter_layout.setSpacing(6)
        filter_layout.addWidget(StrongBodyLabel('Filter & Urutkan', filter_card))

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        grid.addWidget(BodyLabel('Status', filter_card), 0, 0)
        grid.addWidget(BodyLabel('Mata Kuliah', filter_card), 0, 1)
        self.filter_status_cb = ComboBox(filter_card)
        self.filter_status_cb.addItems(['Semua', 'Belum', 'Sudah'])
        self.filter_status_cb.currentTextChanged.connect(self._populate_tableview)
        grid.addWidget(self.filter_status_cb, 1, 0)
        self.filter_matkul_cb = ComboBox(filter_card)
        self.filter_matkul_cb.addItems(['Semua'])
        self.filter_matkul_cb.currentTextChanged.connect(self._populate_tableview)
        grid.addWidget(self.filter_matkul_cb, 1, 1)
        grid.addWidget(BodyLabel('Jenis', filter_card), 2, 0)
        grid.addWidget(BodyLabel('Urutkan', filter_card), 2, 1)
        self.filter_jenis_cb = ComboBox(filter_card)
        self.filter_jenis_cb.addItems(['Semua', 'Teori', 'Praktek'])
        self.filter_jenis_cb.currentTextChanged.connect(self._populate_tableview)
        grid.addWidget(self.filter_jenis_cb, 3, 0)
        self.sort_combo = ComboBox(filter_card)
        self.sort_combo.addItems(['No (ID)', 'Tanggal Input'])
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        grid.addWidget(self.sort_combo, 3, 1)
        self.sort_dir_btn = PushButton('Terbaru ↓', filter_card)
        self.sort_dir_btn.setToolTip('Klik untuk membalik arah urutan')
        self.sort_dir_btn.clicked.connect(self._toggle_sort_dir)
        grid.addWidget(self.sort_dir_btn, 4, 0, 1, 2)
        filter_layout.addLayout(grid)
        right_layout.addWidget(filter_card)

        # Aksi Cepat
        action_card = SimpleCardWidget(right)
        action_layout = QVBoxLayout(action_card)
        action_layout.setContentsMargins(14, 10, 14, 12)
        action_layout.setSpacing(6)
        action_layout.addWidget(StrongBodyLabel('Aksi Cepat', action_card))
        grid2 = QGridLayout()
        grid2.setHorizontalSpacing(6)
        grid2.setVerticalSpacing(6)
        b_refresh = PushButton(FIF.SYNC, 'Muat Ulang', action_card)
        b_refresh.clicked.connect(self.refresh_tugas)
        grid2.addWidget(b_refresh, 0, 0)
        b_sheet = PushButton(FIF.DOCUMENT, 'Buka Spreadsheet', action_card)
        b_sheet.clicked.connect(self.open_google_sheet)
        grid2.addWidget(b_sheet, 0, 1)
        b_absen = PushButton(FIF.DATE_TIME, 'Absen Masuk', action_card)
        b_absen.clicked.connect(lambda: self.send_quick_command('/absen'))
        grid2.addWidget(b_absen, 1, 0)
        b_pulang = PushButton(FIF.HOME, 'Absen Pulang', action_card)
        b_pulang.clicked.connect(lambda: self.send_quick_command('/pulang'))
        grid2.addWidget(b_pulang, 1, 1)
        b_cek = PushButton(FIF.SEND, 'Cek Tugas', action_card)
        b_cek.clicked.connect(lambda: self.send_quick_command('/gettugas'))
        grid2.addWidget(b_cek, 2, 0, 1, 2)
        action_layout.addLayout(grid2)
        right_layout.addWidget(action_card)

        # Riwayat Aktivitas (log tetap)
        log_card = SimpleCardWidget(right)
        log_layout = QVBoxLayout(log_card)
        log_layout.setContentsMargins(14, 10, 14, 12)
        log_layout.setSpacing(4)
        log_head = QHBoxLayout()
        log_head.addWidget(StrongBodyLabel('Riwayat Aktivitas', log_card))
        log_head.addStretch(1)
        clear_log_btn = PushButton('Bersihkan', log_card)
        clear_log_btn.clicked.connect(self.clear_log)
        log_head.addWidget(clear_log_btn)
        log_layout.addLayout(log_head)
        self.log_text = PlainTextEdit(log_card)
        self.log_text.setReadOnly(True)
        self.log_text.setMinimumHeight(70)
        self.log_text.setPlainText('Riwayat aktivitas dan respon server akan tampil di sini...')
        log_layout.addWidget(self.log_text, 1)
        right_layout.addWidget(log_card, 1)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([780, 420])
        layout.addWidget(splitter, 1)

    # ---------------- form helpers ----------------

    def _is_tugas_mode(self):
        return self.rb_tugas.isChecked()

    def _on_mode_change(self, *_):
        mode_tugas = self._is_tugas_mode()
        self.deadline_widget.setVisible(mode_tugas)
        if mode_tugas:
            self.msg_lbl.setText('Keterangan Tugas')
            self.submit_btn.setText('Simpan Tugas Baru')
        else:
            self.msg_lbl.setText('Isi Catatan')
            self.submit_btn.setText('Simpan Catatan Baru')

    def _set_date_offset(self, days: int):
        set_picker_date(self.date_picker, QDate.currentDate().addDays(days))

    def _set_status(self, text):
        self.status_var.setText(text)

    def clear_form(self):
        self.matkul_cb.setCurrentText('')
        self.jenis_cb.setCurrentText('Teori')
        self._set_date_offset(1)
        self.msg_edit.clear()
        self._set_status('Formulir dibersihkan.')

    def clear_log(self):
        self.log_text.setPlainText('Log dibersihkan.')

    def _append_log(self, text: str):
        now_str = datetime.datetime.now().strftime('%H:%M:%S')
        if '\n' in text:
            line = f'[{now_str}]\n{text}\n'
        else:
            line = f'[{now_str}] {text}'
        self.log_text.appendPlainText(line)

    def submit_data(self):
        if self.is_sending:
            return
        matkul = self.matkul_cb.currentText().strip()
        jenis = self.jenis_cb.currentText().strip()
        pesan = self.msg_edit.toPlainText().strip()
        if not matkul:
            QMessageBox.warning(self, 'Mata Kuliah Kosong', 'Silakan isi nama Mata Kuliah terlebih dahulu.')
            self.matkul_cb.setFocus()
            return
        if not pesan:
            prompt_name = 'Keterangan Tugas' if self._is_tugas_mode() else 'Isi Catatan'
            QMessageBox.warning(self, 'Pesan Kosong', f'Silakan isi {prompt_name}.')
            self.msg_edit.setFocus()
            return

        if self._is_tugas_mode():
            deadline = picker_text(self.date_picker)
            if not deadline:
                QMessageBox.warning(self, 'Deadline Kosong', 'Silakan isi tanggal deadline.')
                return
            cmd = f'/tugas {matkul}, {jenis}, {deadline}, {pesan}'
            summary_desc = f'Tugas: {matkul} ({jenis}) - DL: {deadline}'
        else:
            cmd = f'/catat {matkul}, {jenis}, {pesan}'
            summary_desc = f'Catatan: {matkul} ({jenis})'

        self.is_sending = True
        self.submit_btn.setEnabled(False)
        self._set_status('Mengirim ke Google Sheets & Telegram...')
        threading.Thread(target=self._send_command_thread,
                         args=(cmd, summary_desc, True), daemon=True).start()

    # ---------------- fetch data ----------------

    def refresh_tugas(self):
        if self._tugas_loading:
            return
        self._tugas_loading = True
        self.tugas_status_var.setText('Memuat data...')
        threading.Thread(target=self._fetch_tugas_thread, daemon=True).start()

    def _fetch_tugas_thread(self):
        # Pakai endpoint export + gid agar data selalu fresh (gviz/tq bisa cache lama)
        url = (f"https://docs.google.com/spreadsheets/d/{STUDYLOG_SPREADSHEET_ID}"
               f"/export?format=csv&gid={STUDYLOG_SHEET_GID_TUGAS}")
        items = []
        err = ''
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            try:
                ctx = ssl._create_unverified_context()
            except Exception:
                ctx = None
            with urllib.request.urlopen(req, context=ctx, timeout=15) as resp:
                content = resp.read().decode('utf-8-sig', errors='ignore')
            rows = list(csv.reader(io.StringIO(content)))
            if rows:
                header = [re.sub(r'\s+', ' ', c).strip().lower() for c in rows[0]]

                def col_idx(*names, default):
                    for n in names:
                        if n in header:
                            return header.index(n)
                    return default

                i_id = col_idx('id', default=0)
                i_tgl = col_idx('tanggal', default=1)
                i_hari = col_idx('hari', default=2)
                i_mk = col_idx('mata kuliah', default=3)
                i_jenis = col_idx('praktek / teori', 'praktek/teori', 'jenis', default=4)
                i_dl = col_idx('deadline', default=5)
                i_ket = col_idx('keterangan', default=6)
                i_status = col_idx('status', default=7)

                def cell(row, idx):
                    return row[idx].strip() if 0 <= idx < len(row) else ''

                for row in rows[1:]:
                    task_id = cell(row, i_id)
                    if not task_id:
                        continue
                    status = cell(row, i_status)
                    items.append({
                        'id': task_id,
                        'tanggal': cell(row, i_tgl),
                        'hari': cell(row, i_hari),
                        'matkul': cell(row, i_mk),
                        'jenis': cell(row, i_jenis),
                        'deadline': cell(row, i_dl),
                        'keterangan': cell(row, i_ket),
                        'status': '1' if status == '1' else '0',
                    })
        except Exception as e:
            err = str(e)
        ui_call(lambda: self._on_tugas_loaded(items, err))

    def _on_tugas_loaded(self, items, err):
        self._tugas_loading = False
        if err:
            self.tugas_status_var.setText('Gagal memuat data tugas')
            self._append_log(f'Gagal memuat daftar tugas: {err}')
            return
        self._tugas_items = items
        self._refresh_matkul_options(items)
        self._populate_tableview()
        self._refresh_count_label()

    def _refresh_matkul_options(self, items):
        current = self.filter_matkul_cb.currentText() or 'Semua'
        values = sorted(
            {(i.get('matkul') or '').strip() for i in items if (i.get('matkul') or '').strip()},
            key=str.lower,
        )
        new_values = ['Semua'] + values
        self.filter_matkul_cb.blockSignals(True)
        self.filter_matkul_cb.clear()
        self.filter_matkul_cb.addItems(new_values)
        self.filter_matkul_cb.setCurrentText(current if current in new_values else 'Semua')
        self.filter_matkul_cb.blockSignals(False)

    def _refresh_count_label(self):
        belum = sum(1 for i in self._tugas_items if str(i['status']) != '1')
        sudah = len(self._tugas_items) - belum
        self.tugas_status_var.setText(f'{belum} belum · {sudah} sudah')

    # ---------------- sorting ----------------

    def _on_sort_changed(self, *_):
        idx = self.sort_combo.currentIndex()
        self._sort_key = 'date' if idx == 1 else 'id'
        self._populate_tableview()

    def _toggle_sort_dir(self):
        self._sort_desc = not self._sort_desc
        self._update_sort_dir_button()
        self._populate_tableview()

    def _update_sort_dir_button(self):
        self.sort_dir_btn.setText('Terbaru ↓' if self._sort_desc else 'Terlama ↑')

    @staticmethod
    def _parse_tugas_date(text):
        """Parse tanggal kolom 'Tanggal'/'Deadline' sheet Tugas (format sheet: M/D/YYYY).
        Fallback ke D/M/YYYY dan ISO YYYY-MM-DD. Return datetime.date | None."""
        text = (text or '').strip()
        if not text or text == '-':
            return None
        parts = text.split('/')
        if len(parts) == 3:
            try:
                a, b, y = int(parts[0]), int(parts[1]), int(parts[2])
            except ValueError:
                return None
            candidates = [(y, a, b), (y, b, a)] if a != b else [(y, a, b)]
            for (yy, mm, dd) in candidates:
                try:
                    return datetime.date(yy, mm, dd)
                except ValueError:
                    continue
            return None
        for fmt in ('%Y-%m-%d', '%d-%m-%Y', '%m-%d-%Y'):
            try:
                return datetime.datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        return None

    @staticmethod
    def _as_int_id(item):
        try:
            return int(str(item.get('id', '')).strip())
        except (TypeError, ValueError):
            return None

    def _sort_tugas_items(self, items):
        """Kembalikan salinan list terurut sesuai _sort_key & _sort_desc."""
        items = list(items)
        desc = self._sort_desc
        if self._sort_key == 'date':
            dated = []
            undated = []
            for it in items:
                d = self._parse_tugas_date(it.get('tanggal', ''))
                if d is None:
                    undated.append(it)
                else:
                    nid = self._as_int_id(it)
                    dated.append((d, nid if nid is not None else -1, it))
            dated.sort(key=lambda pair: (pair[0], pair[1]), reverse=desc)
            return [it for _d, _id, it in dated] + undated
        numeric = [it for it in items if self._as_int_id(it) is not None]
        non_numeric = [it for it in items if self._as_int_id(it) is None]
        numeric.sort(key=lambda it: self._as_int_id(it), reverse=desc)
        return numeric + non_numeric

    # ---------------- filter & tabel ----------------

    def _apply_filters(self, items):
        filtered = list(items)
        f_status = self.filter_status_cb.currentText()
        if f_status == 'Belum':
            filtered = [i for i in filtered if str(i['status']) != '1']
        elif f_status == 'Sudah':
            filtered = [i for i in filtered if str(i['status']) == '1']
        f_matkul = self.filter_matkul_cb.currentText()
        if f_matkul and f_matkul != 'Semua':
            filtered = [i for i in filtered
                        if (i.get('matkul') or '').strip().lower() == f_matkul.lower()]
        f_jenis = self.filter_jenis_cb.currentText()
        if f_jenis and f_jenis != 'Semua':
            filtered = [i for i in filtered
                        if (i.get('jenis') or '').strip().lower() == f_jenis.lower()]
        return filtered

    def _populate_tableview(self, *_):
        self.table.setRowCount(0)
        self._filtered_items = self._apply_filters(self._sort_tugas_items(self._tugas_items))
        t = self.app.theme.tokens()
        today = datetime.date.today()
        self.table.setRowCount(len(self._filtered_items))
        for r, item in enumerate(self._filtered_items):
            is_done = str(item.get('status')) == '1'
            status_text = 'Sudah' if is_done else 'Belum'
            dl = (item.get('deadline') or '').strip()
            dl_date = self._parse_tugas_date(dl)
            is_overdue = (not is_done) and dl_date is not None and dl_date < today
            ket = re.sub(r'\s+', ' ', item.get('keterangan') or '').strip()
            ket_short = (ket[:57] + '...') if len(ket) > 60 else ket
            deadline_text = f'Lewat: {dl}' if is_overdue else (dl or '-')
            values = [
                status_text,
                item.get('id', ''),
                item.get('tanggal', '') or '-',
                item.get('matkul', ''),
                item.get('jenis', ''),
                deadline_text,
                ket_short,
            ]
            for c, val in enumerate(values):
                cell = QTableWidgetItem(str(val))
                if is_done:
                    cell.setForeground(QColor(t['text_muted']))
                if c == 0:
                    cell.setForeground(QColor(t['success'] if is_done else t['text_secondary']))
                if c == 5 and is_overdue:
                    cell.setForeground(QColor(t['danger']))
                if c == 6 and ket:
                    cell.setToolTip(ket)
                self.table.setItem(r, c, cell)
        self._update_stats()

    def _update_stats(self):
        total = len(self._tugas_items)
        done = sum(1 for i in self._tugas_items if str(i['status']) == '1')
        pending = total - done
        today = datetime.date.today()
        overdue_count = 0
        for i in self._tugas_items:
            if str(i['status']) != '1':
                dl = self._parse_tugas_date(i.get('deadline', ''))
                if dl and dl < today:
                    overdue_count += 1
        lines = [
            f'Total: {total}',
            f'Belum: {pending}',
            f'Sudah: {done}',
        ]
        if overdue_count:
            lines.append(f'Lewat Deadline: {overdue_count}')
        self.stats_label.setText('\n'.join(lines))

    # ---------------- interaksi ----------------

    def _find_item(self, item_id):
        for item in self._tugas_items:
            if str(item.get('id')) == str(item_id):
                return item
        return None

    def _selected_item(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        row = rows[0].row()
        id_cell = self.table.item(row, 1)
        if id_cell is None:
            return None
        return self._find_item(id_cell.text())

    def _on_selection_changed(self):
        item = self._selected_item()
        if item:
            self._show_detail(item)

    def _show_detail(self, item):
        status_text = 'Sudah Selesai' if str(item.get('status')) == '1' else 'Belum Selesai'
        dl = item.get('deadline') or '-'
        info = (
            f"ID {item.get('id', '')} · {item.get('matkul', '')} ({item.get('jenis', '')})\n"
            f"Tanggal Input: {item.get('tanggal', '') or '-'}   Deadline: {dl}\n"
            f"Status: {status_text}"
        )
        self.detail_info_lbl.setText(info)
        keterangan = item.get('keterangan', '') or '(Tidak ada keterangan)'
        self.detail_text.setPlainText(f'Keterangan:\n{keterangan}')

    def _on_double_clicked(self, row, _col):
        id_cell = self.table.item(row, 1)
        if id_cell is None:
            return
        item = self._find_item(id_cell.text())
        if item:
            new_status = '0' if str(item.get('status')) == '1' else '1'
            self._update_tugas_status(item, new_status)

    def _on_context_menu(self, pos):
        index = self.table.indexAt(pos)
        if not index.isValid():
            return
        row = index.row()
        id_cell = self.table.item(row, 1)
        if id_cell is None:
            return
        item = self._find_item(id_cell.text())
        if not item:
            return
        self.table.selectRow(row)
        menu = RoundMenu(parent=self)
        menu.addAction(Action(FIF.COMPLETED, 'Tandai Sudah',
                              triggered=lambda checked=False: self._update_tugas_status(item, '1')))
        menu.addAction(Action(FIF.CANCEL, 'Tandai Belum',
                              triggered=lambda checked=False: self._update_tugas_status(item, '0')))
        menu.addSeparator()
        menu.addAction(Action(FIF.COPY, 'Salin ID',
                              triggered=lambda checked=False: self._copy_text(str(item.get('id', '')))))
        menu.addAction(Action(FIF.COPY, 'Salin Detail',
                              triggered=lambda checked=False: self._copy_text(
                                  f"[{item.get('id', '')}] {item.get('matkul', '')} ({item.get('jenis', '')}) "
                                  f"- {item.get('keterangan', '')}")))
        try:
            menu.exec(self.table.viewport().mapToGlobal(pos))
        except Exception:
            pass

    def _copy_text(self, text):
        try:
            QApplication.clipboard().setText(text)
            self._set_status('Disalin ke clipboard.')
        except Exception:
            pass

    def _update_tugas_status(self, item, new_status):
        if self.is_sending:
            return
        task_id = str(item.get('id', '')).strip()
        if not task_id:
            return
        status_label = 'Sudah Selesai (1)' if new_status == '1' else 'Belum Selesai (0)'
        cmd = f'/donetugas {task_id},{new_status}'
        summary_desc = f'Update Status Tugas ID {task_id} -> {status_label}'
        self.is_sending = True
        self._set_status(f'Mengupdate status tugas ID {task_id}...')
        self.tugas_status_var.setText(f'Mengupdate ID {task_id}...')
        self._append_log(f'Mengirim perintah: {cmd}')
        threading.Thread(target=self._send_command_thread,
                         args=(cmd, summary_desc, False), daemon=True).start()

    # ---------------- kirim perintah ke Apps Script ----------------

    def send_quick_command(self, cmd: str):
        if self.is_sending:
            return
        self.is_sending = True
        self._set_status(f'Menjalankan perintah {cmd}...')
        self._append_log(f'Mengirim perintah: {cmd}')
        threading.Thread(target=self._send_command_thread,
                         args=(cmd, f'Perintah {cmd}', False), daemon=True).start()

    def _send_command_thread(self, cmd_text: str, summary_desc: str, is_form: bool):
        payload = {
            'message': {
                'chat': {'id': STUDYLOG_CHAT_ID},
                'text': cmd_text,
                'message_id': int(datetime.datetime.now().timestamp()),
            }
        }
        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(
            STUDYLOG_APPS_SCRIPT_URL,
            data=data,
            headers={'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0'},
        )
        try:
            ctx = ssl._create_unverified_context()
        except Exception:
            ctx = None

        success = False
        err_msg = ''
        returned_reply = ''
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=25) as resp:
                if resp.status == 200:
                    success = True
                    resp_str = resp.read().decode('utf-8', errors='ignore')
                    try:
                        res_json = json.loads(resp_str)
                        if isinstance(res_json, dict) and 'reply' in res_json:
                            returned_reply = str(res_json['reply'])
                    except Exception:
                        if resp_str and '<html' not in resp_str.lower() and '<!doctype' not in resp_str.lower():
                            returned_reply = resp_str
                else:
                    err_msg = f'HTTP {resp.status}'
        except Exception as e:
            err_msg = str(e)

        ui_call(lambda: self._on_send_finished(
            success, err_msg, summary_desc, is_form, cmd_text, returned_reply))

    def _on_send_finished(self, success, err_msg, summary_desc, is_form, cmd_text, returned_reply):
        self.is_sending = False
        self.submit_btn.setEnabled(True)
        if success:
            self._set_status(f'Selesai! ({summary_desc})')
            if returned_reply:
                clean_reply = re.sub(r'<br\s*/?>', '\n', returned_reply)
                clean_reply = re.sub(r'<[^>]+>', '', clean_reply).strip()
                self._append_log(f'Respon Server:\n{clean_reply}')
            else:
                if cmd_text.startswith('/gettugas'):
                    self._append_log('[Cek Tugas] Perintah berhasil dijalankan ke server dan rekap tugas dikirim ke Telegram bot.')
                elif cmd_text.startswith('/donetugas'):
                    self._append_log(f'{summary_desc} berhasil dikirim ke server.')
                elif cmd_text.startswith('/absen'):
                    self._append_log('[Absen Datang] Permintaan absensi berhasil dikirim ke server & Telegram.')
                elif cmd_text.startswith('/pulang'):
                    self._append_log('[Absen Pulang] Permintaan kepulangan berhasil dikirim ke server & Telegram.')
                else:
                    self._append_log(f'BERHASIL: {summary_desc}')

            # Update tampilan lokal secara optimis untuk /donetugas
            if cmd_text.startswith('/donetugas'):
                m = re.match(r'/donetugas\s+(\S+?),\s*([01])', cmd_text)
                if m:
                    tid, new_st = m.group(1), m.group(2)
                    for it in self._tugas_items:
                        if str(it.get('id')) == tid:
                            it['status'] = new_st
                            break
                    self._populate_tableview()
                    self._refresh_count_label()

            if cmd_text.startswith(('/tugas', '/donetugas', '/gettugas')):
                QTimer.singleShot(700, self.refresh_tugas)

            if is_form:
                self.msg_edit.clear()
                QMessageBox.information(
                    self, 'Berhasil',
                    f'Data berhasil dikirim dan dicatat ke Google Sheets & Telegram!\n\n{summary_desc}')
        else:
            self._set_status(f'Gagal mengirim: {err_msg}')
            self._append_log(f'GAGAL: {err_msg}')
            if cmd_text.startswith('/donetugas'):
                self.tugas_status_var.setText('Gagal update status')
            QMessageBox.critical(self, 'Gagal Mengirim',
                                 f'Terjadi kesalahan saat mengirim data:\n{err_msg}')

    def open_google_sheet(self):
        url = f'https://docs.google.com/spreadsheets/d/{STUDYLOG_SPREADSHEET_ID}/edit'
        webbrowser.open(url)
        self._append_log('Membuka Google Spreadsheet di browser...')
