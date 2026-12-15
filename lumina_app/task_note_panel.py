"""Panel Pencatat Tugas & Catatan Kuliah (integrasi StudyLog Apps Script & Telegram)."""

import io
import re
import csv
import json
import ssl
import datetime
import threading
import urllib.request
import webbrowser

import tkinter as tk
from tkinter import ttk, messagebox

from .constants import (
    STUDYLOG_SPREADSHEET_ID,
    STUDYLOG_APPS_SCRIPT_URL,
    STUDYLOG_CHAT_ID,
)
from .calendar_dialog import CalendarDialog
from .theme import style_text, style_menu


class TaskNotePanel(ttk.Frame):
    """Panel untuk mencatat Tugas & Catatan kuliah langsung ke Google Sheets & Telegram Bot."""
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.is_sending = False
        self._tokens = self.app.theme.tokens()
        self._tugas_items = []
        self._tugas_board = []
        self._tugas_loading = False
        self._build_ui()
        try:
            self.app.theme.register(self._apply_theme)
        except Exception:
            pass
        # Muat daftar tugas dari Spreadsheet setelah panel tampil
        self.after(400, self.refresh_tugas)

    def _apply_theme(self, t):
        self._tokens = t
        style_text(self.msg_text, t, bg_key='surface')
        style_text(self.log_text, t, mono=True, bg_key='surface_alt')

    def _build_ui(self):
        # Header Info
        header = ttk.Frame(self)
        header.pack(fill='x', padx=12, pady=(10, 6))

        title_box = ttk.Frame(header)
        title_box.pack(side='left', fill='x', expand=True)

        ttk.Label(title_box, text='Pencatat Tugas & Catatan Kuliah', style='PanelTitle.TLabel').pack(anchor='w')
        ttk.Label(title_box, text='Data otomatis tersimpan ke Google Spreadsheet & notifikasi dikirim ke Telegram.', style='Subtitle.TLabel').pack(anchor='w')

        # PanedWindow: Kiri Form Input, Kanan Menu Cepat & Riwayat
        paned = ttk.PanedWindow(self, orient='horizontal')
        paned.pack(fill='both', expand=True, padx=12, pady=(0, 10))

        # ==========================================
        # PANEL KIRI: FORM INPUT
        # ==========================================
        form_frame = ttk.LabelFrame(paned, text='Formulir Input')
        paned.add(form_frame, weight=3)

        form_pad = {'padx': 14, 'pady': 6}

        # 1. Pilihan Mode: Tugas vs Catatan
        type_row = ttk.Frame(form_frame)
        type_row.pack(fill='x', **form_pad)

        ttk.Label(type_row, text='Pilih Kategori:', font=('Segoe UI', 10, 'bold'), width=16, anchor='w').pack(side='left')
        self.mode_var = tk.StringVar(value='tugas')

        rb_tugas = ttk.Radiobutton(type_row, text='Tugas Kuliah', value='tugas', variable=self.mode_var, command=self._on_mode_change)
        rb_tugas.pack(side='left', padx=(0, 16))

        rb_catat = ttk.Radiobutton(type_row, text='Catatan / Materi', value='catat', variable=self.mode_var, command=self._on_mode_change)
        rb_catat.pack(side='left')

        # Separator
        ttk.Separator(form_frame, orient='horizontal').pack(fill='x', padx=14, pady=4)

        # 2. Mata Kuliah
        matkul_row = ttk.Frame(form_frame)
        matkul_row.pack(fill='x', **form_pad)

        ttk.Label(matkul_row, text='Mata Kuliah:', width=16, anchor='w').pack(side='left')
        self.matkul_var = tk.StringVar()
        self.matkul_entry = ttk.Combobox(matkul_row, textvariable=self.matkul_var, width=32)
        self.matkul_entry['values'] = [
            'Sistem Cerdas', 'Mobile Robot', 'PLC 2', 'CNC & CAD/CAM',
            'Internet of Things', 'Desain Mekatronika'
        ]
        self.matkul_entry.pack(side='left', fill='x', expand=True)

        # 3. Jenis (Praktek / Teori)
        jenis_row = ttk.Frame(form_frame)
        jenis_row.pack(fill='x', **form_pad)

        ttk.Label(jenis_row, text='Jenis Pelajaran:', width=16, anchor='w').pack(side='left')
        self.jenis_var = tk.StringVar(value='Teori')
        self.jenis_cb = ttk.Combobox(jenis_row, textvariable=self.jenis_var, values=['Teori', 'Praktek'], width=20, state='readonly')
        self.jenis_cb.pack(side='left')

        # 4. Deadline (Hanya muncul saat mode Tugas)
        self.deadline_row = ttk.Frame(form_frame)
        self.deadline_row.pack(fill='x', **form_pad)

        ttk.Label(self.deadline_row, text='Deadline (Tgl):', width=16, anchor='w').pack(side='left')
        self.deadline_var = tk.StringVar()
        self.deadline_entry = ttk.Entry(self.deadline_row, textvariable=self.deadline_var, width=13)
        self.deadline_entry.pack(side='left', padx=(0, 4))
        self.deadline_entry.bind('<Double-Button-1>', lambda e: self.open_calendar())

        # Tombol Buka Kalender
        ttk.Button(self.deadline_row, text='Kalender', style='Secondary.TButton', command=self.open_calendar).pack(side='left', padx=(0, 6))

        # Tombol Preset Tanggal Cepat
        ttk.Button(self.deadline_row, text='Besok', style='Ghost.TButton', command=lambda: self._set_deadline_offset(1)).pack(side='left', padx=2)
        ttk.Button(self.deadline_row, text='+3 Hari', style='Ghost.TButton', command=lambda: self._set_deadline_offset(3)).pack(side='left', padx=2)
        ttk.Button(self.deadline_row, text='+7 Hari', style='Ghost.TButton', command=lambda: self._set_deadline_offset(7)).pack(side='left', padx=2)

        # Set default deadline ke besok
        self._set_deadline_offset(1)

        # 5. Keterangan / Pesan
        msg_row = ttk.Frame(form_frame)
        msg_row.pack(fill='both', expand=True, **form_pad)

        self.msg_lbl = ttk.Label(msg_row, text='Keterangan Tugas:', width=16, anchor='nw')
        self.msg_lbl.pack(side='left', anchor='nw', pady=(4, 0))

        text_container = ttk.Frame(msg_row)
        text_container.pack(side='left', fill='both', expand=True)

        msg_scroll = ttk.Scrollbar(text_container, orient='vertical')
        msg_scroll.pack(side='right', fill='y')

        self.msg_text = tk.Text(
            text_container,
            wrap='word',
            font=('Segoe UI', 10),
            height=6,
            yscrollcommand=msg_scroll.set
        )
        msg_scroll.config(command=self.msg_text.yview)
        self.msg_text.pack(fill='both', expand=True)

        # 6. Tombol Aksi & Status
        action_row = ttk.Frame(form_frame)
        action_row.pack(fill='x', padx=14, pady=(8, 12))

        self.submit_btn = ttk.Button(
            action_row,
            text='Kirim ke Spreadsheet & Telegram',
            style='Primary.TButton',
            command=self.submit_data
        )
        self.submit_btn.pack(side='left', padx=(0, 8))

        self.clear_btn = ttk.Button(
            action_row,
            text='Bersihkan Form',
            style='Secondary.TButton',
            command=self.clear_form
        )
        self.clear_btn.pack(side='left', padx=(0, 10))

        self.status_var = tk.StringVar(value='Siap mencatat.')
        self.status_lbl = ttk.Label(action_row, textvariable=self.status_var, style='StatusMuted.TLabel')
        self.status_lbl.pack(side='left', fill='x', expand=True)

        # ==========================================
        # PANEL KANAN: MENU CEPAT & LOG RIWAYAT
        # ==========================================
        side_frame = ttk.LabelFrame(paned, text='Menu Cepat & Riwayat')
        paned.add(side_frame, weight=2)

        # Quick Actions
        quick_box = ttk.LabelFrame(side_frame, text='Presensi & Bot')
        quick_box.pack(fill='x', padx=10, pady=(6, 6))

        btn_grid = ttk.Frame(quick_box)
        btn_grid.pack(fill='x', padx=6, pady=6)

        ttk.Button(btn_grid, text='Absen Masuk', style='Secondary.TButton', command=lambda: self.send_quick_command('/absen')).grid(row=0, column=0, sticky='ew', padx=3, pady=3)
        ttk.Button(btn_grid, text='Absen Pulang', style='Secondary.TButton', command=lambda: self.send_quick_command('/pulang')).grid(row=0, column=1, sticky='ew', padx=3, pady=3)
        ttk.Button(btn_grid, text='Cek Tugas', style='Secondary.TButton', command=lambda: self.send_quick_command('/gettugas')).grid(row=1, column=0, sticky='ew', padx=3, pady=3)
        ttk.Button(btn_grid, text='Buka Spreadsheet', style='Secondary.TButton', command=self.open_google_sheet).grid(row=1, column=1, sticky='ew', padx=3, pady=3)

        btn_grid.columnconfigure(0, weight=1)
        btn_grid.columnconfigure(1, weight=1)

        # ==========================================
        # Status & Riwayat Tugas (kolom Sudah / Belum + log aktivitas)
        # ==========================================
        board_box = ttk.LabelFrame(side_frame, text='Status & Riwayat Tugas')
        board_box.pack(fill='both', expand=True, padx=10, pady=(0, 8))

        board_toolbar = ttk.Frame(board_box)
        board_toolbar.pack(fill='x', padx=6, pady=(4, 2))
        ttk.Label(board_toolbar, text='Klik 2x: Belum → Sudah, Sudah → Belum', style='Muted.TLabel').pack(side='left')
        self.tugas_status_var = tk.StringVar(value='Memuat...')
        ttk.Label(board_toolbar, textvariable=self.tugas_status_var, style='StatusMuted.TLabel').pack(side='left', padx=(8, 0))
        self.refresh_tugas_btn = ttk.Button(
            board_toolbar, text='Muat Ulang', style='Secondary.TButton',
            command=self.refresh_tugas)
        self.refresh_tugas_btn.pack(side='right')

        board_frame = ttk.Frame(board_box)
        board_frame.pack(fill='both', expand=True, padx=6, pady=(2, 4))

        self.tugas_tree = ttk.Treeview(
            board_frame,
            columns=('belum', 'sudah'),
            show='headings',
            selectmode='browse',
            height=6,
        )
        self.tugas_tree.heading('belum', text='Belum')
        self.tugas_tree.heading('sudah', text='Sudah')
        self.tugas_tree.column('belum', width=165, minwidth=110, anchor='w')
        self.tugas_tree.column('sudah', width=165, minwidth=110, anchor='w')

        tugas_scroll = ttk.Scrollbar(board_frame, orient='vertical', command=self.tugas_tree.yview)
        self.tugas_tree.configure(yscrollcommand=tugas_scroll.set)
        self.tugas_tree.pack(side='left', fill='both', expand=True)
        tugas_scroll.pack(side='right', fill='y')

        self.tugas_tree.bind('<Double-1>', self._on_tugas_double_click)
        self.tugas_tree.bind('<Button-3>', self._on_tugas_right_click)

        ttk.Separator(board_box, orient='horizontal').pack(fill='x', padx=6, pady=(2, 0))

        log_toolbar = ttk.Frame(board_box)
        log_toolbar.pack(fill='x', padx=6, pady=(2, 0))
        ttk.Label(log_toolbar, text='Riwayat Aktivitas', style='Muted.TLabel').pack(side='left')
        ttk.Button(log_toolbar, text='Bersihkan', style='Ghost.TButton', command=self.clear_log).pack(side='right')

        log_scroll = ttk.Scrollbar(board_box, orient='vertical')
        log_scroll.pack(side='right', fill='y', padx=(0, 4), pady=(2, 4))

        self.log_text = tk.Text(
            board_box,
            wrap='word',
            font=('Consolas', 9),
            height=4,
            yscrollcommand=log_scroll.set
        )
        log_scroll.config(command=self.log_text.yview)
        self.log_text.pack(fill='x', padx=(4, 0), pady=(2, 4))
        self.log_text.insert('end', 'Riwayat aktivitas dan respon server akan tampil di sini...\n')
        self.log_text.configure(state='disabled')

    def open_calendar(self):
        """Membuka popup kalender untuk memilih tanggal deadline."""
        initial = self.deadline_var.get().strip()
        CalendarDialog(self, self.deadline_var, initial_date=initial)

    def _on_mode_change(self):
        mode = self.mode_var.get()
        if mode == 'tugas':
            self.deadline_row.pack(fill='x', padx=14, pady=6, after=self.jenis_cb.master)
            self.msg_lbl.configure(text='Keterangan Tugas:')
            self.submit_btn.configure(text='Simpan Tugas Baru')
        else:
            self.deadline_row.pack_forget()
            self.msg_lbl.configure(text='Isi Catatan:')
            self.submit_btn.configure(text='Simpan Catatan Baru')

    def _set_deadline_offset(self, days: int):
        target_date = datetime.date.today() + datetime.timedelta(days=days)
        self.deadline_var.set(target_date.strftime('%d/%m/%Y'))

    def clear_form(self):
        self.matkul_var.set('')
        self.jenis_var.set('Teori')
        self._set_deadline_offset(1)
        self.msg_text.delete('1.0', 'end')
        self.status_var.set('Formulir dibersihkan.')

    def clear_log(self):
        self.log_text.configure(state='normal')
        self.log_text.delete('1.0', 'end')
        self.log_text.insert('end', 'Log dibersihkan.\n')
        self.log_text.configure(state='disabled')

    def _append_log(self, text: str):
        now_str = datetime.datetime.now().strftime('%H:%M:%S')
        self.log_text.configure(state='normal')
        # Jika teks multi-baris, buat format rapi
        if '\n' in text:
            self.log_text.insert('end', f'[{now_str}]\n{text}\n\n')
        else:
            self.log_text.insert('end', f'[{now_str}] {text}\n')
        self.log_text.see('end')
        self.log_text.configure(state='disabled')

    def submit_data(self):
        if self.is_sending:
            return

        mode = self.mode_var.get()
        matkul = self.matkul_var.get().strip()
        jenis = self.jenis_var.get().strip()
        pesan = self.msg_text.get('1.0', 'end').strip()

        if not matkul:
            messagebox.showwarning('Mata Kuliah Kosong', 'Silakan isi nama Mata Kuliah terlebih dahulu.', parent=self)
            self.matkul_entry.focus_set()
            return

        if not pesan:
            prompt_name = 'Keterangan Tugas' if mode == 'tugas' else 'Isi Catatan'
            messagebox.showwarning('Pesan Kosong', f'Silakan isi {prompt_name}.', parent=self)
            self.msg_text.focus_set()
            return

        if mode == 'tugas':
            deadline = self.deadline_var.get().strip()
            if not deadline:
                messagebox.showwarning('Deadline Kosong', 'Silakan isi tanggal deadline (contoh: 25/09/2026).', parent=self)
                self.deadline_entry.focus_set()
                return
            cmd = f"/tugas {matkul}, {jenis}, {deadline}, {pesan}"
            summary_desc = f"Tugas: {matkul} ({jenis}) - DL: {deadline}"
        else:
            cmd = f"/catat {matkul}, {jenis}, {pesan}"
            summary_desc = f"Catatan: {matkul} ({jenis})"

        self.is_sending = True
        self.submit_btn.configure(state='disabled')
        self.status_var.set('Mengirim ke Google Sheets & Telegram...')

        t = threading.Thread(target=self._send_command_thread, args=(cmd, summary_desc, True), daemon=True)
        t.start()

    # ==========================================
    # DAFTAR TUGAS (kolom Belum / Sudah)
    # ==========================================

    def refresh_tugas(self):
        """Muat ulang daftar tugas dari sheet Tugas (background thread)."""
        if self._tugas_loading:
            return
        self._tugas_loading = True
        self.tugas_status_var.set('Memuat data...')
        threading.Thread(target=self._fetch_tugas_thread, daemon=True).start()

    def _fetch_tugas_thread(self):
        url = f"https://docs.google.com/spreadsheets/d/{STUDYLOG_SPREADSHEET_ID}/gviz/tq?tqx=out:csv&sheet=Tugas"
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

        try:
            self.after(0, self._on_tugas_loaded, items, err)
        except Exception:
            pass

    def _on_tugas_loaded(self, items, err):
        self._tugas_loading = False
        if err:
            self.tugas_status_var.set('Gagal memuat data tugas')
            self._append_log(f'Gagal memuat daftar tugas: {err}')
            return
        self._tugas_items = items
        self._populate_tugas_board()
        belum = sum(1 for i in items if str(i['status']) != '1')
        sudah = len(items) - belum
        self.tugas_status_var.set(f'{belum} belum · {sudah} sudah')

    @staticmethod
    def _format_tugas_cell(item):
        if not item:
            return ''
        matkul = item.get('matkul') or 'Tugas'
        ket = re.sub(r'\s+', ' ', item.get('keterangan') or '').strip()
        if len(ket) > 42:
            ket = ket[:39] + '...'
        dl = item.get('deadline') or ''
        text = f"[{item.get('id', '?')}] {matkul}"
        if ket:
            text += f" - {ket}"
        if dl:
            text += f" ({dl})"
        return text

    def _populate_tugas_board(self):
        tree = self.tugas_tree
        tree.delete(*tree.get_children())
        belum = [i for i in self._tugas_items if str(i['status']) != '1']
        sudah = [i for i in self._tugas_items if str(i['status']) == '1']
        self._tugas_board = []
        total_rows = max(len(belum), len(sudah))
        for idx in range(total_rows):
            b_item = belum[idx] if idx < len(belum) else None
            s_item = sudah[idx] if idx < len(sudah) else None
            self._tugas_board.append((b_item, s_item))
            tree.insert('', 'end', iid=str(idx), values=(
                self._format_tugas_cell(b_item),
                self._format_tugas_cell(s_item),
            ))

    def _tugas_item_at(self, event):
        iid = self.tugas_tree.identify_row(event.y)
        col = self.tugas_tree.identify_column(event.x)
        if not iid:
            return None
        try:
            b_item, s_item = self._tugas_board[int(iid)]
        except (ValueError, IndexError):
            return None
        if col == '#1':
            return b_item
        return s_item

    def _on_tugas_double_click(self, event):
        """Double-klik item: Belum -> Sudah (1), Sudah -> Belum (0)."""
        item = self._tugas_item_at(event)
        if not item:
            return
        new_status = '0' if str(item.get('status')) == '1' else '1'
        self._update_tugas_status(item, new_status)

    def _on_tugas_right_click(self, event):
        item = self._tugas_item_at(event)
        if not item:
            return
        iid = self.tugas_tree.identify_row(event.y)
        if iid:
            self.tugas_tree.selection_set(iid)
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label='Tandai Sudah', command=lambda: self._update_tugas_status(item, '1'))
        menu.add_command(label='Tandai Belum', command=lambda: self._update_tugas_status(item, '0'))
        style_menu(menu, self._tokens)
        menu.tk_popup(event.x_root, event.y_root)

    def _update_tugas_status(self, item, new_status):
        """Kirim perintah update status tugas ke Apps Script (/donetugas ID, [1/0])."""
        if self.is_sending:
            return
        task_id = str(item.get('id', '')).strip()
        if not task_id:
            return
        status_label = 'Sudah Selesai (1)' if new_status == '1' else 'Belum Selesai (0)'
        cmd = f"/donetugas {task_id},{new_status}"
        summary_desc = f"Update Status Tugas ID {task_id} -> {status_label}"

        self.is_sending = True
        self.status_var.set(f'Mengupdate status tugas ID {task_id}...')
        self.tugas_status_var.set(f'Mengupdate ID {task_id}...')
        self._append_log(f'Mengirim perintah: {cmd}')

        t = threading.Thread(target=self._send_command_thread, args=(cmd, summary_desc, False), daemon=True)
        t.start()

    def send_quick_command(self, cmd: str):
        if self.is_sending:
            return
        self.is_sending = True
        self.status_var.set(f'Menjalankan perintah {cmd}...')
        self._append_log(f'Mengirim perintah: {cmd}')

        t = threading.Thread(target=self._send_command_thread, args=(cmd, f"Perintah {cmd}", False), daemon=True)
        t.start()

    def _send_command_thread(self, cmd_text: str, summary_desc: str, is_form: bool):
        payload = {
            'message': {
                'chat': {'id': STUDYLOG_CHAT_ID},
                'text': cmd_text,
                'message_id': int(datetime.datetime.now().timestamp())
            }
        }
        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(
            STUDYLOG_APPS_SCRIPT_URL,
            data=data,
            headers={'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0'}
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
                    resp_bytes = resp.read()
                    try:
                        resp_str = resp_bytes.decode('utf-8', errors='ignore')
                        # Coba parse respon JSON bila Apps Script mengembalikan ContentService JSON
                        try:
                            res_json = json.loads(resp_str)
                            if isinstance(res_json, dict) and 'reply' in res_json:
                                returned_reply = str(res_json['reply'])
                        except Exception:
                            # Jika bukan JSON, cek apakah string bukan halaman error HTML
                            if resp_str and '<html' not in resp_str.lower() and '<!doctype' not in resp_str.lower():
                                returned_reply = resp_str
                    except Exception:
                        pass
                else:
                    err_msg = f"HTTP {resp.status}"
        except Exception as e:
            err_msg = str(e)

        self.after(0, self._on_send_finished, success, err_msg, summary_desc, is_form, cmd_text, returned_reply)

    def _on_send_finished(self, success: bool, err_msg: str, summary_desc: str, is_form: bool, cmd_text: str, returned_reply: str):
        self.is_sending = False
        self.submit_btn.configure(state='normal')

        if success:
            self.status_var.set(f'Selesai! ({summary_desc})')

            # Tampilkan respon di Log Riwayat Sesi
            if returned_reply:
                # Bersihkan tag HTML telegram seperti <b>, </b>, <i>, <br>
                clean_reply = re.sub(r'<br\s*/?>', '\n', returned_reply)
                clean_reply = re.sub(r'<[^>]+>', '', clean_reply).strip()
                self._append_log(f"Respon Server:\n{clean_reply}")
            else:
                if cmd_text.startswith('/gettugas'):
                    self._append_log("[Cek Tugas] Perintah berhasil dijalankan ke server dan rekap tugas dikirim ke Telegram bot.")
                elif cmd_text.startswith('/donetugas'):
                    self._append_log(f"{summary_desc} berhasil dikirim ke server.")
                elif cmd_text.startswith('/absen'):
                    self._append_log("[Absen Datang] Permintaan absensi berhasil dikirim ke server & Telegram.")
                elif cmd_text.startswith('/pulang'):
                    self._append_log("[Absen Pulang] Permintaan kepulangan berhasil dikirim ke server & Telegram.")
                else:
                    self._append_log(f"BERHASIL: {summary_desc}")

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
                    self.tugas_status_var.set(f'{belum} belum · {sudah} sudah')

            # Muat ulang daftar tugas setelah aksi yang berhubungan dengan tugas
            if cmd_text.startswith(('/tugas', '/donetugas', '/gettugas')):
                self.after(700, self.refresh_tugas)

            if is_form:
                self.msg_text.delete('1.0', 'end')
                messagebox.showinfo('Berhasil', f'Data berhasil dikirim dan dicatat ke Google Sheets & Telegram!\n\n{summary_desc}', parent=self)
        else:
            self.status_var.set(f'Gagal mengirim: {err_msg}')
            self._append_log(f'GAGAL: {err_msg}')
            if cmd_text.startswith('/donetugas'):
                self.tugas_status_var.set('Gagal update status')
            messagebox.showerror('Gagal Mengirim', f'Terjadi kesalahan saat mengirim data:\n{err_msg}', parent=self)

    def open_google_sheet(self):
        url = f"https://docs.google.com/spreadsheets/d/{STUDYLOG_SPREADSHEET_ID}/edit"
        webbrowser.open(url)
        self._append_log("Membuka Google Spreadsheet di browser...")
