"""Jendela utama aplikasi Lumina dengan lazy tab (panel dibuat saat tab dipilih)."""

import tkinter as tk
from tkinter import ttk

from .constants import SPREADSHEET_URL
from .utils import get_app_base_dirs
from .theme import ThemeManager, style_menu
from .preview_panel import PreviewPanel
from .folder_panel import FolderPanel
from .spreadsheet_panel import SpreadsheetPanel
from .drive_panel import DriveUploadPanel
from .task_note_panel import TaskNotePanel
from .todo_panel import ToDoListPanel
from .news_panel import NewsPanel


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Lumina')
        self.geometry('1280x720')
        self.minsize(1024, 640)

        self._app_icon = None
        self._lazy_tabs = {}      # holder_widget -> (key, text, builder)
        self._holders = {}        # key -> holder_widget
        self._panels = {}         # key -> panel_widget
        self._pending_keys = set()
        self._materializing = False

        # Tema harus aktif sebelum widget dibuat agar style ttk sudah benar
        self.theme = ThemeManager()
        self.theme.start(self)

        self._load_icon()
        self._build_layout()
        self.theme.register(self._apply_theme)

        # Tab Folder pertama langsung dibuat (tab yang aktif saat aplikasi dibuka)
        self.add_panel()

        # Tab lain dibuat lazy saat pertama kali dipilih
        self._add_lazy_tab('task', 'Tugas & Catat', self._build_task_note_panel)
        self._add_lazy_tab('todo', 'To Do List', self._build_todo_panel)
        self._add_lazy_tab('spreadsheet', 'Spreadsheet', self._build_spreadsheet_panel)
        self._add_lazy_tab('drive', 'Upload ke Drive', self._build_drive_panel)
        self._add_lazy_tab('news', 'Berita', self._build_news_panel)

        self.notebook.bind('<<NotebookTabChanged>>', self._on_tab_changed)

    # ---------------- icon & layout ----------------

    def _load_icon(self):
        """Load Icon / Logo aplikasi otomatis jika file tersedia."""
        for base_dir in get_app_base_dirs():
            for icon_name in ('logo.ico', 'icon.ico', 'logo.png', 'icon.png'):
                icon_path = base_dir / icon_name
                if icon_path.exists():
                    try:
                        if icon_name.endswith('.ico'):
                            self.iconbitmap(str(icon_path))
                        else:
                            self._app_icon = tk.PhotoImage(file=str(icon_path))
                            self.iconphoto(True, self._app_icon)
                        return
                    except Exception:
                        pass

    def _build_layout(self):
        # ---- Header bar ----
        header = ttk.Frame(self, style='Header.TFrame')
        header.pack(fill='x')

        header_inner = ttk.Frame(header, style='Header.TFrame')
        header_inner.pack(fill='x', padx=16, pady=(10, 8))

        ttk.Label(header_inner, text='Lumina', style='Brand.TLabel').pack(side='left')

        # Tombol menu tema (Terang / Gelap / Ikuti Sistem)
        self._theme_mode_var = tk.StringVar(value=self.theme.mode)
        self.theme_var = tk.StringVar(value='Tema: ' + self.theme.mode_label())
        self.theme_btn = ttk.Menubutton(header_inner, textvariable=self.theme_var, style='TMenubutton')
        self.theme_btn.pack(side='right', padx=(8, 0))
        self.theme_menu = tk.Menu(self.theme_btn, tearoff=0)
        for key, label in (('light', 'Terang'), ('dark', 'Gelap'), ('system', 'Ikuti Sistem')):
            self.theme_menu.add_radiobutton(
                label=label, variable=self._theme_mode_var, value=key,
                command=lambda k=key: self.theme.set_mode(k))
        self.theme_btn.configure(menu=self.theme_menu)

        ttk.Button(header_inner, text='+ Tambah Folder', style='Primary.TButton',
                   command=self.add_panel).pack(side='right')

        ttk.Separator(self, orient='horizontal').pack(fill='x')

        # ---- Konten tab ----
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill='both', expand=True, padx=12, pady=(10, 6))

        # ---- Footer ----
        ttk.Separator(self, orient='horizontal').pack(fill='x')
        footer = ttk.Frame(self, style='Header.TFrame')
        footer.pack(fill='x')
        footer_inner = ttk.Frame(footer, style='Header.TFrame')
        footer_inner.pack(fill='x', padx=16, pady=5)
        ttk.Label(
            footer_inner,
            text='Klik 2x file untuk membuka dengan aplikasi default · klik kanan untuk menu lainnya',
            style='HeaderMuted.TLabel',
        ).pack(side='left')
        ttk.Label(footer_inner, text='© Azhar X Antigravity 2026',
                  style='Footer.TLabel').pack(side='right')

    def _apply_theme(self, t):
        try:
            style_menu(self.theme_menu, t)
        except Exception:
            pass
        try:
            if hasattr(self, 'theme_var'):
                self.theme_var.set('Tema: ' + self.theme.mode_label())
                self._theme_mode_var.set(self.theme.mode)
        except Exception:
            pass

    # ---------------- folder tabs ----------------

    def add_panel(self):
        paned = ttk.PanedWindow(self.notebook, orient='horizontal')
        preview = PreviewPanel(paned, self)
        panel = FolderPanel(paned, self, preview_panel=preview)
        paned.add(panel, weight=2)
        paned.add(preview, weight=3)
        idx = len([t for t in self.notebook.tabs() if 'Folder' in self.notebook.tab(t, 'text')]) + 1
        self.notebook.add(paned, text=f'Folder {idx}')
        self.notebook.select(paned)

    # ---------------- lazy tabs ----------------

    def _add_lazy_tab(self, key, text, builder):
        holder = ttk.Frame(self.notebook)
        ttk.Label(holder, text=f'Memuat {text} ...', style='Muted.TLabel').pack(expand=True)
        self.notebook.add(holder, text=text)
        self._lazy_tabs[holder] = (key, text, builder)
        self._holders[key] = holder

    def _on_tab_changed(self, event=None):
        if self._materializing:
            return
        try:
            current = self.notebook.nametowidget(self.notebook.select())
        except Exception:
            return
        info = self._lazy_tabs.get(current)
        if not info:
            return
        key = info[0]
        if key in self._pending_keys:
            return
        self._pending_keys.add(key)
        # Jadwalkan agar event loop sempat menggambar label "Memuat..." dulu
        self.after(0, lambda k=key: self._materialize_key(k))

    def _materialize_key(self, key):
        self._pending_keys.discard(key)
        panel = self._panels.get(key)
        if panel is not None:
            try:
                if panel.winfo_exists():
                    return panel
            except Exception:
                pass
        holder = self._holders.get(key)
        info = self._lazy_tabs.get(holder) if holder is not None else None
        if info is None:
            return None
        _, text, builder = info
        try:
            index = self.notebook.index(holder)
        except Exception:
            return None

        self._materializing = True
        try:
            panel = builder()
            self._panels[key] = panel
            self.notebook.insert(index, panel, text=text)
            self.notebook.forget(holder)
            holder.destroy()
            self._lazy_tabs.pop(holder, None)
            self._holders.pop(key, None)
            self.notebook.select(panel)
        finally:
            self._materializing = False
        return panel

    def _ensure_panel(self, key):
        panel = self._panels.get(key)
        if panel is not None:
            try:
                if panel.winfo_exists():
                    return panel
            except Exception:
                pass
        return self._materialize_key(key)

    def _build_task_note_panel(self):
        self.task_note_panel = TaskNotePanel(self.notebook, self)
        return self.task_note_panel

    def _build_todo_panel(self):
        self.todo_panel = ToDoListPanel(self.notebook, self)
        return self.todo_panel

    def _build_spreadsheet_panel(self):
        # Kalau SPREADSHEET_URL di atas sudah diisi link asli, otomatis dimuat.
        # Kalau masih placeholder, tab tetap dibuat kosong -> tinggal tempel link-nya di kolom input.
        prefill = '' if 'GANTI_DENGAN_ID_SPREADSHEET_KAMU' in SPREADSHEET_URL else SPREADSHEET_URL
        return SpreadsheetPanel(self.notebook, self, prefill)

    def _build_drive_panel(self):
        self.upload_panel = DriveUploadPanel(self.notebook, self)
        return self.upload_panel

    def _build_news_panel(self):
        self.news_panel = NewsPanel(self.notebook, self)
        return self.news_panel

    def send_to_upload(self, file_path: str):
        """Kirim file apa saja (gambar, dokumen, spreadsheet, presentasi, kode, dll.) langsung ke tab upload dan aktifkan tab-nya."""
        panel = self._ensure_panel('drive')
        if panel is not None and hasattr(panel, 'load_file_from_path'):
            panel.load_file_from_path(file_path)
            self.notebook.select(panel)


def main():
    app = App()
    app.mainloop()


if __name__ == '__main__':
    main()
