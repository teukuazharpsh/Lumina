"""Panel preview file: kode dengan syntax highlighting, gambar, PDF, atau tabel CSV."""

import io
import os
import csv
import re
from pathlib import Path

import tkinter as tk
from tkinter import ttk

from .constants import (
    MAX_PREVIEW_BYTES,
    LANG_KEYWORDS,
    EXT_TO_LANG,
    CODE_EXTS,
    IMAGE_EXTS_NATIVE,
    IMAGE_EXTS_PILLOW,
    TABLE_EXTS,
    PDF_EXTS,
    APP_HINTS,
)
from .utils import file_icon, open_with_default_app


class PreviewPanel(ttk.Frame):
    """Panel preview file: kode dengan syntax highlighting, gambar, PDF, atau tabel CSV."""

    def __init__(self, master, app_root: tk.Tk):
        super().__init__(master)
        self.app_root = app_root
        self._current_path = None
        self._photo_ref = None

        # State Image Preview
        self._img_orig_pil = None
        self._img_orig_native = None
        self._img_orig_size = (0, 0)
        self._img_size_bytes = 0
        self._img_zoom = 1.0

        # State PDF Preview
        self._pdf_path = None
        self._pdf_total_pages = 0
        self._pdf_page_idx = 0   # halaman yang sedang ditampilkan (0-indexed)
        self._pdf_zoom = 1.5     # faktor zoom awal
        self._pdf_size_bytes = 0

        # State Code Preview
        self._code_font_size = 10

        self._tokens = self.app_root.theme.tokens()
        self._code_theme = self._tokens['code']

        self._build_ui()
        try:
            self.app_root.theme.register(self._apply_theme)
        except Exception:
            pass

    def _apply_theme(self, t):
        self._tokens = t
        ct = t['code']
        self._code_theme = ct

        # Frame & canvas berlatar kode
        for widget in (self.code_frame, self._code_top, self.image_frame,
                       self._img_canvas_frame, self.img_canvas,
                       self.img_label, self.pdf_frame, self._pdf_canvas_frame,
                       self.pdf_canvas, self.pdf_img_label, self.msg_frame):
            try:
                widget.configure(bg=ct['bg'])
            except Exception:
                pass

        # Toolbar (gelap di mode apa pun, mengikuti palet kode)
        for bar in (self._code_toolbar, self._img_toolbar, self._pdf_nav):
            try:
                bar.configure(bg=ct['lineno_bg'])
            except Exception:
                pass
        for lbl in (self.code_font_label, self.img_zoom_label, self.pdf_zoom_label):
            try:
                lbl.configure(bg=ct['lineno_bg'], fg=ct['fg'])
            except Exception:
                pass
        for lbl in (self.code_path_label, self.img_path_label, self.pdf_page_label):
            try:
                lbl.configure(bg=ct['lineno_bg'], fg=ct['fg'])
            except Exception:
                pass

        # Text widget kode & nomor baris
        try:
            self.code_text.configure(
                bg=ct['bg'], fg=ct['fg'], insertbackground=ct['fg'],
                selectbackground=ct['select_bg'], selectforeground=ct['fg'],
            )
            self.line_numbers.configure(
                bg=ct['lineno_bg'], fg=ct['lineno_fg'],
                selectbackground=ct['lineno_bg'], selectforeground=ct['lineno_fg'],
            )
            self.msg_label.configure(bg=ct['bg'], fg=ct['fg'])
        except Exception:
            pass

        # Warna syntax highlighting
        reserved = ('bg', 'fg', 'lineno_bg', 'lineno_fg', 'select_bg', 'name')
        for tag, color in ct.items():
            if tag in reserved or not isinstance(color, str):
                continue
            try:
                self.code_text.tag_configure(tag, foreground=color)
            except Exception:
                pass

    def _build_ui(self):
        # Header
        self.header = ttk.Label(self, text='Klik file untuk preview', style='Section.TLabel')
        self.header.pack(fill='x', padx=8, pady=(8, 4))
        ttk.Separator(self, orient='horizontal').pack(fill='x', padx=8)

        # Body container — hanya satu view yang tampil pada satu waktu
        self.body = ttk.Frame(self)
        self.body.pack(fill='both', expand=True)

        # ---- Code view (Text + line numbers) ----
        self.code_frame = tk.Frame(self.body, bg=self._code_theme['bg'])

        # Toolbar atas code view
        self._code_toolbar = code_toolbar = tk.Frame(self.code_frame, bg=self._code_theme['lineno_bg'])
        code_toolbar.pack(fill='x')

        self.code_zoom_out_btn = ttk.Button(
            code_toolbar, text='-', width=3, command=self._code_zoom_out)
        self.code_zoom_out_btn.pack(side='left', padx=(6, 2), pady=4)

        self.code_font_label = tk.Label(
            code_toolbar, text='10pt', bg=self._code_theme['lineno_bg'], fg=self._code_theme['fg'],
            font=('Segoe UI', 9), width=5)
        self.code_font_label.pack(side='left', padx=2)

        self.code_zoom_in_btn = ttk.Button(
            code_toolbar, text='+', width=3, command=self._code_zoom_in)
        self.code_zoom_in_btn.pack(side='left', padx=2, pady=4)

        self.code_zoom_reset_btn = ttk.Button(
            code_toolbar, text='Reset', width=5, command=self._code_zoom_reset)
        self.code_zoom_reset_btn.pack(side='left', padx=2, pady=4)

        self.code_open_btn = ttk.Button(
            code_toolbar, text='Buka dengan Aplikasi Default',
            command=self._open_external)
        self.code_open_btn.pack(side='right', padx=6, pady=4)

        self.code_path_label = tk.Label(
            code_toolbar, text='', bg=self._code_theme['lineno_bg'], fg=self._code_theme['fg'],
            font=('Segoe UI', 9), anchor='w')
        self.code_path_label.pack(side='left', padx=8, fill='x', expand=True)

        self._code_top = code_top = tk.Frame(self.code_frame, bg=self._code_theme['bg'])
        code_top.pack(fill='both', expand=True)

        self.line_numbers = tk.Text(
            code_top, width=5, padx=4, pady=8,
            bg=self._code_theme['lineno_bg'], fg=self._code_theme['lineno_fg'],
            bd=0, highlightthickness=0, state='disabled',
            font=('Consolas', self._code_font_size), takefocus=0, cursor='arrow',
            selectbackground=self._code_theme['lineno_bg'],
            selectforeground=self._code_theme['lineno_fg'],
        )
        self.line_numbers.pack(side='left', fill='y')

        self.code_text = tk.Text(
            code_top, wrap='none', padx=8, pady=8,
            bg=self._code_theme['bg'], fg=self._code_theme['fg'],
            insertbackground=self._code_theme['fg'],
            selectbackground=self._code_theme['select_bg'],
            bd=0, highlightthickness=0,
            font=('Consolas', self._code_font_size), state='disabled', cursor='arrow',
        )
        self.code_text.pack(side='left', fill='both', expand=True)

        code_vsb = ttk.Scrollbar(code_top, orient='vertical')
        code_vsb.pack(side='right', fill='y')
        code_hsb = ttk.Scrollbar(self.code_frame, orient='horizontal',
                                 command=self.code_text.xview)
        code_hsb.pack(fill='x')

        # Sync scroll antara line numbers dan code
        def _sync_scroll(*args):
            self.code_text.yview(*args)
            self.line_numbers.yview(*args)
        code_vsb.configure(command=_sync_scroll)
        self.code_text.configure(
            yscrollcommand=lambda *a: (code_vsb.set(*a),
                                       self.line_numbers.yview_moveto(a[0])),
            xscrollcommand=code_hsb.set,
        )

        # Mousewheel zoom & scroll horizontal untuk code view
        self.code_text.bind('<Control-MouseWheel>', self._on_code_ctrl_mousewheel)
        self.code_text.bind('<Shift-MouseWheel>',
            lambda e: self.code_text.xview_scroll(int(-1 * (e.delta / 120)), 'units'))

        # Daftarkan tag warna untuk syntax highlighting
        for tag, color in self._code_theme.items():
            if tag not in ('bg', 'fg', 'lineno_bg', 'lineno_fg', 'select_bg'):
                self.code_text.tag_configure(tag, foreground=color)

        # ---- Image view (Canvas + Dual Scrollbars + Zoom Controls) ----
        self.image_frame = tk.Frame(self.body, bg=self._code_theme['bg'])

        self._img_toolbar = img_toolbar = tk.Frame(self.image_frame, bg=self._code_theme['lineno_bg'])
        img_toolbar.pack(fill='x')

        self.img_zoom_out_btn = ttk.Button(
            img_toolbar, text='-', width=3, command=self._img_zoom_out)
        self.img_zoom_out_btn.pack(side='left', padx=(6, 2), pady=4)

        self.img_zoom_label = tk.Label(
            img_toolbar, text='100%', bg=self._code_theme['lineno_bg'], fg=self._code_theme['fg'],
            font=('Segoe UI', 9), width=6)
        self.img_zoom_label.pack(side='left', padx=2)

        self.img_zoom_in_btn = ttk.Button(
            img_toolbar, text='+', width=3, command=self._img_zoom_in)
        self.img_zoom_in_btn.pack(side='left', padx=2, pady=4)

        self.img_zoom_fit_btn = ttk.Button(
            img_toolbar, text='Fit', width=4, command=self._img_zoom_fit)
        self.img_zoom_fit_btn.pack(side='left', padx=2, pady=4)

        self.img_zoom_100_btn = ttk.Button(
            img_toolbar, text='100%', width=5, command=self._img_zoom_reset)
        self.img_zoom_100_btn.pack(side='left', padx=2, pady=4)

        self.img_open_btn = ttk.Button(
            img_toolbar, text='Buka dengan Aplikasi Default',
            command=self._open_external)
        self.img_open_btn.pack(side='right', padx=6, pady=4)

        self.img_path_label = tk.Label(
            img_toolbar, text='', bg=self._code_theme['lineno_bg'], fg=self._code_theme['fg'],
            font=('Segoe UI', 9), anchor='w')
        self.img_path_label.pack(side='left', padx=8, fill='x', expand=True)

        self._img_canvas_frame = img_canvas_frame = tk.Frame(self.image_frame, bg=self._code_theme['bg'])
        img_canvas_frame.pack(fill='both', expand=True)

        self.img_canvas = tk.Canvas(
            img_canvas_frame, bg=self._code_theme['bg'], highlightthickness=0)
        self.img_canvas.pack(side='left', fill='both', expand=True)

        img_vsb = ttk.Scrollbar(img_canvas_frame, orient='vertical',
                                command=self.img_canvas.yview)
        img_vsb.pack(side='right', fill='y')

        img_hsb = ttk.Scrollbar(self.image_frame, orient='horizontal',
                                command=self.img_canvas.xview)
        img_hsb.pack(fill='x')

        self.img_canvas.configure(xscrollcommand=img_hsb.set, yscrollcommand=img_vsb.set)

        self.img_label = tk.Label(self.img_canvas, bg=self._code_theme['bg'])
        self.img_canvas.create_window((0, 0), window=self.img_label, anchor='nw')

        self.img_label.bind('<Configure>',
            lambda e: self.img_canvas.configure(
                scrollregion=self.img_canvas.bbox('all')))

        # Mousewheel scroll & zoom bindings untuk gambar
        self.img_canvas.bind('<MouseWheel>', self._on_img_mousewheel)
        self.img_canvas.bind('<Control-MouseWheel>', self._on_img_ctrl_mousewheel)
        self.img_canvas.bind('<Shift-MouseWheel>', self._on_img_shift_mousewheel)
        self.img_label.bind('<MouseWheel>', self._on_img_mousewheel)
        self.img_label.bind('<Control-MouseWheel>', self._on_img_ctrl_mousewheel)
        self.img_label.bind('<Shift-MouseWheel>', self._on_img_shift_mousewheel)

        # ---- Table view (CSV) + Dual Scrollbars ----
        self.table_frame = ttk.Frame(self.body)

        table_container = ttk.Frame(self.table_frame)
        table_container.pack(fill='both', expand=True)

        self.table = ttk.Treeview(table_container, show='headings')
        tvsb = ttk.Scrollbar(table_container, orient='vertical',
                             command=self.table.yview)
        thsb = ttk.Scrollbar(self.table_frame, orient='horizontal',
                             command=self.table.xview)
        self.table.configure(yscrollcommand=tvsb.set, xscrollcommand=thsb.set)
        self.table.pack(side='left', fill='both', expand=True)
        tvsb.pack(side='right', fill='y')
        thsb.pack(fill='x')

        # ---- PDF view (rendered pages + navigasi + zoom + dual scrollbars) ----
        self.pdf_frame = tk.Frame(self.body, bg=self._code_theme['bg'])

        self._pdf_nav = pdf_nav = tk.Frame(self.pdf_frame, bg=self._code_theme['lineno_bg'])
        pdf_nav.pack(fill='x')
        self.pdf_prev_btn = ttk.Button(pdf_nav, text='Sebelumnya',
                                        command=self._pdf_prev)
        self.pdf_prev_btn.pack(side='left', padx=(6, 2), pady=4)
        self.pdf_page_label = tk.Label(pdf_nav, text='', bg=self._code_theme['lineno_bg'],
                                        fg=self._code_theme['fg'], font=('Segoe UI', 10))
        self.pdf_page_label.pack(side='left', padx=4)
        self.pdf_next_btn = ttk.Button(pdf_nav, text='Berikutnya',
                                        command=self._pdf_next)
        self.pdf_next_btn.pack(side='left', padx=(2, 8), pady=4)

        # PDF Zoom controls
        self.pdf_zoom_out_btn = ttk.Button(
            pdf_nav, text='-', width=3, command=self._pdf_zoom_out)
        self.pdf_zoom_out_btn.pack(side='left', padx=2, pady=4)

        self.pdf_zoom_label = tk.Label(
            pdf_nav, text='150%', bg=self._code_theme['lineno_bg'], fg=self._code_theme['fg'],
            font=('Segoe UI', 9), width=6)
        self.pdf_zoom_label.pack(side='left', padx=2)

        self.pdf_zoom_in_btn = ttk.Button(
            pdf_nav, text='+', width=3, command=self._pdf_zoom_in)
        self.pdf_zoom_in_btn.pack(side='left', padx=2, pady=4)

        self.pdf_zoom_reset_btn = ttk.Button(
            pdf_nav, text='100%', width=5, command=self._pdf_zoom_reset)
        self.pdf_zoom_reset_btn.pack(side='left', padx=2, pady=4)

        self.pdf_open_btn = ttk.Button(pdf_nav, text='Buka di PDF Reader',
                                        command=self._open_external)
        self.pdf_open_btn.pack(side='right', padx=6, pady=4)

        self._pdf_canvas_frame = pdf_canvas_frame = tk.Frame(self.pdf_frame, bg=self._code_theme['bg'])
        pdf_canvas_frame.pack(fill='both', expand=True)
        self.pdf_canvas = tk.Canvas(pdf_canvas_frame, bg=self._code_theme['bg'],
                                     highlightthickness=0)
        self.pdf_canvas.pack(side='left', fill='both', expand=True)

        pdf_vsb = ttk.Scrollbar(pdf_canvas_frame, orient='vertical',
                                 command=self.pdf_canvas.yview)
        pdf_vsb.pack(side='right', fill='y')

        pdf_hsb = ttk.Scrollbar(self.pdf_frame, orient='horizontal',
                                command=self.pdf_canvas.xview)
        pdf_hsb.pack(fill='x')

        self.pdf_canvas.configure(xscrollcommand=pdf_hsb.set, yscrollcommand=pdf_vsb.set)

        self.pdf_img_label = tk.Label(self.pdf_canvas, bg=self._code_theme['bg'])
        self.pdf_canvas.create_window((0, 0), window=self.pdf_img_label,
                                       anchor='nw')
        self.pdf_img_label.bind('<Configure>',
            lambda e: self.pdf_canvas.configure(
                scrollregion=self.pdf_canvas.bbox('all')))

        # Scroll & Zoom PDF dengan mousewheel
        self.pdf_canvas.bind('<MouseWheel>', self._on_pdf_mousewheel)
        self.pdf_canvas.bind('<Control-MouseWheel>', self._on_pdf_ctrl_mousewheel)
        self.pdf_canvas.bind('<Shift-MouseWheel>', self._on_pdf_shift_mousewheel)
        self.pdf_img_label.bind('<MouseWheel>', self._on_pdf_mousewheel)
        self.pdf_img_label.bind('<Control-MouseWheel>', self._on_pdf_ctrl_mousewheel)
        self.pdf_img_label.bind('<Shift-MouseWheel>', self._on_pdf_shift_mousewheel)

        # ---- Message view (error / unsupported) ----
        self.msg_frame = tk.Frame(self.body, bg=self._code_theme['bg'])
        self.msg_label = tk.Label(
            self.msg_frame, bg=self._code_theme['bg'], fg=self._code_theme['fg'],
            font=('Segoe UI', 11), wraplength=350, justify='center',
        )
        self.msg_label.pack(expand=True)
        self.open_ext_btn = ttk.Button(
            self.msg_frame, text='Buka dengan Aplikasi Default',
            command=self._open_external)
        self.open_ext_btn.pack(pady=(0, 20))

        # Footer / status bar
        self.footer = ttk.Label(self, text='', style='StatusMuted.TLabel')
        self.footer.pack(fill='x', padx=8, pady=(4, 8))

        # Tampilan awal: pesan instruksi
        self._show_view('msg')
        self.msg_label.configure(text='Pilih file di tree untuk melihat isinya')
        self.open_ext_btn.pack_forget()

    # ---- switching antar view ----

    def _show_view(self, view):
        """Tampilkan satu view, sembunyikan lainnya."""
        for w in (self.code_frame, self.image_frame,
                  self.table_frame, self.pdf_frame, self.msg_frame):
            w.pack_forget()
        widget = {'code': self.code_frame, 'image': self.image_frame,
                  'table': self.table_frame, 'pdf': self.pdf_frame,
                  'msg': self.msg_frame}.get(view)
        if widget:
            widget.pack(in_=self.body, fill='both', expand=True)

    # ---- entry point ----

    def show_file(self, path):
        """Dipanggil saat user klik file di tree — deteksi tipe lalu tampilkan."""
        if path == self._current_path:
            return  # sudah menampilkan file ini
        self._current_path = path
        name = Path(path).name
        ext = Path(path).suffix.lower()
        self.header.configure(text=f'{file_icon(name)} {name}', style='Section.TLabel')
        try:
            size = os.path.getsize(path)
        except OSError:
            self._show_msg('Tidak bisa membaca file.')
            return
        # PDF diproses terpisah (tanpa limit ukuran, render per halaman)
        if ext in PDF_EXTS:
            self._load_pdf(path, size)
            return
        if size > MAX_PREVIEW_BYTES:
            self._show_msg(
                f'File terlalu besar untuk preview\n'
                f'({size / 1024:.0f} KB > {MAX_PREVIEW_BYTES // 1024} KB)',
                show_open=True)
            return
        if ext in CODE_EXTS:
            self._load_code(path, ext, size)
        elif ext in IMAGE_EXTS_NATIVE or ext in IMAGE_EXTS_PILLOW:
            self._load_image_auto(path, size)
        elif ext in TABLE_EXTS:
            self._load_table(path, size)
        else:
            self._try_text_fallback(path, ext, size)

    # ---- text / code ----

    @staticmethod
    def _read_text(path):
        """Baca file teks dengan fallback encoding: UTF-8 → UTF-8 BOM → Latin-1."""
        for enc in ('utf-8', 'utf-8-sig', 'latin-1'):
            try:
                return Path(path).read_text(encoding=enc), enc
            except (UnicodeDecodeError, ValueError):
                continue
            except OSError:
                return None
        return None

    def _load_code(self, path, ext, size):
        result = self._read_text(path)
        if result is None:
            self._show_msg('Gagal membaca file.', show_open=True)
            return
        content, enc = result
        self._display_code(content, ext, size, enc)

    def _try_text_fallback(self, path, ext, size):
        """Coba baca sebagai teks biasa (untuk ekstensi yang tidak dikenal)."""
        result = self._read_text(path)
        if result is not None:
            content, enc = result
            if '\x00' not in content[:8192]:  # bukan binary
                self._display_code(content, ext, size, enc)
                return
        self._show_msg(
            f'Preview tidak tersedia untuk tipe {ext or "(tanpa ekstensi)"}',
            show_open=True)

    def _display_code(self, content, ext, size, enc='utf-8'):
        """Tampilkan kode di Text widget dengan syntax highlighting."""
        self._show_view('code')

        # Update tombol buka dengan nama aplikasi yang sesuai
        app_name = APP_HINTS.get(ext, 'Aplikasi Default')
        self.code_open_btn.configure(text=f'📂 Buka di {app_name}')
        if self._current_path:
            self.code_path_label.configure(text=str(self._current_path))

        # Isi konten
        self.code_text.configure(state='normal')
        self.code_text.delete('1.0', 'end')
        self.code_text.insert('1.0', content)
        self.code_text.configure(state='disabled')

        # Nomor baris
        line_count = content.count('\n') + (0 if content.endswith('\n') else 1)
        self.line_numbers.configure(state='normal')
        self.line_numbers.delete('1.0', 'end')
        self.line_numbers.insert(
            '1.0', '\n'.join(str(i) for i in range(1, line_count + 1)))
        self.line_numbers.configure(
            state='disabled', width=max(4, len(str(line_count)) + 1))

        # Syntax highlighting
        self._highlight(ext, content)

        # Scroll ke atas
        self.code_text.yview_moveto(0)
        self.line_numbers.yview_moveto(0)

        self.footer.configure(
            text=f'Baris: {line_count} · Ukuran: {self._fmt_size(size)} · {enc.upper()} · Font: {self._code_font_size}pt')

    def _code_zoom_in(self):
        self._code_font_size = min(32, self._code_font_size + 1)
        self._code_apply_font()

    def _code_zoom_out(self):
        self._code_font_size = max(7, self._code_font_size - 1)
        self._code_apply_font()

    def _code_zoom_reset(self):
        self._code_font_size = 10
        self._code_apply_font()

    def _code_apply_font(self):
        font_spec = ('Consolas', self._code_font_size)
        self.code_text.configure(font=font_spec)
        self.line_numbers.configure(font=font_spec)
        self.code_font_label.configure(text=f'{self._code_font_size}pt')

    def _on_code_ctrl_mousewheel(self, event):
        if event.delta > 0:
            self._code_zoom_in()
        else:
            self._code_zoom_out()
        return 'break'

    def _highlight(self, ext, content):
        """Apply syntax highlighting dengan regex pattern matching."""
        # Hapus tag lama
        for tag in self._code_theme:
            if tag not in ('bg', 'fg', 'lineno_bg', 'lineno_fg', 'select_bg'):
                self.code_text.tag_remove(tag, '1.0', 'end')

        # String literals
        if ext == '.py':
            self._tag_re(r'\"\"\"[\s\S]*?\"\"\"', 'string', content)
            self._tag_re(r"\'\'\'[\s\S]*?\'\'\'", 'string', content)
        self._tag_re(r'"(?:[^"\\]|\\.)*"', 'string', content)
        self._tag_re(r"'(?:[^'\\]|\\.)*'", 'string', content)

        # Komentar
        if ext in ('.py', '.yaml', '.yml', '.toml', '.cfg', '.ini'):
            self._tag_re(r'#[^\n]*', 'comment', content)
        elif ext in ('.c', '.cpp', '.h', '.hpp', '.cc', '.ino',
                     '.js', '.mjs', '.css'):
            self._tag_re(r'//[^\n]*', 'comment', content)
            self._tag_re(r'/\*[\s\S]*?\*/', 'comment', content)
        elif ext in ('.html', '.xml'):
            self._tag_re(r'<!--[\s\S]*?-->', 'comment', content)

        # Keyword bahasa
        lang = EXT_TO_LANG.get(ext)
        if lang and lang in LANG_KEYWORDS:
            self._tag_re(LANG_KEYWORDS[lang]['keywords'], 'keyword', content)
            self._tag_re(LANG_KEYWORDS[lang]['builtins'], 'builtin', content)

        # Angka
        self._tag_re(r'\b\d+\.?\d*(?:e[+-]?\d+)?\b', 'number', content)
        self._tag_re(r'\b0x[0-9a-fA-F]+\b', 'number', content)

        # Pemanggilan fungsi
        self._tag_re(r'\b([a-zA-Z_]\w*)\s*(?=\()', 'function', content)

        # Python decorator
        if ext == '.py':
            self._tag_re(r'@\w+[\.\w]*', 'decorator', content)

        # Markdown header
        if ext == '.md':
            self._tag_re(r'^#{1,6}\s.*$', 'tag', content, re.MULTILINE)

        # C/C++ preprocessor directive
        if ext in ('.c', '.cpp', '.h', '.hpp', '.cc', '.ino'):
            self._tag_re(r'^\s*#\s*\w+.*$', 'decorator', content, re.MULTILINE)

        # JSON keys
        if ext == '.json':
            self._tag_re(r'"(?:[^"\\]|\\.)*"\s*(?=:)', 'keyword', content)

        # YAML keys
        if ext in ('.yaml', '.yml'):
            self._tag_re(r'^[\s]*[a-zA-Z_][\w\-]*(?=\s*:)', 'keyword',
                         content, re.MULTILINE)

    def _tag_re(self, pattern, tag, content, flags=0):
        """Apply tag ke semua match regex di content."""
        try:
            for m in re.finditer(pattern, content, flags):
                self.code_text.tag_add(
                    tag, f'1.0+{m.start()}c', f'1.0+{m.end()}c')
        except re.error:
            pass

    # ---- image (Zoom & Scroll) ----

    def _load_image_auto(self, path, size):
        """Muat gambar baik dengan Pillow ataupun bawaan PhotoImage."""
        self._img_size_bytes = size
        if self._current_path:
            self.img_path_label.configure(text=str(self._current_path))

        # Coba menggunakan Pillow terlebih dahulu
        try:
            from PIL import Image
            self._img_orig_pil = Image.open(path)
            self._img_orig_size = self._img_orig_pil.size
            self._img_orig_native = None
        except Exception:
            self._img_orig_pil = None
            try:
                native_img = tk.PhotoImage(file=path)
                self._img_orig_native = native_img
                self._img_orig_size = (native_img.width(), native_img.height())
            except Exception as e:
                self._show_msg(
                    f'Preview gambar membutuhkan library Pillow atau format PNG/GIF.\n\n'
                    f'Error: {e}\n\nInstall Pillow: pip install Pillow',
                    show_open=True)
                return

        self._show_view('image')
        # Reset zoom ke Fit
        self._img_zoom_fit()

    def _img_zoom_in(self):
        self._img_zoom = min(5.0, round(self._img_zoom + 0.2, 2))
        self._img_apply_zoom()

    def _img_zoom_out(self):
        self._img_zoom = max(0.1, round(self._img_zoom - 0.2, 2))
        self._img_apply_zoom()

    def _img_zoom_reset(self):
        self._img_zoom = 1.0
        self._img_apply_zoom()

    def _img_zoom_fit(self):
        ow, oh = self._img_orig_size
        if ow <= 0 or oh <= 0:
            self._img_zoom = 1.0
            self._img_apply_zoom()
            return

        self.update_idletasks()
        cw = max(self.img_canvas.winfo_width() - 20, 300)
        ch = max(self.img_canvas.winfo_height() - 20, 300)

        scale = min(cw / ow, ch / oh, 1.0)
        self._img_zoom = max(0.1, round(scale, 2))
        self._img_apply_zoom()

    def _img_apply_zoom(self):
        ow, oh = self._img_orig_size
        if ow <= 0 or oh <= 0:
            return

        target_w = max(1, int(ow * self._img_zoom))
        target_h = max(1, int(oh * self._img_zoom))

        if self._img_orig_pil is not None:
            try:
                from PIL import Image, ImageTk
                resample_filter = getattr(Image, 'Resampling', Image).LANCZOS
                resized = self._img_orig_pil.resize((target_w, target_h), resample_filter)
                photo = ImageTk.PhotoImage(resized)
                self._photo_ref = photo
                self.img_label.configure(image=photo, text='')
            except Exception as e:
                self._show_msg(f'Gagal merender gambar:\n{e}', show_open=True)
                return
        elif self._img_orig_native is not None:
            # Fallback untuk native PhotoImage (PNG/GIF)
            try:
                factor = max(ow // target_w, oh // target_h, 1)
                img = self._img_orig_native.subsample(factor) if factor > 1 else self._img_orig_native
                self._photo_ref = img
                self.img_label.configure(image=img, text='')
            except Exception:
                pass

        self.img_zoom_label.configure(text=f'{int(self._img_zoom * 100)}%')
        self.img_canvas.configure(scrollregion=(0, 0, target_w, target_h))
        self.footer.configure(
            text=f'Gambar: {ow}×{oh} px (Tampil: {target_w}×{target_h}) · '
                 f'Zoom: {int(self._img_zoom * 100)}% · {self._fmt_size(self._img_size_bytes)}')

    def _on_img_mousewheel(self, event):
        self.img_canvas.yview_scroll(int(-1 * (event.delta / 120)), 'units')

    def _on_img_shift_mousewheel(self, event):
        self.img_canvas.xview_scroll(int(-1 * (event.delta / 120)), 'units')

    def _on_img_ctrl_mousewheel(self, event):
        if event.delta > 0:
            self._img_zoom_in()
        else:
            self._img_zoom_out()
        return 'break'

    # ---- PDF (Zoom, Navigasi & Dual Scroll) ----

    def _load_pdf(self, path, size):
        """Render halaman PDF sebagai gambar menggunakan PyMuPDF."""
        self._pdf_path = path
        self._pdf_size_bytes = size
        self._pdf_page_idx = 0

        try:
            import pymupdf as _pdf_lib  # PyMuPDF >= 1.25
        except ImportError:
            try:
                import fitz as _pdf_lib  # PyMuPDF < 1.25
            except ImportError:
                self._show_msg(
                    'Preview PDF membutuhkan PyMuPDF.\n\n'
                    'Install: pip install PyMuPDF', show_open=True)
                return

        try:
            doc = _pdf_lib.open(path)
            self._pdf_total_pages = doc.page_count
            doc.close()
        except Exception as e:
            self._show_msg(f'Gagal membuka PDF:\n{e}', show_open=True)
            return

        if self._pdf_total_pages == 0:
            self._show_msg('PDF kosong (0 halaman).', show_open=True)
            return

        self._show_view('pdf')
        self._pdf_render_current_page()

    def _pdf_render_current_page(self):
        """Render halaman PDF aktif pada level zoom saat ini."""
        if not self._pdf_path or self._pdf_total_pages == 0:
            return

        try:
            import pymupdf as _pdf_lib
        except ImportError:
            try:
                import fitz as _pdf_lib
            except ImportError:
                return

        try:
            doc = _pdf_lib.open(self._pdf_path)
            if self._pdf_page_idx >= doc.page_count:
                self._pdf_page_idx = 0
            page = doc[self._pdf_page_idx]
            mat = _pdf_lib.Matrix(self._pdf_zoom, self._pdf_zoom)
            pix = page.get_pixmap(matrix=mat)
            img = tk.PhotoImage(data=pix.tobytes('ppm'))
            self._photo_ref = img
            self.pdf_img_label.configure(image=img)
            doc.close()

            # Update controls
            idx = self._pdf_page_idx
            total = self._pdf_total_pages
            self.pdf_page_label.configure(text=f'Halaman {idx + 1} / {total}')
            self.pdf_zoom_label.configure(text=f'{int(self._pdf_zoom * 100)}%')
            self.pdf_prev_btn.configure(state='normal' if idx > 0 else 'disabled')
            self.pdf_next_btn.configure(state='normal' if idx < total - 1 else 'disabled')

            self.pdf_canvas.configure(scrollregion=(0, 0, pix.width, pix.height))
            self.footer.configure(
                text=f'PDF: {total} halaman · Zoom: {int(self._pdf_zoom * 100)}% · {self._fmt_size(self._pdf_size_bytes)}')
        except Exception as e:
            self._show_msg(f'Gagal merender halaman PDF:\n{e}', show_open=True)

    def _pdf_zoom_in(self):
        self._pdf_zoom = min(4.0, round(self._pdf_zoom + 0.25, 2))
        self._pdf_render_current_page()

    def _pdf_zoom_out(self):
        self._pdf_zoom = max(0.25, round(self._pdf_zoom - 0.25, 2))
        self._pdf_render_current_page()

    def _pdf_zoom_reset(self):
        self._pdf_zoom = 1.0
        self._pdf_render_current_page()

    def _pdf_prev(self):
        if self._pdf_page_idx > 0:
            self._pdf_page_idx -= 1
            self._pdf_render_current_page()
            self.pdf_canvas.yview_moveto(0)
            self.pdf_canvas.xview_moveto(0)

    def _pdf_next(self):
        if self._pdf_page_idx < self._pdf_total_pages - 1:
            self._pdf_page_idx += 1
            self._pdf_render_current_page()
            self.pdf_canvas.yview_moveto(0)
            self.pdf_canvas.xview_moveto(0)

    def _on_pdf_mousewheel(self, event):
        self.pdf_canvas.yview_scroll(int(-1 * (event.delta / 120)), 'units')

    def _on_pdf_shift_mousewheel(self, event):
        self.pdf_canvas.xview_scroll(int(-1 * (event.delta / 120)), 'units')

    def _on_pdf_ctrl_mousewheel(self, event):
        if event.delta > 0:
            self._pdf_zoom_in()
        else:
            self._pdf_zoom_out()
        return 'break'

    # ---- table (CSV) ----

    def _load_table(self, path, size):
        """Muat file CSV dan tampilkan sebagai tabel."""
        result = self._read_text(path)
        if result is None:
            self._show_msg('Gagal membaca file CSV.', show_open=True)
            return
        content, enc = result
        rows = list(csv.reader(io.StringIO(content)))
        if not rows:
            self._show_msg('File CSV kosong.')
            return
        self._show_view('table')
        header, *data_rows = rows
        self.table.delete(*self.table.get_children())
        self.table['columns'] = list(range(len(header)))
        for i, col_name in enumerate(header):
            self.table.heading(i, text=col_name or f'Kolom {i + 1}')
            self.table.column(i, width=120, anchor='w')
        for row in data_rows:
            row = row + [''] * (len(header) - len(row))
            self.table.insert('', 'end', values=row)
        self.footer.configure(
            text=f'Tabel: {len(data_rows)} baris × {len(header)} kolom · '
                 f'{self._fmt_size(size)}')

    # ---- helpers ----

    def _show_msg(self, text, show_open=False):
        self._show_view('msg')
        self.msg_label.configure(text=text)
        if show_open:
            self.open_ext_btn.pack(pady=(0, 20))
        else:
            self.open_ext_btn.pack_forget()
        self.footer.configure(text='')

    def _open_external(self):
        if self._current_path:
            open_with_default_app(self._current_path)

    @staticmethod
    def _fmt_size(size):
        if size < 1024:
            return f'{size} B'
        if size < 1024 * 1024:
            return f'{size / 1024:.1f} KB'
        return f'{size / (1024 * 1024):.1f} MB'
