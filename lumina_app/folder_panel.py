"""Panel tree folder dengan lazy scan (hanya folder yang di-expand yang dipindai)."""

import os
import shutil
import datetime
import threading
from pathlib import Path

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

from .constants import (
    POLL_MS,
    FOLDER_ICON,
    IMAGE_EXTS_NATIVE,
    IMAGE_EXTS_PILLOW,
)
from .utils import (
    file_icon,
    open_with_default_app,
    copy_to_clipboard,
    build_tree_text,
)
from .theme import style_menu


class FolderPanel(ttk.Frame):
    def __init__(self, master, app_root: tk.Tk, preview_panel=None):
        super().__init__(master)
        self.app_root = app_root
        self.preview_panel = preview_panel
        self.root_path: Path | None = None
        self.open_paths = set()       # path folder yang sedang terbuka (persist antar refresh)
        self.poll_job = None
        self._item_order = []         # (iid, parent_iid)
        self._loaded_nodes = set()    # iid folder yang children-nya sudah dimuat
        self._dir_cache = {}          # iid -> list[(name, kind, full_path)]
        self._suppress_open_events = False
        self._suppress_search = False
        self._search_after_id = None
        self._search_token = 0
        self._search_mode = False

        self._build_ui()
        try:
            self.app_root.theme.register(self._apply_theme)
        except Exception:
            pass

    def _apply_theme(self, t):
        style_menu(self.menu, t)

    # ---------------- UI ----------------

    def _build_ui(self):
        top = ttk.Frame(self)
        top.pack(fill='x', padx=6, pady=6)

        self.pick_btn = ttk.Button(top, text='Pilih Folder', style='Primary.TButton', command=self.pick_folder)
        self.pick_btn.pack(side='left')

        self.new_folder_btn = ttk.Button(top, text='+ Folder Baru', style='Secondary.TButton', command=self._toolbar_new_folder, state='disabled')
        self.new_folder_btn.pack(side='left', padx=(8, 0))

        self.expand_btn = ttk.Button(top, text='Expand All', style='Ghost.TButton', command=self.expand_all, state='disabled')
        self.expand_btn.pack(side='left', padx=(8, 0))

        self.collapse_btn = ttk.Button(top, text='Collapse All', style='Ghost.TButton', command=self.collapse_all, state='disabled')
        self.collapse_btn.pack(side='left', padx=(2, 0))

        self.copy_tree_btn = ttk.Button(top, text='Salin Tree', style='Secondary.TButton', command=self.copy_tree_text, state='disabled')
        self.copy_tree_btn.pack(side='left', padx=(8, 0))

        self.path_label = ttk.Label(top, text='Belum dipilih', style='Muted.TLabel')
        self.path_label.pack(side='left', padx=10)

        search_row = ttk.Frame(self)
        search_row.pack(fill='x', padx=6, pady=(0, 4))
        ttk.Label(search_row, text='Cari', style='Muted.TLabel').pack(side='left')
        self.search_var = tk.StringVar()
        self.search_var.trace_add('write', self._on_search_change)
        self.search_entry = ttk.Entry(search_row, textvariable=self.search_var, state='disabled')
        self.search_entry.pack(side='left', fill='x', expand=True, padx=(6, 0), pady=2)

        tree_frame = ttk.Frame(self)
        tree_frame.pack(fill='both', expand=True, padx=6, pady=(0, 6))

        self.tree = ttk.Treeview(tree_frame, show='tree')
        self.tree.pack(side='left', fill='both', expand=True)

        self.tree_scroll = ttk.Scrollbar(tree_frame, orient='vertical', command=self.tree.yview)
        self.tree_scroll.pack(side='right', fill='y')
        self.tree.configure(yscrollcommand=self.tree_scroll.set)

        self.tree.bind('<Double-1>', self.on_double_click)
        self.tree.bind('<Button-3>', self.on_right_click)   # klik kanan Windows/Linux
        self.tree.bind('<Button-2>', self.on_right_click)   # klik kanan sebagian Mac
        self.tree.bind('<<TreeviewOpen>>', self._on_tree_open)
        self.tree.bind('<<TreeviewClose>>', self._on_tree_close)
        self.tree.bind('<<TreeviewSelect>>', self.on_select)
        self.tree.bind('<F2>', lambda e: self._shortcut_rename())
        self.tree.bind('<Delete>', lambda e: self._shortcut_delete())

        self.status = ttk.Label(self, text='—', style='StatusMuted.TLabel')
        self.status.pack(fill='x', padx=6, pady=(0, 6))

        self.menu = tk.Menu(self, tearoff=0)
        self._menu_target = None

    # ---------------- pilih folder & scan (lazy) ----------------

    def pick_folder(self):
        folder = filedialog.askdirectory(title='Pilih folder')
        if not folder:
            return
        self.root_path = Path(folder)
        self.open_paths = {str(self.root_path)}   # level pertama otomatis terbuka
        self._suppress_search = True
        try:
            self.search_var.set('')
        finally:
            self._suppress_search = False
        self.search_entry.configure(state='normal')
        self.new_folder_btn.configure(state='normal')
        self.expand_btn.configure(state='normal')
        self.collapse_btn.configure(state='normal')
        self.copy_tree_btn.configure(state='normal')
        self.path_label.configure(text=str(self.root_path))
        self._rebuild_tree()
        self._schedule_poll()

    def _schedule_poll(self):
        if self.poll_job:
            self.after_cancel(self.poll_job)
        self.poll_job = self.after(POLL_MS, self._poll)

    def _poll(self):
        if self.root_path and self.root_path.exists() and not self._search_mode:
            self._refresh_visible_dirs()
        self._schedule_poll()

    @staticmethod
    def _is_dir_entry(entry) -> bool:
        try:
            return entry.is_dir(follow_symlinks=False)
        except OSError:
            return False

    @classmethod
    def _list_dir(cls, path):
        """Daftar isi satu folder (non-rekursif): [(name, kind, full_path)]."""
        try:
            entries = list(os.scandir(path))
        except (PermissionError, FileNotFoundError, OSError):
            return []
        entries.sort(key=lambda e: (not cls._is_dir_entry(e), e.name.lower()))
        result = []
        for e in entries:
            kind = 'folder' if cls._is_dir_entry(e) else 'file'
            result.append((e.name, kind, str(Path(path) / e.name)))
        return result

    def _scan_recursive(self, path):
        """Snapshot rekursif format lama: [(name, 'folder'|'file', children|None)].
        Dipakai hanya untuk fitur search & salin tree (dengan progress di background)."""
        result = []
        for name, kind, full in self._list_dir(path):
            if kind == 'folder':
                result.append((name, 'folder', self._scan_recursive(full)))
            else:
                result.append((name, 'file', None))
        return result

    def _rebuild_tree(self):
        if not self.root_path or not self.root_path.exists():
            return
        self._suppress_open_events = True
        try:
            yview = self.tree.yview()
            selected = self.tree.selection()
            self.tree.delete(*self.tree.get_children(''))
            self._item_order = []
            self._loaded_nodes = set()
            self._dir_cache = {}

            root_iid = str(self.root_path)
            self.tree.insert('', 'end', iid=root_iid,
                             text=f'{FOLDER_ICON} {self.root_path.name}',
                             open=True, values=(str(self.root_path),))
            self._item_order.append((root_iid, ''))
            self._load_children(root_iid, str(self.root_path))

            try:
                self.tree.yview_moveto(yview[0])
            except Exception:
                pass
            if selected and self.tree.exists(selected[0]):
                try:
                    self.tree.selection_set(selected[0])
                except Exception:
                    pass
        finally:
            self._suppress_open_events = False
        self._update_status()

    def _insert_child(self, parent_iid, name, kind, full_path):
        iid = self._unique_iid(full_path)
        if kind == 'folder':
            is_open = full_path in self.open_paths
            self.tree.insert(parent_iid, 'end', iid=iid,
                             text=f'{FOLDER_ICON} {name}',
                             open=is_open, values=(full_path,))
            self._item_order.append((iid, parent_iid))
            # Placeholder supaya panah expand selalu muncul di folder yang belum dimuat
            self.tree.insert(iid, 'end', iid=f'{iid}\x00ph', text='', values=('',))
            if is_open:
                self._load_children(iid, full_path)
        else:
            self.tree.insert(parent_iid, 'end', iid=iid,
                             text=f'{file_icon(name)} {name}',
                             values=(full_path,))
            self._item_order.append((iid, parent_iid))
        return iid

    def _purge_loaded_subtree(self, iid):
        """Hapus status 'sudah dimuat' untuk node ini dan semua turunannya (sebelum dihapus dari tree)."""
        self._loaded_nodes.discard(iid)
        self._dir_cache.pop(iid, None)
        for c in self.tree.get_children(iid):
            self._purge_loaded_subtree(c)

    def _load_children(self, node_id, full_path, force=False):
        """Muat isi satu folder (hanya folder ini, bukan seluruh subtree kecuali sedang open)."""
        if not force and node_id in self._loaded_nodes:
            return
        if not os.path.isdir(full_path):
            return
        entries = self._list_dir(full_path)
        for c in self.tree.get_children(node_id):
            self._purge_loaded_subtree(c)
            self.tree.delete(c)
        self._dir_cache[node_id] = entries
        self._loaded_nodes.add(node_id)
        for name, kind, child_path in entries:
            self._insert_child(node_id, name, kind, child_path)

    def _refresh_visible_dirs(self):
        """Polling ringan: hanya cek folder root + folder yang sedang terbuka."""
        root_iid = str(self.root_path)
        candidates = []
        if self.tree.exists(root_iid):
            candidates.append(root_iid)
        for node_id in list(self._loaded_nodes):
            if node_id == root_iid:
                continue
            if not self.tree.exists(node_id):
                self._loaded_nodes.discard(node_id)
                self._dir_cache.pop(node_id, None)
                continue
            if self._get_path(node_id) in self.open_paths:
                candidates.append(node_id)
        for node_id in candidates:
            if not self.tree.exists(node_id):
                continue
            path = self._get_path(node_id)
            if not os.path.isdir(path):
                continue
            entries = self._list_dir(path)
            if entries != self._dir_cache.get(node_id):
                self._suppress_open_events = True
                try:
                    self._load_children(node_id, path, force=True)
                finally:
                    self._suppress_open_events = False

    def _unique_iid(self, path):
        """Buat iid unik — tambah suffix kalau path sudah ada (duplikat di Google Drive)."""
        if not self.tree.exists(path):
            return path
        i = 2
        while self.tree.exists(f'{path}\x00#{i}'):
            i += 1
        return f'{path}\x00#{i}'

    def _get_path(self, iid):
        """Ambil path asli dari iid (strip suffix duplikat jika ada)."""
        return iid.split('\x00#')[0] if '\x00#' in iid else iid

    def _on_tree_open(self, event=None):
        iid = self.tree.focus()
        if not iid or self._suppress_open_events:
            return
        real_path = self._get_path(iid)
        self.open_paths.add(real_path)
        if self._search_mode:
            return
        if os.path.isdir(real_path):
            self._load_children(iid, real_path)

    def _on_tree_close(self, event=None):
        iid = self.tree.focus()
        if not iid or self._suppress_open_events:
            return
        real_path = self._get_path(iid)
        self.open_paths.discard(real_path)
        # Buka lagi nanti akan memuat ulang isi folder agar tidak basi
        self._loaded_nodes.discard(iid)
        self._dir_cache.pop(iid, None)

    def refresh(self, force=True):
        """Refresh paksa (dipakai setelah rename / buat folder / hapus)."""
        self._rebuild_tree()

    # ---------------- klik: buka file / salin path ----------------

    def on_double_click(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        real_path = self._get_path(iid)
        if os.path.isfile(real_path):
            open_with_default_app(real_path)
        # kalau folder, biarkan perilaku bawaan Treeview yang expand/collapse

    def on_right_click(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        self.tree.selection_set(iid)
        self._menu_target = iid
        real_path = self._get_path(iid)
        is_file = os.path.isfile(real_path)
        ext = Path(real_path).suffix.lower() if is_file else ''

        self.menu.delete(0, 'end')
        self.menu.add_command(label='Buka', command=self._menu_open)
        self.menu.add_separator()
        self.menu.add_command(label='Ganti Nama', command=self._menu_rename)
        self.menu.add_command(label='Buat Folder Baru di Sini', command=self._menu_new_folder)
        self.menu.add_command(label='Hapus', command=self._menu_delete)
        self.menu.add_separator()

        if is_file:
            self.menu.add_command(label='Kirim ke Tab Upload ke Drive', command=self._menu_send_to_upload)
            if ext in (IMAGE_EXTS_NATIVE | IMAGE_EXTS_PILLOW):
                self.menu.add_command(label='Salin Gambar ke Clipboard', command=self._menu_copy_image)
            self.menu.add_separator()

        self.menu.add_command(label='Salin Path Lengkap', command=self._menu_copy)
        self.menu.tk_popup(event.x_root, event.y_root)

    def _shortcut_rename(self):
        focus_iid = self.tree.focus()
        if focus_iid:
            self._menu_target = focus_iid
            self._menu_rename()

    def _shortcut_delete(self):
        focus_iid = self.tree.focus()
        if focus_iid:
            self._menu_target = focus_iid
            self._menu_delete()

    def _toolbar_new_folder(self):
        focus_iid = self.tree.focus()
        self._menu_target = focus_iid if focus_iid else str(self.root_path)
        self._menu_new_folder()

    def _menu_open(self):
        if self._menu_target:
            open_with_default_app(self._get_path(self._menu_target))

    def _menu_rename(self):
        if not self._menu_target:
            return
        old_path = Path(self._get_path(self._menu_target))
        if not old_path.exists():
            messagebox.showerror('Error', 'File atau folder tidak ditemukan.')
            return

        is_folder = old_path.is_dir()
        item_type = 'Folder' if is_folder else 'File'
        new_name = simpledialog.askstring(
            f'Ganti Nama {item_type}',
            f'Masukkan nama baru untuk {item_type.lower()}:',
            initialvalue=old_path.name,
            parent=self
        )
        if not new_name or new_name.strip() == '' or new_name == old_path.name:
            return

        new_name = new_name.strip()
        new_path = old_path.parent / new_name

        if new_path.exists():
            messagebox.showerror('Gagal', f'{item_type} dengan nama "{new_name}" sudah ada.')
            return

        try:
            old_path.rename(new_path)
            if is_folder:
                if str(old_path) in self.open_paths:
                    self.open_paths.discard(str(old_path))
                    self.open_paths.add(str(new_path))
            self.refresh(force=True)
            self.status.configure(text=f'Berhasil ganti nama: {new_name}')
            self.after(2800, self._update_status)
        except Exception as e:
            messagebox.showerror('Gagal Mengganti Nama', f'Error: {e}')

    def _menu_new_folder(self):
        target_dir = self.root_path
        if self._menu_target:
            p = Path(self._get_path(self._menu_target))
            if p.is_dir():
                target_dir = p
            elif p.is_file():
                target_dir = p.parent

        if not target_dir or not target_dir.exists():
            messagebox.showwarning('Peringatan', 'Pilih folder terlebih dahulu.')
            return

        folder_name = simpledialog.askstring(
            'Tambah Folder Baru',
            f'Nama folder baru (di dalam "{target_dir.name}"):',
            parent=self
        )
        if not folder_name or folder_name.strip() == '':
            return

        folder_name = folder_name.strip()
        new_folder_path = target_dir / folder_name

        if new_folder_path.exists():
            messagebox.showerror('Gagal', f'Folder "{folder_name}" sudah ada.')
            return

        try:
            new_folder_path.mkdir(parents=True, exist_ok=False)
            self.open_paths.add(str(target_dir))
            self.refresh(force=True)
            self.status.configure(text=f'Folder baru dibuat: {folder_name}')
            self.after(2800, self._update_status)
        except Exception as e:
            messagebox.showerror('Gagal Membuat Folder', f'Error: {e}')

    def _menu_delete(self):
        if not self._menu_target:
            return
        target_path = Path(self._get_path(self._menu_target))
        if not target_path.exists():
            messagebox.showerror('Error', 'File atau folder tidak ditemukan.')
            return

        if self.root_path and target_path == self.root_path:
            messagebox.showwarning('Peringatan', 'Tidak bisa menghapus root folder yang sedang dibuka.')
            return

        is_folder = target_path.is_dir()
        item_type = 'Folder' if is_folder else 'File'
        confirm_msg = f'Apakah Anda yakin ingin menghapus {item_type.lower()}:\n"{target_path.name}"?'
        if is_folder:
            confirm_msg += '\n\nSemua isi di dalam folder ini juga akan terhapus!'

        if not messagebox.askyesno(f'Konfirmasi Hapus {item_type}', confirm_msg, icon='warning', parent=self):
            return

        try:
            if is_folder:
                shutil.rmtree(str(target_path))
                self.open_paths.discard(str(target_path))
            else:
                target_path.unlink()

            self.refresh(force=True)
            self.status.configure(text=f'{item_type} berhasil dihapus: {target_path.name}')
            self.after(2800, self._update_status)
        except Exception as e:
            messagebox.showerror('Gagal Menghapus', f'Error: {e}')

    def _menu_send_to_upload(self):
        if self._menu_target:
            real_path = self._get_path(self._menu_target)
            if hasattr(self.app_root, 'send_to_upload'):
                self.app_root.send_to_upload(real_path)

    def _menu_copy_image(self):
        if self._menu_target:
            real_path = self._get_path(self._menu_target)
            copy_to_clipboard(self.app_root, real_path)
            self.status.configure(text=f'Gambar disalin ke clipboard: {Path(real_path).name}')
            self.after(2800, self._update_status)

    def _menu_copy(self):
        if self._menu_target:
            real_path = self._get_path(self._menu_target)
            copy_to_clipboard(self.app_root, real_path)
            self.status.configure(text=f'Disalin: {real_path}')
            self.after(2800, self._update_status)

    # ---------------- preview file ----------------

    def on_select(self, event):
        """Saat file diklik 1x di tree, tampilkan preview di panel samping."""
        iid = self.tree.focus()
        if not iid:
            return
        real_path = self._get_path(iid)
        if os.path.isfile(real_path) and self.preview_panel:
            self.preview_panel.show_file(real_path)

    # ---------------- salin seluruh struktur tree ----------------

    def copy_tree_text(self):
        if not self.root_path:
            return
        self.status.configure(text='Memindai struktur folder...')
        root_path = self.root_path

        def worker():
            snapshot = self._scan_recursive(str(root_path))
            text = build_tree_text(root_path.name, snapshot)
            try:
                self.after(0, self._finish_copy_tree, text)
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _finish_copy_tree(self, text):
        copy_to_clipboard(self.app_root, text)
        self.status.configure(text=f'Struktur tree disalin ({len(text.splitlines())} baris)')
        self.after(2800, self._update_status)

    # ---------------- expand / collapse / search ----------------

    def expand_all(self):
        self._suppress_open_events = True
        try:
            stack = list(self.tree.get_children(''))
            while stack:
                iid = stack.pop()
                if str(iid).endswith('\x00ph'):
                    continue
                path = self._get_path(iid)
                if not os.path.isdir(path):
                    continue
                self.open_paths.add(path)
                self.tree.item(iid, open=True)
                if not self._search_mode:
                    self._load_children(iid, path)
                stack.extend(self.tree.get_children(iid))
        finally:
            self._suppress_open_events = False

    def collapse_all(self):
        self._suppress_open_events = True
        try:
            stack = list(self.tree.get_children(''))
            while stack:
                iid = stack.pop()
                if str(iid).endswith('\x00ph'):
                    continue
                path = self._get_path(iid)
                if os.path.isdir(path):
                    self.open_paths.discard(path)
                    self._loaded_nodes.discard(iid)
                    self._dir_cache.pop(iid, None)
                try:
                    self.tree.item(iid, open=False)
                except Exception:
                    pass
                stack.extend(self.tree.get_children(iid))
        finally:
            self._suppress_open_events = False

    # ---------------- search (background, full recursive) ----------------

    def _on_search_change(self, *args):
        if self._suppress_search:
            return
        query = self.search_var.get().strip()
        self._search_token += 1
        if self._search_after_id is not None:
            try:
                self.after_cancel(self._search_after_id)
            except Exception:
                pass
            self._search_after_id = None
        if not self.root_path or not self.root_path.exists():
            return
        if not query:
            if self._search_mode:
                self._search_mode = False
                self._rebuild_tree()
            else:
                self._update_status()
            return
        token = self._search_token
        self._search_after_id = self.after(
            350, lambda q=query, t=token: self._start_search(q, t))

    def _start_search(self, query, token):
        self._search_after_id = None
        if token != self._search_token or not self.root_path:
            return
        self.status.configure(text=f'Mencari "{query}"...')
        root_path = self.root_path

        def worker():
            snapshot = self._scan_recursive(str(root_path))
            try:
                self.after(0, self._show_search_results, query, token, snapshot)
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _show_search_results(self, query, token, snapshot):
        if token != self._search_token or not self.root_path:
            return
        if self.search_var.get().strip() != query:
            return
        self._search_mode = True
        q = query.lower()
        matches = [0]

        def filter_tree(entries, parent_full):
            out = []
            for name, kind, children in entries:
                full = str(Path(parent_full) / name)
                self_match = q in name.lower()
                if kind == 'folder':
                    sub = filter_tree(children or [], full)
                    if self_match or sub:
                        out.append((name, 'folder', full, sub, self_match))
                elif self_match:
                    out.append((name, 'file', full, None, True))
            return out

        filtered = filter_tree(snapshot, str(self.root_path))

        self._suppress_open_events = True
        try:
            self.tree.delete(*self.tree.get_children(''))
            self._item_order = []
            self._loaded_nodes = set()
            self._dir_cache = {}
            root_iid = str(self.root_path)
            self.tree.insert('', 'end', iid=root_iid,
                             text=f'{FOLDER_ICON} {self.root_path.name}',
                             open=True, values=(str(self.root_path),))
            self._item_order.append((root_iid, ''))

            def insert(entries, parent_iid):
                for name, kind, full, sub, self_match in entries:
                    iid = self._unique_iid(full)
                    if kind == 'folder':
                        if self_match:
                            matches[0] += 1
                        has_sub = bool(sub)
                        self.tree.insert(parent_iid, 'end', iid=iid,
                                         text=f'{FOLDER_ICON} {name}',
                                         open=has_sub, values=(full,))
                        self._item_order.append((iid, parent_iid))
                        insert(sub or [], iid)
                    else:
                        matches[0] += 1
                        self.tree.insert(parent_iid, 'end', iid=iid,
                                         text=f'{file_icon(name)} {name}',
                                         values=(full,))
                        self._item_order.append((iid, parent_iid))

            insert(filtered, root_iid)
        finally:
            self._suppress_open_events = False

        self.status.configure(text=f'{matches[0]} cocok untuk "{query}"')

    def _update_status(self):
        if self.search_var.get().strip():
            return  # biar tidak menimpa info hasil pencarian
        now = datetime.datetime.now().strftime('%H:%M:%S')
        self.status.configure(text=f'Auto-sync setiap {POLL_MS // 1000} dtk · terakhir {now}')
