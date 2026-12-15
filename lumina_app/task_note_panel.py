"""Halaman Tugas & Catat (PySide6 + Fluent Widgets)."""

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
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QSplitter,
    QTableWidgetItem, QAbstractItemView, QMessageBox, QHeaderView,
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

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.is_sending = False
        self._tugas_items = []
        self._tugas_board = []
        self._tugas_loading = False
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

        # ===== KIRI: FORM =====
        form_card = SimpleCardWidget(splitter)
        form_layout = QVBoxLayout(form_card)
        form_layout.setContentsMargins(16, 14, 16, 14)
        form_layout.setSpacing(8)
        form_layout.addWidget(StrongBodyLabel('Formulir Input', form_card))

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

        matkul_row = QHBoxLayout()
        matkul_row.setSpacing(8)
        matkul_row.addWidget(BodyLabel('Mata Kuliah', form_card), 0)
        self.matkul_cb = EditableComboBox(form_card)
        self.matkul_cb.addItems(self.MATKUL_LIST)
        matkul_row.addWidget(self.matkul_cb, 1)
        form_layout.addLayout(matkul_row)

        jenis_row = QHBoxLayout()
        jenis_row.setSpacing(8)
        jenis_row.addWidget(BodyLabel('Jenis Pelajaran', form_card))
        self.jenis_cb = ComboBox(form_card)
        self.jenis_cb.addItems(['Teori', 'Praktek'])
        jenis_row.addWidget(self.jenis_cb)
        jenis_row.addStretch(1)
        form_layout.addLayout(jenis_row)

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
        form_layout.addWidget(self.msg_edit, 1)

        action_row = QHBoxLayout()
        action_row.setSpacing(6)
        self.submit_btn = PrimaryPushButton('Kirim ke Spreadsheet & Telegram', form_card)
        self.submit_btn.clicked.connect(self.submit_data)
        action_row.addWidget(self.submit_btn)
        self.clear_btn = PushButton('Bersihkan Form', form_card)
        self.clear_btn.clicked.connect(self.clear_form)
        action_row.addWidget(self.clear_btn)
        self.status_var = CaptionLabel('Siap mencatat.', form_card)
        action_row.addWidget(self.status_var, 1)
        form_layout.addLayout(action_row)

        # ===== KANAN: QUICK + BOARD + LOG =====
        right = QWidget(splitter)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)

        quick_card = SimpleCardWidget(right)
        quick_layout = QVBoxLayout(quick_card)
        quick_layout.setContentsMargins(14, 10, 14, 12)
        quick_layout.setSpacing(6)
        quick_layout.addWidget(StrongBodyLabel('Presensi & Bot', quick_card))
        grid = QGridLayout()
        grid.setSpacing(6)
        b_absen = PushButton(FIF.DATE_TIME, 'Absen Masuk', quick_card)
        b_absen.clicked.connect(lambda: self.send_quick_command('/absen'))
        grid.addWidget(b_absen, 0, 0)
        b_pulang = PushButton(FIF.HOME, 'Absen Pulang', quick_card)
        b_pulang.clicked.connect(lambda: self.send_quick_command('/pulang'))
        grid.addWidget(b_pulang, 0, 1)
        b_cek = PushButton(FIF.SYNC, 'Cek Tugas', quick_card)
        b_cek.clicked.connect(lambda: self.send_quick_command('/gettugas'))
        grid.addWidget(b_cek, 1, 0)
        b_sheet = PushButton(FIF.DOCUMENT, 'Buka Spreadsheet', quick_card)
        b_sheet.clicked.connect(self.open_google_sheet)
        grid.addWidget(b_sheet, 1, 1)
        quick_layout.addLayout(grid)
        right_layout.addWidget(quick_card)

        board_card = SimpleCardWidget(right)
        board_layout = QVBoxLayout(board_card)
        board_layout.setContentsMargins(14, 10, 14, 12)
        board_layout.setSpacing(6)

        board_head = QHBoxLayout()
        board_head.setSpacing(6)
        board_head.addWidget(StrongBodyLabel('Status & Riwayat Tugas', board_card))
        board_head.addWidget(CaptionLabel('Klik 2x: Belum → Sudah, Sudah → Belum', board_card))
        board_head.addStretch(1)
        self.tugas_status_var = CaptionLabel('Memuat...', board_card)
        board_head.addWidget(self.tugas_status_var)
        self.refresh_tugas_btn = PushButton(FIF.SYNC, 'Muat Ulang', board_card)
        self.refresh_tugas_btn.clicked.connect(self.refresh_tugas)
        board_head.addWidget(self.refresh_tugas_btn)
        board_layout.addLayout(board_head)

        self.tugas_table = TableWidget(board_card)
        self.tugas_table.setColumnCount(2)
        self.tugas_table.setHorizontalHeaderLabels(['Belum', 'Sudah'])
        self.tugas_table.verticalHeader().setVisible(False)
        self.tugas_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tugas_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tugas_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tugas_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tugas_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tugas_table.cellDoubleClicked.connect(self._on_tugas_cell_double_clicked)
        self.tugas_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tugas_table.customContextMenuRequested.connect(self._on_tugas_context_menu)
        self.tugas_table.setMinimumHeight(150)
        board_layout.addWidget(self.tugas_table, 1)

        log_head = QHBoxLayout()
        log_head.addWidget(CaptionLabel('Riwayat Aktivitas', board_card))
        log_head.addStretch(1)
        clear_log_btn = PushButton('Bersihkan', board_card)
        clear_log_btn.clicked.connect(self.clear_log)
        log_head.addWidget(clear_log_btn)
        board_layout.addLayout(log_head)

        self.log_text = PlainTextEdit(board_card)
        self.log_text.setReadOnly(True)
        self.log_text.setFixedHeight(105)
        self.log_text.setPlainText('Riwayat aktivitas dan respon server akan tampil di sini...')
        board_layout.addWidget(self.log_text)
        right_layout.addWidget(board_card, 1)

        splitter.addWidget(form_card)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([560, 620])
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

    # ---------------- daftar tugas (Belum / Sudah) ----------------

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
        self._populate_tugas_board()
        belum = sum(1 for i in items if str(i['status']) != '1')
        sudah = len(items) - belum
        self.tugas_status_var.setText(f'{belum} belum · {sudah} sudah')

    @staticmethod
    def _format_tugas_cell(item):
        if not item:
            return ''
        matkul = item.get('matkul') or 'Tugas'
        ket = re.sub(r'\s+', ' ', item.get('keterangan') or '').strip()
        if len(ket) > 40:
            ket = ket[:37] + '...'
        dl = item.get('deadline') or ''
        text = f"[{item.get('id', '?')}] {matkul}"
        if ket:
            text += f" - {ket}"
        if dl:
            text += f" ({dl})"
        return text

    def _populate_tugas_board(self):
        belum = [i for i in self._tugas_items if str(i['status']) != '1']
        sudah = [i for i in self._tugas_items if str(i['status']) == '1']
        self._tugas_board = []
        rows = max(len(belum), len(sudah))
        self.tugas_table.setRowCount(rows)
        for idx in range(rows):
            b_item = belum[idx] if idx < len(belum) else None
            s_item = sudah[idx] if idx < len(sudah) else None
            self._tugas_board.append((b_item, s_item))
            for col, item in ((0, b_item), (1, s_item)):
                text = self._format_tugas_cell(item)
                cell = QTableWidgetItem(text)
                if item:
                    tip = (f"[{item.get('id', '')}] {item.get('matkul', '')}\n"
                           f"Deadline: {item.get('deadline', '')}\n"
                           f"{item.get('keterangan', '')}")
                    cell.setToolTip(tip)
                self.tugas_table.setItem(idx, col, cell)

    def _board_item(self, row, col):
        try:
            b_item, s_item = self._tugas_board[row]
        except (IndexError, TypeError):
            return None
        return b_item if col == 0 else s_item

    def _on_tugas_cell_double_clicked(self, row, col):
        item = self._board_item(row, col)
        if not item:
            return
        new_status = '0' if str(item.get('status')) == '1' else '1'
        self._update_tugas_status(item, new_status)

    def _on_tugas_context_menu(self, pos):
        index = self.tugas_table.indexAt(pos)
        if not index.isValid():
            return
        item = self._board_item(index.row(), index.column())
        if not item:
            return
        menu = RoundMenu(parent=self)
        menu.addAction(Action(FIF.COMPLETED, 'Tandai Sudah',
                              triggered=lambda checked=False: self._update_tugas_status(item, '1')))
        menu.addAction(Action(FIF.CANCEL, 'Tandai Belum',
                              triggered=lambda checked=False: self._update_tugas_status(item, '0')))
        try:
            menu.exec(self.tugas_table.viewport().mapToGlobal(pos))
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
                    self._populate_tugas_board()
                    belum = sum(1 for i in self._tugas_items if str(i['status']) != '1')
                    sudah = len(self._tugas_items) - belum
                    self.tugas_status_var.setText(f'{belum} belum · {sudah} sudah')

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
