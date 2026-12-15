"""Halaman To Do List (PySide6 + Fluent Widgets) dengan sinkronisasi Google Spreadsheet."""

import io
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
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTableWidgetItem,
    QAbstractItemView, QMessageBox, QHeaderView, QDialog,
)
from qfluentwidgets import (
    PushButton, PrimaryPushButton, LineEdit, ComboBox, TextEdit, PlainTextEdit,
    CheckBox, BodyLabel, StrongBodyLabel, CaptionLabel, SimpleCardWidget,
    TableWidget, RoundMenu, Action, FluentIcon as FIF,
)

from .constants import (
    STUDYLOG_SPREADSHEET_ID,
    STUDYLOG_APPS_SCRIPT_URL,
    STUDYLOG_SHEET_GID_TODO,
    TODO_CHAT_ID,
)
from .calendar_dialog import create_date_picker, picker_text, set_picker_date
from .qt_utils import ui_call


class ToDoListPanel(QWidget):
    """Panel To Do List interaktif dengan sinkronisasi ke Google Spreadsheet (sheet ToDoList)."""

    CATEGORIES = ['Kuliah', 'Pribadi', 'Mechafest', 'Eskul Robotik']
    PRIORITIES = ['Tinggi', 'Sedang', 'Rendah']

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.todo_items = []
        self.is_busy = False
        self._build_ui()
        QTimer.singleShot(800, self.refresh_from_sheet)

    # ---------------- UI ----------------

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 10)
        layout.setSpacing(8)

        header = QVBoxLayout()
        header.setSpacing(2)
        header.addWidget(StrongBodyLabel('To Do List', self))
        header.addWidget(CaptionLabel(
            'Tersinkronisasi dengan Google Spreadsheet. Klik item untuk melihat detail, klik 2x untuk mengubah status.', self))
        layout.addLayout(header)

        splitter = QSplitter(Qt.Horizontal, self)
        splitter.setChildrenCollapsible(False)

        # ===== KIRI =====
        left = QWidget(splitter)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(8)

        # Form
        form_card = SimpleCardWidget(left)
        form_layout = QVBoxLayout(form_card)
        form_layout.setContentsMargins(14, 10, 14, 12)
        form_layout.setSpacing(6)
        form_layout.addWidget(StrongBodyLabel('Tambah Item Baru', form_card))

        judul_row = QHBoxLayout()
        judul_row.addWidget(BodyLabel('Judul', form_card))
        self.judul_edit = LineEdit(form_card)
        self.judul_edit.setPlaceholderText('Judul item...')
        judul_row.addWidget(self.judul_edit, 1)
        form_layout.addLayout(judul_row)

        detail_row = QHBoxLayout()
        detail_row.setAlignment(Qt.AlignTop)
        detail_lbl = BodyLabel('Detail', form_card)
        detail_lbl.setAlignment(Qt.AlignTop)
        detail_row.addWidget(detail_lbl)
        self.detail_edit = TextEdit(form_card)
        self.detail_edit.setFixedHeight(70)
        self.detail_edit.setPlaceholderText('Detail / keterangan (opsional)')
        detail_row.addWidget(self.detail_edit, 1)
        form_layout.addLayout(detail_row)

        opt_row = QHBoxLayout()
        opt_row.setSpacing(8)
        opt_row.addWidget(BodyLabel('Kategori', form_card))
        self.kategori_cb = ComboBox(form_card)
        self.kategori_cb.addItems(self.CATEGORIES)
        opt_row.addWidget(self.kategori_cb)
        opt_row.addWidget(BodyLabel('Prioritas', form_card))
        self.prioritas_cb = ComboBox(form_card)
        self.prioritas_cb.addItems(self.PRIORITIES)
        self.prioritas_cb.setCurrentText('Sedang')
        opt_row.addWidget(self.prioritas_cb)
        opt_row.addStretch(1)
        form_layout.addLayout(opt_row)

        dl_row = QHBoxLayout()
        dl_row.setSpacing(6)
        dl_row.addWidget(BodyLabel('Deadline', form_card))
        self.date_picker = create_date_picker('', default_offset=1)
        dl_row.addWidget(self.date_picker)
        self.no_deadline_cb = CheckBox('Tanpa deadline', form_card)
        dl_row.addWidget(self.no_deadline_cb)
        b_besok = PushButton('Besok', form_card)
        b_besok.clicked.connect(lambda: self._set_date_offset(1))
        dl_row.addWidget(b_besok)
        b_3 = PushButton('+3 Hari', form_card)
        b_3.clicked.connect(lambda: self._set_date_offset(3))
        dl_row.addWidget(b_3)
        b_7 = PushButton('+7 Hari', form_card)
        b_7.clicked.connect(lambda: self._set_date_offset(7))
        dl_row.addWidget(b_7)
        dl_row.addStretch(1)
        form_layout.addLayout(dl_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self.add_btn = PrimaryPushButton('Tambah Item', form_card)
        self.add_btn.clicked.connect(self.add_todo_item)
        btn_row.addWidget(self.add_btn)
        self.reset_btn = PushButton('Reset Form', form_card)
        self.reset_btn.clicked.connect(self.reset_form)
        btn_row.addWidget(self.reset_btn)
        self.form_status_var = CaptionLabel('', form_card)
        btn_row.addWidget(self.form_status_var, 1)
        form_layout.addLayout(btn_row)
        left_layout.addWidget(form_card)

        # Table daftar
        tree_card = SimpleCardWidget(left)
        tree_layout = QVBoxLayout(tree_card)
        tree_layout.setContentsMargins(14, 10, 14, 12)
        tree_layout.setSpacing(6)
        tree_layout.addWidget(StrongBodyLabel('Daftar To Do', tree_card))

        self.table = TableWidget(tree_card)
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(['Status', 'ID', 'Judul', 'Deadline', 'Kategori', 'Prioritas'])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.cellDoubleClicked.connect(self._on_double_clicked)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_context_menu)
        tree_layout.addWidget(self.table, 1)
        tree_layout.addWidget(CaptionLabel(
            'Klik = lihat detail · Klik 2x = ubah status · Klik kanan = menu', tree_card))
        left_layout.addWidget(tree_card, 1)

        # Detail
        detail_card = SimpleCardWidget(left)
        detail_layout = QVBoxLayout(detail_card)
        detail_layout.setContentsMargins(14, 10, 14, 12)
        detail_layout.setSpacing(4)
        detail_layout.addWidget(StrongBodyLabel('Detail Kegiatan', detail_card))
        self.detail_info_lbl = BodyLabel('Klik pada item di daftar untuk melihat detail...', detail_card)
        self.detail_info_lbl.setWordWrap(True)
        detail_layout.addWidget(self.detail_info_lbl)
        self.detail_text = PlainTextEdit(detail_card)
        self.detail_text.setReadOnly(True)
        self.detail_text.setFixedHeight(80)
        detail_layout.addWidget(self.detail_text)
        left_layout.addWidget(detail_card)

        # ===== KANAN =====
        right = QWidget(splitter)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)

        stats_card = SimpleCardWidget(right)
        stats_layout = QVBoxLayout(stats_card)
        stats_layout.setContentsMargins(14, 10, 14, 12)
        stats_layout.setSpacing(6)
        stats_layout.addWidget(StrongBodyLabel('Statistik', stats_card))
        self.stats_label = BodyLabel('Memuat data...', stats_card)
        self.stats_label.setWordWrap(True)
        stats_layout.addWidget(self.stats_label)
        right_layout.addWidget(stats_card)

        filter_card = SimpleCardWidget(right)
        filter_layout = QVBoxLayout(filter_card)
        filter_layout.setContentsMargins(14, 10, 14, 12)
        filter_layout.setSpacing(6)
        filter_layout.addWidget(StrongBodyLabel('Filter', filter_card))
        filter_layout.addWidget(BodyLabel('Status', filter_card))
        self.filter_status_cb = ComboBox(filter_card)
        self.filter_status_cb.addItems(['Semua', 'Belum Selesai', 'Sudah Selesai'])
        self.filter_status_cb.currentTextChanged.connect(self._populate_tableview)
        filter_layout.addWidget(self.filter_status_cb)
        filter_layout.addWidget(BodyLabel('Kategori', filter_card))
        self.filter_kategori_cb = ComboBox(filter_card)
        self.filter_kategori_cb.addItems(['Semua'] + self.CATEGORIES)
        self.filter_kategori_cb.currentTextChanged.connect(self._populate_tableview)
        filter_layout.addWidget(self.filter_kategori_cb)
        filter_layout.addWidget(BodyLabel('Prioritas', filter_card))
        self.filter_prioritas_cb = ComboBox(filter_card)
        self.filter_prioritas_cb.addItems(['Semua'] + self.PRIORITIES)
        self.filter_prioritas_cb.currentTextChanged.connect(self._populate_tableview)
        filter_layout.addWidget(self.filter_prioritas_cb)
        right_layout.addWidget(filter_card)

        action_card = SimpleCardWidget(right)
        action_layout = QVBoxLayout(action_card)
        action_layout.setContentsMargins(14, 10, 14, 12)
        action_layout.setSpacing(6)
        action_layout.addWidget(StrongBodyLabel('Aksi Cepat', action_card))
        b_refresh = PushButton(FIF.SYNC, 'Refresh dari Sheet', action_card)
        b_refresh.clicked.connect(self.refresh_from_sheet)
        action_layout.addWidget(b_refresh)
        b_all = PushButton(FIF.COMPLETED, 'Centang Semua', action_card)
        b_all.clicked.connect(self.mark_all_done)
        action_layout.addWidget(b_all)
        b_del = PushButton(FIF.DELETE, 'Hapus Selesai', action_card)
        b_del.clicked.connect(self.delete_completed)
        action_layout.addWidget(b_del)
        b_sheet = PushButton(FIF.DOCUMENT, 'Buka Spreadsheet', action_card)
        b_sheet.clicked.connect(self.open_spreadsheet)
        action_layout.addWidget(b_sheet)
        right_layout.addWidget(action_card)
        right_layout.addStretch(1)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([780, 420])
        layout.addWidget(splitter, 1)

    # ---------------- helpers ----------------

    def _set_date_offset(self, days: int):
        set_picker_date(self.date_picker, QDate.currentDate().addDays(days))
        self.no_deadline_cb.setChecked(False)

    @staticmethod
    def _parse_dl(text):
        try:
            parts = (text or '').strip().split('/')
            if len(parts) == 3:
                return datetime.date(int(parts[2]), int(parts[1]), int(parts[0]))
        except Exception:
            pass
        return None

    def _set_form_status(self, text):
        self.form_status_var.setText(text)

    # ---------------- ambil data ----------------

    def refresh_from_sheet(self):
        if self.is_busy:
            return
        self.is_busy = True
        self._set_form_status('Memuat data dari Spreadsheet...')
        threading.Thread(target=self._fetch_csv_thread, daemon=True).start()

    def _fetch_csv_thread(self):
        # Pakai endpoint export + gid (data selalu fresh; gviz/tq bisa menyajikan cache lama
        # sehingga kolom Deadline dari item yang baru ditambahkan terlihat kosong)
        url = (f"https://docs.google.com/spreadsheets/d/{STUDYLOG_SPREADSHEET_ID}"
               f"/export?format=csv&gid={STUDYLOG_SHEET_GID_TODO}")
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
                reader = csv.reader(io.StringIO(content))
                rows = list(reader)
                if len(rows) > 1:
                    header = [c.strip().lower() for c in rows[0]]
                    has_dl = 'deadline' in header
                    dl_col = header.index('deadline') if has_dl else -1
                    stat_col = header.index('status') if 'status' in header else (7 if len(rows[1]) >= 9 else 6)
                    done_date_col = (header.index('tanggal selesai')
                                     if 'tanggal selesai' in header
                                     else (8 if len(rows[1]) >= 9 else 7))
                    for row in rows[1:]:
                        if len(row) >= 6 and row[0].strip():
                            if has_dl and dl_col < len(row):
                                dl_val = row[dl_col].strip()
                            elif len(row) >= 9:
                                dl_val = row[6].strip()
                            else:
                                dl_val = '-'
                            status_val = row[stat_col].strip() if stat_col < len(row) else '0'
                            done_date_val = row[done_date_col].strip() if done_date_col < len(row) else ''
                            items.append({
                                'id': row[0].strip(),
                                'tanggal': row[1].strip() if len(row) > 1 else '',
                                'judul': row[2].strip() if len(row) > 2 else '',
                                'detail': row[3].strip() if len(row) > 3 else '',
                                'kategori': row[4].strip() if len(row) > 4 else 'Kuliah',
                                'prioritas': row[5].strip() if len(row) > 5 else 'Sedang',
                                'deadline': dl_val if dl_val else '-',
                                'status': status_val if status_val else '0',
                                'tanggal_selesai': done_date_val,
                            })
        except Exception as e:
            err = str(e)
        ui_call(lambda: self._on_csv_loaded(items, err))

    def _on_csv_loaded(self, items, error):
        self.is_busy = False
        if error:
            self._set_form_status(f'Gagal memuat: {error[:80]}')
            return
        self.todo_items = items
        self._populate_tableview()
        self._update_stats()
        self._set_form_status(f'{len(items)} item dimuat dari Spreadsheet.')

    # ---------------- tabel & filter ----------------

    def _apply_filters(self, items):
        filtered = items[:]
        f_status = self.filter_status_cb.currentText()
        if f_status == 'Belum Selesai':
            filtered = [i for i in filtered if str(i['status']) != '1']
        elif f_status == 'Sudah Selesai':
            filtered = [i for i in filtered if str(i['status']) == '1']
        f_kat = self.filter_kategori_cb.currentText()
        if f_kat != 'Semua':
            filtered = [i for i in filtered if i['kategori'].lower() == f_kat.lower()]
        f_pri = self.filter_prioritas_cb.currentText()
        if f_pri != 'Semua':
            filtered = [i for i in filtered if i['prioritas'].lower() == f_pri.lower()]
        return filtered

    def _populate_tableview(self, *_):
        self.table.setRowCount(0)
        filtered = self._apply_filters(self.todo_items)
        if not filtered:
            self._update_stats()
            return
        t = self.app.theme.tokens()
        today = datetime.date.today()
        self.table.setRowCount(len(filtered))
        for r, item in enumerate(filtered):
            is_done = str(item['status']) == '1'
            status_text = 'Selesai' if is_done else 'Belum'
            pri = (item.get('prioritas') or 'Sedang').strip()
            dl_str = item.get('deadline', '-') or '-'
            dl_date = self._parse_dl(dl_str)
            is_overdue = (not is_done) and dl_date is not None and dl_date < today

            cells = [
                status_text,
                item['id'],
                item['judul'],
                dl_str,
                item['kategori'],
                pri,
            ]
            for c, val in enumerate(cells):
                cell = QTableWidgetItem(str(val))
                if is_done:
                    cell.setForeground(QColor(t['text_muted']))
                if c == 0:
                    cell.setForeground(QColor(t['success'] if is_done else t['text_secondary']))
                if c == 3 and is_overdue:
                    cell.setForeground(QColor(t['danger']))
                    cell.setText(f'Lewat: {dl_str}')
                if c == 5 and not is_done:
                    if pri.lower() == 'tinggi':
                        cell.setForeground(QColor(t['danger']))
                    elif pri.lower() == 'rendah':
                        cell.setForeground(QColor(t['success']))
                self.table.setItem(r, c, cell)
        self._update_stats()

    def _update_stats(self):
        total = len(self.todo_items)
        done = sum(1 for i in self.todo_items if str(i['status']) == '1')
        pending = total - done
        high_pending = sum(1 for i in self.todo_items
                           if str(i['status']) != '1' and 'tinggi' in i.get('prioritas', '').lower())
        overdue_count = 0
        today = datetime.date.today()
        for i in self.todo_items:
            if str(i['status']) != '1':
                dl = self._parse_dl(i.get('deadline', ''))
                if dl and dl < today:
                    overdue_count += 1
        lines = [
            f'Total: {total}',
            f'Selesai: {done}',
            f'Belum: {pending}',
            f'Prioritas Tinggi (belum): {high_pending}',
        ]
        if overdue_count:
            lines.append(f'Lewat Deadline: {overdue_count}')
        self.stats_label.setText('\n'.join(lines))

    # ---------------- interaksi ----------------

    def _find_item(self, item_id):
        for item in self.todo_items:
            if str(item['id']) == str(item_id):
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
        pri = item.get('prioritas', 'Sedang')
        status_text = 'Sudah Selesai' if str(item['status']) == '1' else 'Belum Selesai'
        dl = item.get('deadline', '-') or '-'
        tgl_selesai = f"   Selesai: {item['tanggal_selesai']}" if item.get('tanggal_selesai') else ''
        info = (
            f"ID {item['id']} · {item['judul']}\n"
            f"Kategori: {item['kategori']}   Prioritas: {pri}   Deadline: {dl}\n"
            f"Dibuat: {item['tanggal']}   Status: {status_text}{tgl_selesai}"
        )
        self.detail_info_lbl.setText(info)
        detail = item.get('detail', '') or '(Tidak ada detail/keterangan)'
        self.detail_text.setPlainText(f'Detail:\n{detail}')

    def _on_double_clicked(self, row, _col):
        id_cell = self.table.item(row, 1)
        if id_cell is None:
            return
        item = self._find_item(id_cell.text())
        if item:
            new_status = '0' if str(item['status']) == '1' else '1'
            label = 'Selesai' if new_status == '1' else 'Belum'
            self._send_todo_command(f"/donetodo {item['id']},{new_status}",
                                    f"Status ID {item['id']} → {label}")

    def _on_context_menu(self, pos):
        index = self.table.indexAt(pos)
        if not index.isValid():
            return
        row = index.row()
        id_cell = self.table.item(row, 1)
        if id_cell is None:
            return
        item_id = id_cell.text()
        target = self._find_item(item_id)
        if not target:
            return
        self.table.selectRow(row)
        menu = RoundMenu(parent=self)
        if str(target['status']) == '1':
            menu.addAction(Action(FIF.CANCEL, 'Tandai Belum Selesai',
                                  triggered=lambda checked=False: self._send_todo_command(
                                      f'/donetodo {item_id},0', f'Status ID {item_id} → Belum')))
        else:
            menu.addAction(Action(FIF.COMPLETED, 'Tandai Selesai',
                                  triggered=lambda checked=False: self._send_todo_command(
                                      f'/donetodo {item_id},1', f'Status ID {item_id} → Selesai')))
        menu.addSeparator()
        menu.addAction(Action(FIF.EDIT, 'Edit Judul, Detail & Deadline',
                              triggered=lambda checked=False: self._edit_item_dialog(target)))
        menu.addSeparator()
        for p in self.PRIORITIES:
            menu.addAction(Action(FIF.TAG, f'Prioritas: {p}',
                                  triggered=lambda checked=False, p=p: self._send_todo_command(
                                      f'/editpritodo {item_id},{p}', f'Prioritas ID {item_id} → {p}')))
        menu.addSeparator()
        menu.addAction(Action(FIF.DELETE, 'Hapus Item',
                              triggered=lambda checked=False: self._confirm_delete(item_id, target['judul'])))
        try:
            menu.exec(self.table.viewport().mapToGlobal(pos))
        except Exception:
            pass

    def _edit_item_dialog(self, item):
        dialog = QDialog(self)
        dialog.setWindowTitle('Edit Item To-Do')
        dialog.resize(520, 380)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        layout.addWidget(StrongBodyLabel('Judul', dialog))
        judul_edit = LineEdit(dialog)
        judul_edit.setText(item.get('judul', ''))
        layout.addWidget(judul_edit)

        layout.addWidget(StrongBodyLabel('Deadline', dialog))
        dl_row = QHBoxLayout()
        old_dl = item.get('deadline', '') if item.get('deadline') != '-' else ''
        picker = create_date_picker(old_dl, default_offset=1)
        dl_row.addWidget(picker)
        no_dl_cb = CheckBox('Tanpa deadline', dialog)
        no_dl_cb.setChecked(not old_dl)
        dl_row.addWidget(no_dl_cb)
        dl_row.addStretch(1)
        layout.addLayout(dl_row)

        layout.addWidget(StrongBodyLabel('Detail / Keterangan', dialog))
        detail_edit = TextEdit(dialog)
        detail_edit.setPlainText(item.get('detail', ''))
        layout.addWidget(detail_edit, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = PushButton('Batal', dialog)
        cancel_btn.clicked.connect(dialog.reject)
        btn_row.addWidget(cancel_btn)
        save_btn = PrimaryPushButton('Simpan Perubahan', dialog)
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

        def on_save():
            new_judul = judul_edit.text().strip()
            if not new_judul:
                QMessageBox.warning(dialog, 'Judul Kosong', 'Judul tidak boleh kosong.')
                return
            new_detail = detail_edit.toPlainText().strip()
            new_dl = '-' if no_dl_cb.isChecked() else (picker_text(picker) or '-')
            cmd = f"/edittodo {item['id']}|||{new_judul}|||{new_detail}|||{new_dl}"
            dialog.accept()
            self._send_todo_command(cmd, f"Edit ID {item['id']}")

        save_btn.clicked.connect(on_save)
        dialog.exec()

    def _confirm_delete(self, item_id, judul):
        reply = QMessageBox.question(
            self, 'Hapus Item',
            f'Yakin ingin menghapus item:\n\n"{judul}" (ID: {item_id})?',
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply == QMessageBox.Yes:
            self._send_todo_command(f'/deltodo {item_id}', f'Hapus ID {item_id}')

    # ---------------- form actions ----------------

    def add_todo_item(self):
        if self.is_busy:
            return
        judul = self.judul_edit.text().strip()
        if not judul:
            QMessageBox.warning(self, 'Judul Kosong', 'Silakan isi judul item to-do.')
            self.judul_edit.setFocus()
            return
        detail = self.detail_edit.toPlainText().strip() or '-'
        kategori = self.kategori_cb.currentText()
        prioritas = self.prioritas_cb.currentText()
        deadline = '-' if self.no_deadline_cb.isChecked() else (picker_text(self.date_picker) or '-')
        cmd = f'/addtodo {judul}|||{detail}|||{kategori}|||{prioritas}|||{deadline}'
        self._send_todo_command(cmd, f'Tambah: {judul}')
        self.judul_edit.clear()
        self.detail_edit.clear()
        self.no_deadline_cb.setChecked(False)

    def reset_form(self):
        self.judul_edit.clear()
        self.detail_edit.clear()
        self.no_deadline_cb.setChecked(False)
        self._set_date_offset(1)
        self.kategori_cb.setCurrentText('Kuliah')
        self.prioritas_cb.setCurrentText('Sedang')
        self._set_form_status('Form di-reset.')

    def mark_all_done(self):
        pending = [i for i in self.todo_items if str(i['status']) != '1']
        if not pending:
            QMessageBox.information(self, 'Info', 'Semua item sudah selesai!')
            return
        reply = QMessageBox.question(
            self, 'Centang Semua',
            f'Tandai {len(pending)} item sebagai selesai?',
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply == QMessageBox.Yes:
            self._send_todo_command('/donealltodo', 'Centang semua item')

    def delete_completed(self):
        done = [i for i in self.todo_items if str(i['status']) == '1']
        if not done:
            QMessageBox.information(self, 'Info', 'Tidak ada item selesai untuk dihapus.')
            return
        reply = QMessageBox.question(
            self, 'Hapus Selesai',
            f'Hapus {len(done)} item yang sudah selesai?',
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply == QMessageBox.Yes:
            self._send_todo_command('/deldonetodos', f'Hapus {len(done)} item selesai')

    def open_spreadsheet(self):
        webbrowser.open(f'https://docs.google.com/spreadsheets/d/{STUDYLOG_SPREADSHEET_ID}/edit')

    # ---------------- kirim perintah ----------------

    def _send_todo_command(self, cmd: str, summary: str):
        if self.is_busy:
            return
        self.is_busy = True
        self._set_form_status(f'{summary}...')
        threading.Thread(target=self._send_thread, args=(cmd, summary), daemon=True).start()

    def _send_thread(self, cmd_text: str, summary: str):
        payload = {
            'message': {
                'chat': {'id': TODO_CHAT_ID},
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
        reply = ''
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=25) as resp:
                if resp.status == 200:
                    resp_str = resp.read().decode('utf-8', errors='ignore')
                    try:
                        res_json = json.loads(resp_str)
                        if isinstance(res_json, dict):
                            if res_json.get('status') == 'error':
                                success = False
                                err_msg = str(res_json.get('reply', 'Error dari Apps Script'))
                            else:
                                success = True
                                reply = str(res_json.get('reply', ''))
                        else:
                            success = True
                    except Exception:
                        stripped = resp_str.strip()
                        if stripped.startswith('Error') or stripped.startswith('❌'):
                            success = False
                            err_msg = stripped
                        else:
                            success = True
                else:
                    err_msg = f'HTTP {resp.status}'
        except Exception as e:
            err_msg = str(e)
        ui_call(lambda: self._on_send_done(success, err_msg, summary, reply))

    def _on_send_done(self, success, err_msg, summary, reply):
        self.is_busy = False
        if success:
            self._set_form_status(f'{summary} — berhasil.')
            self.add_btn.setEnabled(True)
            QTimer.singleShot(600, self.refresh_from_sheet)
        else:
            self._set_form_status(f'Gagal: {err_msg[:60]}')
            self.add_btn.setEnabled(True)
            QMessageBox.critical(self, 'Gagal', f'Terjadi kesalahan:\n{err_msg}')
