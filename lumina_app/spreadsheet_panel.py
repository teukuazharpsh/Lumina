"""Tab untuk menampilkan isi Google Spreadsheet (export CSV publik) sebagai tabel."""

import io
import csv
import datetime
import threading
import urllib.request
import tkinter as tk
from tkinter import ttk

from .utils import to_csv_export_url


class SpreadsheetPanel(ttk.Frame):
    """
    Tab untuk menampilkan isi Google Spreadsheet (hasil export CSV publik)
    sebagai tabel di dalam aplikasi. Link ditempel langsung dari kolom input
    di tab ini (tidak perlu edit kode). Butuh koneksi internet, dan
    spreadsheet harus di-share "Anyone with the link can view".
    """
    POLL_MS = 15000  # auto-refresh tiap 15 detik (data spreadsheet jarang berubah tiap detik)

    def __init__(self, master, app_root: tk.Tk, initial_url: str = ''):
        super().__init__(master)
        self.app_root = app_root
        self.sheet_url = None
        self.poll_job = None
        self._last_header = None   # track header supaya tidak reset kolom saat auto-refresh
        self._is_fetching = False
        self._build_ui()
        try:
            self.app_root.theme.register(self._apply_theme)
        except Exception:
            pass
        if initial_url:
            self.url_var.set(initial_url)
            self.load_url()

    def _apply_theme(self, t):
        style = ttk.Style()
        style.configure(
            'Sheet.Treeview',
            font=('Segoe UI', 10),
            rowheight=32,
            background=t['surface'],
            fieldbackground=t['surface'],
            foreground=t['text'],
        )
        style.configure(
            'Sheet.Treeview.Heading',
            font=('Segoe UI', 9, 'bold'),
            padding=(6, 6),
            background=t['surface_alt'],
            foreground=t['text_secondary'],
        )
        style.map(
            'Sheet.Treeview',
            background=[('selected', t['accent_soft'])],
            foreground=[('selected', t['text'])],
        )
        try:
            self.table.tag_configure('odd', background=t['zebra_odd'])
            self.table.tag_configure('even', background=t['zebra_even'])
        except Exception:
            pass

    def _build_ui(self):
        top = ttk.Frame(self)
        top.pack(fill='x', padx=10, pady=(10, 6))

        ttk.Label(top, text='Link Spreadsheet', style='Muted.TLabel').pack(side='left', padx=(0, 8))
        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(top, textvariable=self.url_var)
        self.url_entry.pack(side='left', fill='x', expand=True, padx=(0, 8))
        self.url_entry.bind('<Return>', lambda e: self.load_url())
        # Paste dari clipboard langsung otomatis kalau kolomnya masih kosong saat difokus
        self.url_entry.bind('<FocusIn>', self._autofill_from_clipboard)

        self.load_btn = ttk.Button(top, text='Buka', style='Primary.TButton', command=self.load_url)
        self.load_btn.pack(side='left', padx=(0, 6))

        self.refresh_btn = ttk.Button(top, text='Refresh', style='Secondary.TButton', command=self.refresh, state='disabled')
        self.refresh_btn.pack(side='left')

        table_frame = ttk.Frame(self)
        table_frame.pack(fill='both', expand=True, padx=10, pady=(0, 6))

        self.table = ttk.Treeview(table_frame, show='headings',
                                  style='Sheet.Treeview')
        self.table.pack(side='left', fill='both', expand=True)

        vsb = ttk.Scrollbar(table_frame, orient='vertical', command=self.table.yview)
        vsb.pack(side='right', fill='y')
        hsb = ttk.Scrollbar(self, orient='horizontal', command=self.table.xview)
        hsb.pack(fill='x', padx=10)
        self.table.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.status = ttk.Label(self, text='Tempel link Google Spreadsheet di atas, lalu klik "Buka".',
                                 style='StatusMuted.TLabel')
        self.status.pack(fill='x', padx=10, pady=(6, 8))

    def _set_status(self, text, kind='muted'):
        style = {
            'muted': 'StatusMuted.TLabel',
            'info': 'StatusInfo.TLabel',
            'error': 'StatusError.TLabel',
        }.get(kind, 'StatusMuted.TLabel')
        self.status.configure(text=text, style=style)

    def _autofill_from_clipboard(self, event):
        if self.url_var.get().strip():
            return  # sudah ada isi, jangan timpa
        try:
            clip = self.app_root.clipboard_get().strip()
        except tk.TclError:
            return
        if clip.startswith('http') and 'docs.google.com/spreadsheets' in clip:
            self.url_var.set(clip)

    def load_url(self):
        raw_url = self.url_var.get().strip()
        if not raw_url:
            self._set_status('Kolom link masih kosong.', 'error')
            return
        try:
            to_csv_export_url(raw_url)  # validasi dulu sebelum disimpan
        except ValueError as e:
            self._set_status(str(e), 'error')
            return
        self.sheet_url = raw_url
        self.refresh_btn.configure(state='normal')
        self.refresh()
        self._schedule_poll()

    def _schedule_poll(self):
        if self.poll_job:
            self.after_cancel(self.poll_job)
        self.poll_job = self.after(self.POLL_MS, self._poll)

    def _poll(self):
        if self.sheet_url:
            self.refresh()
        self._schedule_poll()

    def refresh(self):
        if not self.sheet_url or self._is_fetching:
            return
        self._is_fetching = True
        sheet_url = self.sheet_url
        self._set_status('Memuat spreadsheet...', 'info')

        def worker():
            try:
                csv_url = to_csv_export_url(sheet_url)
                with urllib.request.urlopen(csv_url, timeout=10) as resp:
                    raw = resp.read().decode('utf-8-sig')
            except Exception as e:
                try:
                    self.after(0, self._on_fetch_error, str(e))
                except Exception:
                    pass
                return
            rows = list(csv.reader(io.StringIO(raw)))
            try:
                self.after(0, self._on_rows_loaded, rows)
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _on_fetch_error(self, msg):
        self._is_fetching = False
        self._set_status(f'Gagal mengambil data: {msg}', 'error')

    def _on_rows_loaded(self, rows):
        self._is_fetching = False
        if not rows:
            self._set_status('Spreadsheet kosong.', 'muted')
            return

        header, *data_rows = rows

        # Cek apakah header berubah — kalau sama, cukup update data saja
        # tanpa mengatur ulang lebar kolom (supaya resize manual user tetap terjaga)
        header_changed = (header != self._last_header)

        if header_changed:
            self._last_header = header

            # Tambahkan kolom nomor baris (seperti Google Sheets)
            all_cols = ['#'] + list(range(len(header)))

            self.table.delete(*self.table.get_children())
            self.table['columns'] = all_cols

            # --- Hitung lebar optimal tiap kolom menggunakan font.measure() ---
            import tkinter.font as tkfont
            cell_font = tkfont.Font(family='Segoe UI', size=10)
            head_font = tkfont.Font(family='Segoe UI', size=10, weight='bold')
            MIN_COL_W = 60     # lebar minimum kolom
            MAX_COL_W = 600    # lebar maksimum kolom
            PADDING = 30       # padding kiri-kanan + ruang ekstra

            # Kolom nomor baris
            row_num_width = max(MIN_COL_W,
                                cell_font.measure(str(len(data_rows))) + PADDING)
            self.table.heading('#', text='#')
            self.table.column('#', width=row_num_width, minwidth=40, anchor='center',
                              stretch=False)

            # Hitung lebar optimal untuk tiap kolom data
            for i, col_name in enumerate(header):
                heading_text = col_name or f'Kolom {i + 1}'
                # Mulai dari lebar header (bold)
                max_width_px = head_font.measure(heading_text)
                # Cek isi data (sampel maks 300 baris pertama agar tidak lambat)
                for row in data_rows[:300]:
                    cell_val = str(row[i]) if i < len(row) else ''
                    if cell_val:
                        w = cell_font.measure(cell_val)
                        if w > max_width_px:
                            max_width_px = w
                # Terapkan lebar dengan padding, dibatasi min/max
                width = min(MAX_COL_W, max(MIN_COL_W, max_width_px + PADDING))
                self.table.heading(i, text=heading_text)
                self.table.column(i, width=width, minwidth=MIN_COL_W, anchor='w',
                                  stretch=False)
        else:
            # Header sama — hanya hapus data lama, kolom tetap
            self.table.delete(*self.table.get_children())

        # Isi data dengan nomor baris dan alternating row colors
        t = self.app_root.theme.tokens()
        for row_idx, row in enumerate(data_rows, start=1):
            row = row + [''] * (len(header) - len(row))
            values = [row_idx] + row
            tag = 'even' if row_idx % 2 == 0 else 'odd'
            self.table.insert('', 'end', values=values, tags=(tag,))

        # Alternating row colors sesuai tema aktif
        self.table.tag_configure('odd', background=t['zebra_odd'])
        self.table.tag_configure('even', background=t['zebra_even'])

        now = datetime.datetime.now().strftime('%H:%M:%S')
        self._set_status(
            f'{len(data_rows)} baris × {len(header)} kolom · '
            f'auto-sync setiap {self.POLL_MS // 1000} dtk · terakhir {now}',
            'muted',
        )
