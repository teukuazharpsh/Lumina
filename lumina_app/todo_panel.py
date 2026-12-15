"""Panel To Do List interaktif dengan sinkronisasi ke Google Spreadsheet (sheet ToDoList)."""

import io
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
    TODO_CHAT_ID,
)
from .calendar_dialog import CalendarDialog
from .theme import style_text, style_menu


class ToDoListPanel(ttk.Frame):
    """Panel To Do List interaktif dengan sinkronisasi ke Google Spreadsheet (sheet ToDoList)."""

    PRIORITY_ICONS = {'Tinggi': '🔴', 'Sedang': '🟡', 'Rendah': '🟢'}
    CATEGORIES = ['Kuliah', 'Pribadi', 'Mechafest', 'Eskul Robotik']
    PRIORITIES = ['Tinggi', 'Sedang', 'Rendah']

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.todo_items = []
        self.is_busy = False
        self._tokens = self.app.theme.tokens()
        self._build_ui()
        try:
            self.app.theme.register(self._apply_theme)
        except Exception:
            pass
        self.after(800, self.refresh_from_sheet)

    def _apply_theme(self, t):
        self._tokens = t
        style_text(self.input_detail_text, t, bg_key='surface')
        style_text(self.detail_content, t, bg_key='surface_alt')
        try:
            self.tree.tag_configure('done', foreground=t['text_muted'])
            self.tree.tag_configure('overdue', foreground=t['danger'])
        except Exception:
            pass

    def _build_ui(self):
        # Header
        header = ttk.Frame(self)
        header.pack(fill='x', padx=12, pady=(10, 6))

        title_box = ttk.Frame(header)
        title_box.pack(side='left', fill='x', expand=True)
        ttk.Label(title_box, text='To Do List', style='PanelTitle.TLabel').pack(anchor='w')
        ttk.Label(title_box, text='Tersinkronisasi dengan Google Spreadsheet. Klik item untuk melihat detail, klik 2x untuk mengubah status.', style='Subtitle.TLabel').pack(anchor='w')

        # Main PanedWindow
        paned = ttk.PanedWindow(self, orient='horizontal')
        paned.pack(fill='both', expand=True, padx=12, pady=(0, 10))

        # ==========================================
        # LEFT PANE: Form + List + Detail
        # ==========================================
        left_frame = ttk.Frame(paned)
        paned.add(left_frame, weight=3)

        # ---- Form Input ----
        form_frame = ttk.LabelFrame(left_frame, text='Tambah Item Baru')
        form_frame.pack(fill='x', padx=4, pady=(0, 6))

        form_pad = {'padx': 10, 'pady': 4}

        # Judul
        judul_row = ttk.Frame(form_frame)
        judul_row.pack(fill='x', **form_pad)
        ttk.Label(judul_row, text='Judul:', width=10, anchor='w').pack(side='left')
        self.judul_var = tk.StringVar()
        self.judul_entry = ttk.Entry(judul_row, textvariable=self.judul_var)
        self.judul_entry.pack(side='left', fill='x', expand=True)

        # Detail
        detail_input_row = ttk.Frame(form_frame)
        detail_input_row.pack(fill='x', **form_pad)
        ttk.Label(detail_input_row, text='Detail:', width=10, anchor='nw').pack(side='left', anchor='nw')
        self.input_detail_text = tk.Text(detail_input_row, wrap='word', font=('Segoe UI', 9), height=3)
        self.input_detail_text.pack(side='left', fill='x', expand=True)

        # Kategori + Prioritas
        cat_pri_row = ttk.Frame(form_frame)
        cat_pri_row.pack(fill='x', **form_pad)
        ttk.Label(cat_pri_row, text='Kategori:', width=10, anchor='w').pack(side='left')
        self.kategori_var = tk.StringVar(value='Kuliah')
        ttk.Combobox(cat_pri_row, textvariable=self.kategori_var, values=self.CATEGORIES, state='readonly', width=12).pack(side='left', padx=(0, 12))
        ttk.Label(cat_pri_row, text='Prioritas:').pack(side='left', padx=(0, 4))
        self.prioritas_var = tk.StringVar(value='Sedang')
        ttk.Combobox(cat_pri_row, textvariable=self.prioritas_var, values=self.PRIORITIES, state='readonly', width=10).pack(side='left')

        # Deadline (Tanggal Tenggat)
        dl_row = ttk.Frame(form_frame)
        dl_row.pack(fill='x', **form_pad)
        ttk.Label(dl_row, text='Deadline:', width=10, anchor='w').pack(side='left')
        self.deadline_var = tk.StringVar()
        self.deadline_entry = ttk.Entry(dl_row, textvariable=self.deadline_var, width=13)
        self.deadline_entry.pack(side='left', padx=(0, 4))
        self.deadline_entry.bind('<Double-Button-1>', lambda e: self.open_calendar())
        ttk.Button(dl_row, text='Kalender', style='Secondary.TButton', command=self.open_calendar).pack(side='left', padx=(0, 4))
        ttk.Button(dl_row, text='Besok', style='Ghost.TButton', command=lambda: self._set_deadline_offset(1)).pack(side='left', padx=2)
        ttk.Button(dl_row, text='+3 Hari', style='Ghost.TButton', command=lambda: self._set_deadline_offset(3)).pack(side='left', padx=2)
        ttk.Button(dl_row, text='+7 Hari', style='Ghost.TButton', command=lambda: self._set_deadline_offset(7)).pack(side='left', padx=2)
        ttk.Button(dl_row, text='Kosongkan', style='Ghost.TButton', command=lambda: self.deadline_var.set('')).pack(side='left', padx=2)

        # Buttons
        btn_row = ttk.Frame(form_frame)
        btn_row.pack(fill='x', padx=10, pady=(4, 8))
        ttk.Button(btn_row, text='Tambah Item', style='Primary.TButton', command=self.add_todo_item).pack(side='left', padx=(0, 6))
        ttk.Button(btn_row, text='Reset Form', style='Secondary.TButton', command=self.reset_form).pack(side='left')
        self.form_status_var = tk.StringVar(value='')
        ttk.Label(btn_row, textvariable=self.form_status_var, style='StatusMuted.TLabel').pack(side='left', padx=(10, 0), fill='x', expand=True)

        # ---- Treeview Daftar ----
        tree_frame = ttk.LabelFrame(left_frame, text='Daftar To Do')
        tree_frame.pack(fill='both', expand=True, padx=4, pady=(0, 6))

        tree_cols = ('status', 'id', 'judul', 'deadline', 'kategori', 'prioritas')
        self.tree = ttk.Treeview(tree_frame, columns=tree_cols, show='headings', selectmode='browse', height=8)
        self.tree.heading('status', text='Status')
        self.tree.heading('id', text='ID')
        self.tree.heading('judul', text='Judul')
        self.tree.heading('deadline', text='Deadline')
        self.tree.heading('kategori', text='Kategori')
        self.tree.heading('prioritas', text='Prioritas')

        self.tree.column('status', width=50, anchor='center', minwidth=50)
        self.tree.column('id', width=35, anchor='center', minwidth=35)
        self.tree.column('judul', width=220, anchor='w', minwidth=100)
        self.tree.column('deadline', width=100, anchor='center', minwidth=70)
        self.tree.column('kategori', width=85, anchor='center', minwidth=60)
        self.tree.column('prioritas', width=65, anchor='center', minwidth=55)

        tree_scroll = ttk.Scrollbar(tree_frame, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.pack(side='left', fill='both', expand=True, padx=(4, 0), pady=4)
        tree_scroll.pack(side='right', fill='y', padx=(0, 4), pady=4)

        # Treeview tag untuk item selesai dan lewat deadline
        t = self._tokens
        self.tree.tag_configure('done', foreground=t['text_muted'])
        self.tree.tag_configure('overdue', foreground=t['danger'])

        # Bind events
        self.tree.bind('<<TreeviewSelect>>', self._on_tree_select)
        self.tree.bind('<Double-1>', self._on_tree_double_click)
        self.tree.bind('<Button-3>', self._on_tree_right_click)

        ttk.Label(tree_frame, text='Klik = lihat detail · Klik 2x = ubah status · Klik kanan = menu', style='Muted.TLabel').pack(anchor='w', padx=6, pady=(0, 4))

        # ---- Detail Preview Panel ----
        self.detail_frame = ttk.LabelFrame(left_frame, text='Detail Kegiatan')
        self.detail_frame.pack(fill='x', padx=4, pady=(0, 4))

        self.detail_info_var = tk.StringVar(value='Klik pada item di daftar untuk melihat detail...')
        self.detail_info_lbl = ttk.Label(self.detail_frame, textvariable=self.detail_info_var, style='TLabel', wraplength=500, justify='left')
        self.detail_info_lbl.pack(fill='x', padx=10, pady=(6, 2))

        detail_scroll = ttk.Scrollbar(self.detail_frame, orient='vertical')
        detail_scroll.pack(side='right', fill='y', padx=(0, 4), pady=(2, 8))
        self.detail_content = tk.Text(self.detail_frame, wrap='word', font=('Consolas', 9), height=4, state='disabled', yscrollcommand=detail_scroll.set)
        detail_scroll.config(command=self.detail_content.yview)
        self.detail_content.pack(fill='x', padx=(10, 0), pady=(2, 8))

        # ==========================================
        # RIGHT PANE: Stats + Filter + Actions
        # ==========================================
        right_frame = ttk.Frame(paned)
        paned.add(right_frame, weight=1)

        # ---- Statistik ----
        stats_box = ttk.LabelFrame(right_frame, text='Statistik')
        stats_box.pack(fill='x', padx=4, pady=(0, 6))
        self.stats_var = tk.StringVar(value='Memuat data...')
        ttk.Label(stats_box, textvariable=self.stats_var, style='TLabel', justify='left').pack(padx=10, pady=8, anchor='w')

        # ---- Filter ----
        filter_box = ttk.LabelFrame(right_frame, text='Filter')
        filter_box.pack(fill='x', padx=4, pady=(0, 6))

        filter_pad = {'padx': 10, 'pady': 2}
        ttk.Label(filter_box, text='Status:').pack(anchor='w', **filter_pad)
        self.filter_status_var = tk.StringVar(value='Semua')
        ttk.Combobox(filter_box, textvariable=self.filter_status_var, values=['Semua', 'Belum Selesai', 'Sudah Selesai'], state='readonly', width=16).pack(anchor='w', padx=10, pady=(0, 4))
        self.filter_status_var.trace_add('write', lambda *a: self._populate_treeview())

        ttk.Label(filter_box, text='Kategori:').pack(anchor='w', **filter_pad)
        self.filter_kategori_var = tk.StringVar(value='Semua')
        ttk.Combobox(filter_box, textvariable=self.filter_kategori_var, values=['Semua'] + self.CATEGORIES, state='readonly', width=16).pack(anchor='w', padx=10, pady=(0, 4))
        self.filter_kategori_var.trace_add('write', lambda *a: self._populate_treeview())

        ttk.Label(filter_box, text='Prioritas:').pack(anchor='w', **filter_pad)
        self.filter_prioritas_var = tk.StringVar(value='Semua')
        ttk.Combobox(filter_box, textvariable=self.filter_prioritas_var, values=['Semua'] + self.PRIORITIES, state='readonly', width=16).pack(anchor='w', padx=10, pady=(0, 8))
        self.filter_prioritas_var.trace_add('write', lambda *a: self._populate_treeview())

        # ---- Aksi Cepat ----
        action_box = ttk.LabelFrame(right_frame, text='Aksi Cepat')
        action_box.pack(fill='x', padx=4, pady=(0, 6))

        action_pad = {'fill': 'x', 'padx': 10, 'pady': 3}
        ttk.Button(action_box, text='Refresh dari Sheet', style='Secondary.TButton', command=self.refresh_from_sheet).pack(**action_pad)
        ttk.Button(action_box, text='Centang Semua', style='Secondary.TButton', command=self.mark_all_done).pack(**action_pad)
        ttk.Button(action_box, text='Hapus Selesai', style='Danger.TButton', command=self.delete_completed).pack(**action_pad)
        ttk.Button(action_box, text='Buka Spreadsheet', style='Secondary.TButton', command=self.open_spreadsheet).pack(**action_pad)

    def open_calendar(self):
        CalendarDialog(self, self.deadline_var, self.deadline_var.get())

    def _set_deadline_offset(self, days: int):
        target = datetime.date.today() + datetime.timedelta(days=days)
        self.deadline_var.set(target.strftime('%d/%m/%Y'))

    # ==========================================
    # DATA: Baca dari Google Spreadsheet CSV
    # ==========================================

    def refresh_from_sheet(self):
        """Muat ulang semua data to-do dari Google Spreadsheet."""
        if self.is_busy:
            return
        self.is_busy = True
        self.form_status_var.set('Memuat data dari Spreadsheet...')
        threading.Thread(target=self._fetch_csv_thread, daemon=True).start()

    def _fetch_csv_thread(self):
        url = f"https://docs.google.com/spreadsheets/d/{STUDYLOG_SPREADSHEET_ID}/gviz/tq?tqx=out:csv&sheet=ToDoList"
        items = []
        err = ''
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            try:
                ctx = ssl._create_unverified_context()
            except Exception:
                ctx = None
            with urllib.request.urlopen(req, context=ctx, timeout=15) as resp:
                raw = resp.read()
                content = raw.decode('utf-8-sig', errors='ignore')
                reader = csv.reader(io.StringIO(content))
                rows = list(reader)
                if len(rows) > 1:
                    header = [c.strip().lower() for c in rows[0]]
                    has_dl = 'deadline' in header
                    dl_col = header.index('deadline') if has_dl else -1
                    stat_col = header.index('status') if 'status' in header else (7 if len(rows[1]) >= 9 else 6)
                    done_date_col = header.index('tanggal selesai') if 'tanggal selesai' in header else (8 if len(rows[1]) >= 9 else 7)

                    for row in rows[1:]:
                        if len(row) >= 6 and row[0].strip():
                            # Ambil deadline jika ada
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
        self.after(0, self._on_csv_loaded, items, err)

    def _on_csv_loaded(self, items, error):
        self.is_busy = False
        if error:
            self.form_status_var.set(f'Gagal memuat: {error[:80]}')
            return
        self.todo_items = items
        self._populate_treeview()
        self._update_stats()
        self.form_status_var.set(f'{len(items)} item dimuat dari Spreadsheet.')

    # ==========================================
    # TREEVIEW: Populasi & Filter
    # ==========================================

    def _apply_filters(self, items):
        filtered = items[:]
        f_status = self.filter_status_var.get()
        if f_status == 'Belum Selesai':
            filtered = [i for i in filtered if str(i['status']) != '1']
        elif f_status == 'Sudah Selesai':
            filtered = [i for i in filtered if str(i['status']) == '1']
        f_kat = self.filter_kategori_var.get()
        if f_kat != 'Semua':
            filtered = [i for i in filtered if i['kategori'].lower() == f_kat.lower()]
        f_pri = self.filter_prioritas_var.get()
        if f_pri != 'Semua':
            filtered = [i for i in filtered if i['prioritas'].lower() == f_pri.lower()]
        return filtered

    def _populate_treeview(self):
        for child in self.tree.get_children():
            self.tree.delete(child)
        filtered = self._apply_filters(self.todo_items)
        today = datetime.date.today()

        for item in filtered:
            status_icon = '✅' if str(item['status']) == '1' else '⬜'
            pri = item.get('prioritas', 'Sedang').strip()
            pri_icon = self.PRIORITY_ICONS.get(pri, '🟢')
            dl_str = item.get('deadline', '-') or '-'
            is_done = str(item['status']) == '1'
            is_overdue = False

            if not is_done and dl_str and dl_str != '-':
                try:
                    parts = dl_str.split('/')
                    if len(parts) == 3:
                        dl_date = datetime.date(int(parts[2]), int(parts[1]), int(parts[0]))
                        if dl_date < today:
                            is_overdue = True
                except Exception:
                    pass

            dl_display = f"⚠️ {dl_str}" if is_overdue else dl_str
            tags = ()
            if is_done:
                tags = ('done',)
            elif is_overdue:
                tags = ('overdue',)

            self.tree.insert('', 'end', iid=f"td_{item['id']}", values=(
                status_icon, item['id'], item['judul'], dl_display, item['kategori'], pri_icon
            ), tags=tags)
        self._update_stats()

    def _update_stats(self):
        total = len(self.todo_items)
        done = sum(1 for i in self.todo_items if str(i['status']) == '1')
        pending = total - done
        high_pending = sum(1 for i in self.todo_items if str(i['status']) != '1' and 'tinggi' in i.get('prioritas', '').lower())
        overdue_count = 0
        today = datetime.date.today()
        for i in self.todo_items:
            if str(i['status']) != '1':
                dl = i.get('deadline', '')
                if dl and dl != '-':
                    try:
                        p = dl.split('/')
                        if len(p) == 3 and datetime.date(int(p[2]), int(p[1]), int(p[0])) < today:
                            overdue_count += 1
                    except Exception:
                        pass

        overdue_line = f"\n⚠️ Lewat Deadline: {overdue_count}" if overdue_count > 0 else ""
        self.stats_var.set(
            f"📦 Total: {total}\n"
            f"✅ Selesai: {done}\n"
            f"⬜ Belum: {pending}\n"
            f"🔴 Prioritas Tinggi (belum): {high_pending}{overdue_line}"
        )

    # ==========================================
    # EVENT HANDLERS: Klik, Double-Klik, Klik Kanan
    # ==========================================

    def _find_item(self, item_id):
        for item in self.todo_items:
            if str(item['id']) == str(item_id):
                return item
        return None

    def _on_tree_select(self, event):
        selected = self.tree.selection()
        if not selected:
            return
        item_id = selected[0].replace('td_', '')
        item = self._find_item(item_id)
        if item:
            self._show_detail(item)

    def _show_detail(self, item):
        pri = item.get('prioritas', 'Sedang')
        pri_icon = self.PRIORITY_ICONS.get(pri, '🟢')
        status_text = '✅ Sudah Selesai' if str(item['status']) == '1' else '⬜ Belum Selesai'
        tgl_selesai = f"   📅 Selesai: {item['tanggal_selesai']}" if item.get('tanggal_selesai') else ''
        dl = item.get('deadline', '-') or '-'
        dl_info = f"   ⏰ Deadline: {dl}" if dl and dl != '-' else ''
        info = (
            f"📌 {item['judul']}\n"
            f"🏷️ Kategori: {item['kategori']}   ⚡ Prioritas: {pri_icon} {pri}{dl_info}\n"
            f"📅 Dibuat: {item['tanggal']}   Status: {status_text}{tgl_selesai}"
        )
        self.detail_info_var.set(info)
        detail_text = item.get('detail', '') or '(Tidak ada detail/keterangan)'
        self.detail_content.configure(state='normal')
        self.detail_content.delete('1.0', 'end')
        self.detail_content.insert('1.0', f"📝 Detail:\n{detail_text}")
        self.detail_content.configure(state='disabled')

    def _on_tree_double_click(self, event):
        selected = self.tree.selection()
        if not selected:
            return
        item_id = selected[0].replace('td_', '')
        item = self._find_item(item_id)
        if item:
            new_status = '0' if str(item['status']) == '1' else '1'
            label = 'Selesai' if new_status == '1' else 'Belum'
            self._send_todo_command(f"/donetodo {item_id},{new_status}", f"Status ID {item_id} → {label}")

    def _on_tree_right_click(self, event):
        item_iid = self.tree.identify_row(event.y)
        if not item_iid:
            return
        self.tree.selection_set(item_iid)
        item_id = item_iid.replace('td_', '')
        target = self._find_item(item_id)
        if not target:
            return

        menu = tk.Menu(self, tearoff=0)
        if str(target['status']) == '1':
            menu.add_command(label='Tandai Belum Selesai', command=lambda: self._send_todo_command(f"/donetodo {item_id},0", f"Status ID {item_id} → Belum"))
        else:
            menu.add_command(label='Tandai Selesai', command=lambda: self._send_todo_command(f"/donetodo {item_id},1", f"Status ID {item_id} → Selesai"))
        menu.add_separator()
        menu.add_command(label='Edit Judul, Detail & Deadline', command=lambda: self._edit_item_dialog(target))
        menu.add_separator()

        pri_menu = tk.Menu(menu, tearoff=0)
        for p in self.PRIORITIES:
            icon = self.PRIORITY_ICONS[p]
            pri_menu.add_command(label=f'{icon} {p}', command=lambda p=p: self._send_todo_command(f"/editpritodo {item_id},{p}", f"Prioritas ID {item_id} → {p}"))
        menu.add_cascade(label='Ubah Prioritas', menu=pri_menu)

        menu.add_separator()
        menu.add_command(label='Hapus Item', command=lambda: self._confirm_delete(item_id, target['judul']))
        t = self._tokens
        style_menu(menu, t)
        style_menu(pri_menu, t)
        menu.tk_popup(event.x_root, event.y_root)

    def _edit_item_dialog(self, item):
        t = self._tokens
        dialog = tk.Toplevel(self)
        dialog.title('Edit Item To-Do')
        dialog.configure(bg=t['bg'])
        dialog._tokens = t
        dialog.resizable(True, True)
        dialog.transient(self)
        dialog.grab_set()

        ttk.Label(dialog, text='Judul', style='Section.TLabel').pack(anchor='w', padx=12, pady=(10, 2))
        judul_var = tk.StringVar(value=item['judul'])
        judul_entry = ttk.Entry(dialog, textvariable=judul_var, width=55)
        judul_entry.pack(fill='x', padx=12, pady=(0, 6))

        ttk.Label(dialog, text='Deadline (Tanggal)', style='Section.TLabel').pack(anchor='w', padx=12, pady=(4, 2))
        dl_frame = ttk.Frame(dialog)
        dl_frame.pack(fill='x', padx=12, pady=(0, 6))
        edit_dl_var = tk.StringVar(value=item.get('deadline', '') if item.get('deadline') != '-' else '')
        ttk.Entry(dl_frame, textvariable=edit_dl_var, width=15).pack(side='left', padx=(0, 6))
        ttk.Button(dl_frame, text='Kalender', style='Secondary.TButton', command=lambda: CalendarDialog(dialog, edit_dl_var, edit_dl_var.get())).pack(side='left', padx=(0, 4))
        ttk.Button(dl_frame, text='Kosongkan', style='Ghost.TButton', command=lambda: edit_dl_var.set('')).pack(side='left')

        ttk.Label(dialog, text='Detail / Keterangan', style='Section.TLabel').pack(anchor='w', padx=12, pady=(4, 2))
        detail_txt = tk.Text(dialog, wrap='word', font=('Segoe UI', 9), height=6, width=55)
        detail_txt.pack(fill='both', expand=True, padx=12, pady=(0, 6))
        style_text(detail_txt, t, bg_key='surface')
        detail_txt.insert('1.0', item.get('detail', ''))

        def on_save():
            new_judul = judul_var.get().strip()
            new_detail = detail_txt.get('1.0', 'end').strip()
            new_dl = edit_dl_var.get().strip() or '-'
            if not new_judul:
                messagebox.showwarning('Judul Kosong', 'Judul tidak boleh kosong.', parent=dialog)
                return
            # Gunakan separator khusus agar koma di dalam detail tidak pecah
            cmd = f"/edittodo {item['id']}|||{new_judul}|||{new_detail}|||{new_dl}"
            dialog.destroy()
            self._send_todo_command(cmd, f"Edit ID {item['id']}")

        btn_row = ttk.Frame(dialog)
        btn_row.pack(fill='x', padx=12, pady=(4, 12))
        ttk.Button(btn_row, text='Simpan Perubahan', style='Primary.TButton', command=on_save).pack(side='left', padx=(0, 6))
        ttk.Button(btn_row, text='Batal', style='Secondary.TButton', command=dialog.destroy).pack(side='left')

        dialog.update_idletasks()
        try:
            pw, ph = self.winfo_width(), self.winfo_height()
            px, py = self.winfo_rootx(), self.winfo_rooty()
            w, h = dialog.winfo_width(), dialog.winfo_height()
            dialog.geometry(f"+{px + max(0, (pw - w) // 2)}+{py + max(0, (ph - h) // 2)}")
        except Exception:
            pass

    def _confirm_delete(self, item_id, judul):
        if messagebox.askyesno('Hapus Item', f'Yakin ingin menghapus item:\n\n"{judul}" (ID: {item_id})?', parent=self):
            self._send_todo_command(f"/deltodo {item_id}", f"Hapus ID {item_id}")

    # ==========================================
    # FORM ACTIONS
    # ==========================================

    def add_todo_item(self):
        if self.is_busy:
            return
        judul = self.judul_var.get().strip()
        if not judul:
            messagebox.showwarning('Judul Kosong', 'Silakan isi judul item to-do.', parent=self)
            self.judul_entry.focus_set()
            return
        detail = self.input_detail_text.get('1.0', 'end').strip()
        kategori = self.kategori_var.get()
        prioritas = self.prioritas_var.get()
        deadline = self.deadline_var.get().strip() or '-'
        cmd = f"/addtodo {judul}|||{detail if detail else '-'}|||{kategori}|||{prioritas}|||{deadline}"
        self._send_todo_command(cmd, f"Tambah: {judul}")
        self.judul_var.set('')
        self.input_detail_text.delete('1.0', 'end')
        self.deadline_var.set('')

    def reset_form(self):
        self.judul_var.set('')
        self.input_detail_text.delete('1.0', 'end')
        self.deadline_var.set('')
        self.kategori_var.set('Kuliah')
        self.prioritas_var.set('Sedang')
        self.form_status_var.set('✨ Form di-reset.')

    def mark_all_done(self):
        pending = [i for i in self.todo_items if str(i['status']) != '1']
        if not pending:
            messagebox.showinfo('Info', 'Semua item sudah selesai!', parent=self)
            return
        if messagebox.askyesno('Centang Semua', f'Tandai {len(pending)} item sebagai selesai?', parent=self):
            self._send_todo_command('/donealltodo', 'Centang semua item')

    def delete_completed(self):
        done = [i for i in self.todo_items if str(i['status']) == '1']
        if not done:
            messagebox.showinfo('Info', 'Tidak ada item selesai untuk dihapus.', parent=self)
            return
        if messagebox.askyesno('Hapus Selesai', f'Hapus {len(done)} item yang sudah selesai?', parent=self):
            self._send_todo_command('/deldonetodos', f'Hapus {len(done)} item selesai')

    def open_spreadsheet(self):
        webbrowser.open(f"https://docs.google.com/spreadsheets/d/{STUDYLOG_SPREADSHEET_ID}/edit")

    # ==========================================
    # KIRIM PERINTAH KE APPS SCRIPT
    # ==========================================

    def _send_todo_command(self, cmd: str, summary: str):
        if self.is_busy:
            return
        self.is_busy = True
        self.form_status_var.set(f'{summary}...')
        threading.Thread(target=self._send_thread, args=(cmd, summary), daemon=True).start()

    def _send_thread(self, cmd_text: str, summary: str):
        payload = {
            'message': {
                'chat': {'id': TODO_CHAT_ID},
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
        reply = ''
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=25) as resp:
                if resp.status == 200:
                    try:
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
                            if resp_str.strip().startswith('Error') or resp_str.strip().startswith('❌'):
                                success = False
                                err_msg = resp_str.strip()
                            else:
                                success = True
                    except Exception:
                        success = True
                else:
                    err_msg = f"HTTP {resp.status}"
        except Exception as e:
            err_msg = str(e)
        self.after(0, self._on_send_done, success, err_msg, summary, reply)

    def _on_send_done(self, success, err_msg, summary, reply):
        self.is_busy = False
        if success:
            self.form_status_var.set(f'{summary} — berhasil.')
            # Auto-refresh setelah operasi berhasil
            self.after(600, self.refresh_from_sheet)
        else:
            self.form_status_var.set(f'Gagal: {err_msg[:60]}')
            messagebox.showerror('Gagal', f'Terjadi kesalahan:\n{err_msg}', parent=self)
