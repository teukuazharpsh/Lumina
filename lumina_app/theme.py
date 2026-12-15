"""Sistem tema terang/gelap untuk aplikasi Lumina.

Menyediakan:
- Palet warna LIGHT & DARK (satu sumber kebenaran, tanpa warna hardcode di panel).
- ThemeManager: memilih mode (Terang / Gelap / Ikuti Sistem), menerapkan gaya ttk,
  menyimpan pilihan ke settings.json, dan memberi tahu widget yang mendaftar.
"""

import json
import sys
import tkinter as tk
from tkinter import ttk

from .utils import get_persistent_dir

# ============================================================
# Palet — Light
# ============================================================

LIGHT = {
    'name': 'light',
    'bg': '#F6F7F9',
    'surface': '#FFFFFF',
    'surface_alt': '#F0F2F5',
    'border': '#E1E5EB',
    'text': '#1B1F27',
    'text_secondary': '#5A6373',
    'text_muted': '#8A93A2',
    'accent': '#3B6FD8',
    'accent_hover': '#2F5CC0',
    'accent_fg': '#FFFFFF',
    'accent_soft': '#E8F0FE',
    'selection_bg': '#D8E5FB',
    'selection_fg': '#1B1F27',
    'success': '#247A55',
    'success_bg': '#E7F4EE',
    'warning': '#946716',
    'warning_bg': '#FBF2E1',
    'danger': '#B4453C',
    'danger_bg': '#FBEAE8',
    'input_bg': '#FFFFFF',
    'zebra_odd': '#FFFFFF',
    'zebra_even': '#FAFBFC',
    'code': {
        'bg': '#FAFAFA',
        'fg': '#383A42',
        'lineno_bg': '#F0F0F1',
        'lineno_fg': '#9DA0A8',
        'select_bg': '#D9E2F2',
        'keyword': '#A626A4',
        'builtin': '#986801',
        'string': '#50A14F',
        'comment': '#A0A1A7',
        'number': '#986801',
        'function': '#4078F2',
        'decorator': '#A626A4',
        'tag': '#E45649',
        'attribute': '#986801',
    },
    'html': {
        'body_bg': '#F6F7F9',
        'card_bg': '#FFFFFF',
        'text': '#1B1F27',
        'muted': '#5A6373',
        'border': '#E1E5EB',
        'badge_bg': '#E8F0FE',
        'badge_fg': '#2F5CC0',
        'badge_neutral_bg': '#F0F2F5',
        'badge_neutral_fg': '#5A6373',
        'badge_success_bg': '#E7F4EE',
        'badge_success_fg': '#247A55',
    },
}

# ============================================================
# Palet — Dark
# ============================================================

DARK = {
    'name': 'dark',
    'bg': '#13161B',
    'surface': '#1A1E25',
    'surface_alt': '#232933',
    'border': '#2D3440',
    'text': '#E6E9EF',
    'text_secondary': '#A5AEBC',
    'text_muted': '#6E7786',
    'accent': '#5B8DEB',
    'accent_hover': '#6E9CF2',
    'accent_fg': '#0E141F',
    'accent_soft': '#1D2A43',
    'selection_bg': '#26364F',
    'selection_fg': '#E6E9EF',
    'success': '#63C79C',
    'success_bg': '#173128',
    'warning': '#DEB05E',
    'warning_bg': '#33291A',
    'danger': '#E5857C',
    'danger_bg': '#351F1E',
    'input_bg': '#1A1E25',
    'zebra_odd': '#1A1E25',
    'zebra_even': '#1F242C',
    'code': {
        'bg': '#282C34',
        'fg': '#ABB2BF',
        'lineno_bg': '#21252B',
        'lineno_fg': '#4B5263',
        'select_bg': '#3E4451',
        'keyword': '#C678DD',
        'builtin': '#E5C07B',
        'string': '#98C379',
        'comment': '#5C6370',
        'number': '#D19A66',
        'function': '#61AFEF',
        'decorator': '#C678DD',
        'tag': '#E06C75',
        'attribute': '#D19A66',
    },
    'html': {
        'body_bg': '#13161B',
        'card_bg': '#1A1E25',
        'text': '#E6E9EF',
        'muted': '#A5AEBC',
        'border': '#2D3440',
        'badge_bg': '#1D2A43',
        'badge_fg': '#8FB4F5',
        'badge_neutral_bg': '#232933',
        'badge_neutral_fg': '#A5AEBC',
        'badge_success_bg': '#173128',
        'badge_success_fg': '#63C79C',
    },
}

UI_FONT = ('Segoe UI', 10)
UI_FONT_SMALL = ('Segoe UI', 9)
UI_FONT_BOLD = ('Segoe UI', 10, 'bold')
UI_FONT_TITLE = ('Segoe UI', 15, 'bold')
UI_FONT_SECTION = ('Segoe UI', 10, 'bold')
MONO_FONT = ('Consolas', 10)

MODE_LABELS = {
    'light': 'Terang',
    'dark': 'Gelap',
    'system': 'Ikuti Sistem',
}


def style_menu(menu, t):
    """Samakan warna menu popup (tk.Menu) dengan tema aktif."""
    try:
        menu.configure(
            background=t['surface'],
            foreground=t['text'],
            activebackground=t['accent_soft'],
            activeforeground=t['text'],
            disabledforeground=t['text_muted'],
            bd=0,
            relief='flat',
        )
    except Exception:
        pass


def style_text(widget, t, mono=False, bg_key='input_bg'):
    """Samakan warna widget tk.Text dengan tema aktif."""
    try:
        widget.configure(
            bg=t[bg_key],
            fg=t['text'],
            insertbackground=t['text'],
            selectbackground=t['selection_bg'],
            selectforeground=t['selection_fg'],
            relief='flat',
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=t['border'],
            highlightcolor=t['accent'],
        )
        if mono:
            widget.configure(font=MONO_FONT)
    except Exception:
        pass


class ThemeManager:
    """Mengatur mode tema aplikasi: light / dark / system."""

    def __init__(self):
        self.root = None
        self.mode = 'system'          # light | dark | system
        self.resolved = 'light'       # light | dark (efektif)
        self._subscribers = []

    # ---------------- persistensi ----------------

    @staticmethod
    def _settings_path():
        return get_persistent_dir() / 'settings.json'

    def _load_mode(self):
        try:
            p = self._settings_path()
            if p.exists():
                data = json.loads(p.read_text(encoding='utf-8'))
                m = data.get('theme_mode')
                if m in ('light', 'dark', 'system'):
                    self.mode = m
        except Exception:
            pass

    def _save_mode(self):
        try:
            p = self._settings_path()
            data = {}
            if p.exists():
                try:
                    data = json.loads(p.read_text(encoding='utf-8'))
                except Exception:
                    data = {}
            if not isinstance(data, dict):
                data = {}
            data['theme_mode'] = self.mode
            p.write_text(json.dumps(data, indent=2), encoding='utf-8')
        except Exception:
            pass

    # ---------------- resolusi tema ----------------

    @staticmethod
    def _system_is_dark():
        try:
            if sys.platform.startswith('win'):
                import winreg
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize'
                ) as key:
                    val, _ = winreg.QueryValueEx(key, 'AppsUseLightTheme')
                    return int(val) == 0
        except Exception:
            pass
        return False

    def resolve(self):
        if self.mode == 'system':
            self.resolved = 'dark' if self._system_is_dark() else 'light'
        else:
            self.resolved = self.mode
        return self.resolved

    def tokens(self):
        return DARK if self.resolved == 'dark' else LIGHT

    # ---------------- subscriber ----------------

    def register(self, callback):
        """Daftarkan callback(tokens). Callback langsung dipanggil dengan tema aktif."""
        if callback not in self._subscribers:
            self._subscribers.append(callback)
        try:
            callback(self.tokens())
        except Exception:
            pass

    def unregister(self, callback):
        try:
            self._subscribers.remove(callback)
        except ValueError:
            pass

    # ---------------- kontrol mode ----------------

    def set_mode(self, mode):
        if mode not in ('light', 'dark', 'system'):
            return
        self.mode = mode
        self._save_mode()
        self.apply()

    def next_mode(self):
        order = ['light', 'dark', 'system']
        self.set_mode(order[(order.index(self.mode) + 1) % len(order)])

    def mode_label(self):
        return MODE_LABELS.get(self.mode, 'Ikuti Sistem')

    # ---------------- aplikasi gaya ----------------

    def start(self, root):
        self.root = root
        self._load_mode()
        self.apply()

    def apply(self):
        if self.root is None:
            return
        self.resolve()
        t = self.tokens()
        root = self.root

        try:
            root.configure(bg=t['bg'])
        except Exception:
            pass

        st = ttk.Style(root)
        try:
            st.theme_use('clam')
        except Exception:
            pass

        # ---- Base ----
        st.configure(
            '.',
            background=t['bg'],
            foreground=t['text'],
            fieldbackground=t['input_bg'],
            bordercolor=t['border'],
            lightcolor=t['border'],
            darkcolor=t['border'],
            troughcolor=t['surface_alt'],
            focuscolor=t['accent'],
            font=UI_FONT,
        )

        # ---- Frames & Labels ----
        st.configure('TFrame', background=t['bg'])
        st.configure('Surface.TFrame', background=t['surface'])
        st.configure('Header.TFrame', background=t['surface'])

        st.configure('TLabel', background=t['bg'], foreground=t['text'], font=UI_FONT)
        st.configure('Surface.TLabel', background=t['surface'], foreground=t['text'], font=UI_FONT)
        st.configure('Title.TLabel', background=t['bg'], foreground=t['text'], font=UI_FONT_TITLE)
        st.configure('PanelTitle.TLabel', background=t['bg'], foreground=t['text'], font=('Segoe UI', 12, 'bold'))
        st.configure('Section.TLabel', background=t['bg'], foreground=t['text'], font=UI_FONT_SECTION)
        st.configure('Subtitle.TLabel', background=t['bg'], foreground=t['text_secondary'], font=UI_FONT_SMALL)
        st.configure('Muted.TLabel', background=t['bg'], foreground=t['text_muted'], font=UI_FONT_SMALL)
        st.configure('SurfaceMuted.TLabel', background=t['surface'], foreground=t['text_muted'], font=UI_FONT_SMALL)
        st.configure('SurfaceSubtitle.TLabel', background=t['surface'], foreground=t['text_secondary'], font=UI_FONT_SMALL)
        st.configure('Brand.TLabel', background=t['surface'], foreground=t['text'], font=('Segoe UI', 13, 'bold'))
        st.configure('HeaderMuted.TLabel', background=t['surface'], foreground=t['text_muted'], font=UI_FONT_SMALL)
        st.configure('Status.TLabel', background=t['bg'], foreground=t['text_secondary'], font=UI_FONT_SMALL)
        st.configure('StatusMuted.TLabel', background=t['bg'], foreground=t['text_muted'], font=UI_FONT_SMALL)
        st.configure('StatusSuccess.TLabel', background=t['bg'], foreground=t['success'], font=UI_FONT_SMALL)
        st.configure('StatusError.TLabel', background=t['bg'], foreground=t['danger'], font=UI_FONT_SMALL)
        st.configure('StatusInfo.TLabel', background=t['bg'], foreground=t['accent'], font=UI_FONT_SMALL)
        st.configure('Footer.TLabel', background=t['surface'], foreground=t['text_muted'], font=('Segoe UI', 8))

        # ---- Buttons ----
        st.configure(
            'TButton',
            background=t['surface'],
            foreground=t['text'],
            bordercolor=t['border'],
            lightcolor=t['surface'],
            darkcolor=t['surface'],
            relief='flat',
            padding=(12, 6),
            font=UI_FONT,
            focuscolor=t['accent'],
        )
        st.map(
            'TButton',
            background=[('disabled', t['surface_alt']), ('pressed', t['surface_alt']), ('active', t['surface_alt'])],
            foreground=[('disabled', t['text_muted'])],
            bordercolor=[('focus', t['accent']), ('active', t['border'])],
        )

        st.configure(
            'Primary.TButton',
            background=t['accent'],
            foreground=t['accent_fg'],
            bordercolor=t['accent'],
            lightcolor=t['accent'],
            darkcolor=t['accent'],
            relief='flat',
            padding=(14, 7),
            font=UI_FONT_BOLD,
            focuscolor=t['accent'],
        )
        st.map(
            'Primary.TButton',
            background=[('disabled', t['surface_alt']), ('pressed', t['accent_hover']), ('active', t['accent_hover'])],
            foreground=[('disabled', t['text_muted'])],
            bordercolor=[('disabled', t['border']), ('pressed', t['accent_hover']), ('active', t['accent_hover'])],
        )

        st.configure(
            'Secondary.TButton',
            background=t['surface'],
            foreground=t['text'],
            bordercolor=t['border'],
            lightcolor=t['surface'],
            darkcolor=t['surface'],
            padding=(12, 6),
        )
        st.map(
            'Secondary.TButton',
            background=[('active', t['surface_alt']), ('pressed', t['surface_alt']), ('disabled', t['surface'])],
            foreground=[('disabled', t['text_muted'])],
        )

        st.configure(
            'Ghost.TButton',
            background=t['bg'],
            foreground=t['text_secondary'],
            bordercolor=t['bg'],
            lightcolor=t['bg'],
            darkcolor=t['bg'],
            padding=(8, 4),
            relief='flat',
        )
        st.map(
            'Ghost.TButton',
            background=[('active', t['surface_alt']), ('pressed', t['surface_alt'])],
            foreground=[('active', t['text'])],
        )

        st.configure(
            'Danger.TButton',
            background=t['surface'],
            foreground=t['danger'],
            bordercolor=t['border'],
            lightcolor=t['surface'],
            darkcolor=t['surface'],
            padding=(12, 6),
        )
        st.map(
            'Danger.TButton',
            background=[('active', t['danger_bg']), ('pressed', t['danger_bg'])],
        )

        # ---- Inputs ----
        st.configure(
            'TEntry',
            fieldbackground=t['input_bg'],
            foreground=t['text'],
            bordercolor=t['border'],
            lightcolor=t['border'],
            darkcolor=t['border'],
            insertcolor=t['text'],
            padding=(8, 6),
        )
        st.map(
            'TEntry',
            fieldbackground=[('disabled', t['surface_alt'])],
            foreground=[('disabled', t['text_muted'])],
            bordercolor=[('focus', t['accent'])],
        )

        st.configure(
            'TCombobox',
            fieldbackground=t['input_bg'],
            background=t['surface'],
            foreground=t['text'],
            arrowcolor=t['text_secondary'],
            bordercolor=t['border'],
            lightcolor=t['border'],
            darkcolor=t['border'],
            padding=(8, 5),
        )
        st.map(
            'TCombobox',
            fieldbackground=[('readonly', t['input_bg']), ('disabled', t['surface_alt'])],
            foreground=[('readonly', t['text']), ('disabled', t['text_muted'])],
            selectbackground=[('readonly', t['input_bg'])],
            selectforeground=[('readonly', t['text'])],
            bordercolor=[('focus', t['accent'])],
        )

        # ---- Notebook ----
        st.configure('TNotebook', background=t['bg'], borderwidth=0, tabmargins=(0, 0, 0, 0))
        st.configure(
            'TNotebook.Tab',
            background=t['bg'],
            foreground=t['text_secondary'],
            padding=(14, 8),
            borderwidth=0,
            lightcolor=t['bg'],
            darkcolor=t['bg'],
            font=UI_FONT,
        )
        st.map(
            'TNotebook.Tab',
            background=[('selected', t['surface']), ('active', t['surface_alt'])],
            foreground=[('selected', t['text']), ('active', t['text'])],
        )

        # ---- Treeview ----
        st.configure(
            'Treeview',
            background=t['surface'],
            fieldbackground=t['surface'],
            foreground=t['text'],
            bordercolor=t['border'],
            lightcolor=t['border'],
            darkcolor=t['border'],
            rowheight=30,
            font=UI_FONT,
        )
        st.map(
            'Treeview',
            background=[('selected', t['accent_soft'])],
            foreground=[('selected', t['text'])],
        )
        st.configure(
            'Treeview.Heading',
            background=t['surface_alt'],
            foreground=t['text_secondary'],
            relief='flat',
            padding=(8, 6),
            font=('Segoe UI', 9, 'bold'),
            bordercolor=t['border'],
        )
        st.map('Treeview.Heading', background=[('active', t['border'])])

        # ---- Scrollbar ----
        for orient in ('Vertical', 'Horizontal'):
            st.configure(
                f'{orient}.TScrollbar',
                background=t['surface_alt'],
                troughcolor=t['bg'],
                bordercolor=t['bg'],
                lightcolor=t['surface_alt'],
                darkcolor=t['surface_alt'],
                arrowcolor=t['text_muted'],
                relief='flat',
            )
            st.map(f'{orient}.TScrollbar', background=[('active', t['border'])])

        # ---- Separator / Paned / Radiobutton / Checkbutton / LabelFrame ----
        st.configure('TSeparator', background=t['border'])
        st.configure('TPanedwindow', background=t['bg'])

        st.configure(
            'TRadiobutton',
            background=t['bg'],
            foreground=t['text'],
            focuscolor=t['bg'],
            font=UI_FONT,
        )
        st.map(
            'TRadiobutton',
            background=[('active', t['bg'])],
            indicatorcolor=[('selected', t['accent']), ('!selected', t['surface'])],
        )
        st.configure(
            'TCheckbutton',
            background=t['bg'],
            foreground=t['text'],
            focuscolor=t['bg'],
            font=UI_FONT,
        )
        st.map(
            'TCheckbutton',
            background=[('active', t['bg'])],
            indicatorcolor=[('selected', t['accent']), ('!selected', t['surface'])],
        )

        st.configure(
            'TLabelframe',
            background=t['bg'],
            bordercolor=t['border'],
            lightcolor=t['border'],
            darkcolor=t['border'],
            relief='solid',
            borderwidth=1,
            padding=10,
        )
        st.configure(
            'TLabelframe.Label',
            background=t['bg'],
            foreground=t['text_secondary'],
            font=('Segoe UI', 9, 'bold'),
        )

        # ---- Menubutton (toggle tema) ----
        st.configure(
            'TMenubutton',
            background=t['surface'],
            foreground=t['text'],
            bordercolor=t['border'],
            lightcolor=t['surface'],
            darkcolor=t['surface'],
            arrowcolor=t['text_secondary'],
            padding=(10, 5),
            relief='flat',
            font=UI_FONT,
        )
        st.map(
            'TMenubutton',
            background=[('active', t['surface_alt'])],
            bordercolor=[('active', t['border'])],
        )

        # ---- Database options untuk widget klasik (Menu, Combobox list, Text) ----
        for pattern, value in (
            ('*Menu.background', t['surface']),
            ('*Menu.foreground', t['text']),
            ('*Menu.activeBackground', t['accent_soft']),
            ('*Menu.activeForeground', t['text']),
            ('*Menu.disabledForeground', t['text_muted']),
            ('*Menu.bd', '0'),
            ('*Menu.relief', 'flat'),
            ('*TCombobox*Listbox.background', t['surface']),
            ('*TCombobox*Listbox.foreground', t['text']),
            ('*TCombobox*Listbox.selectBackground', t['accent_soft']),
            ('*TCombobox*Listbox.selectForeground', t['text']),
        ):
            try:
                root.option_add(pattern, value)
            except Exception:
                pass

        # Judul window gelap di Windows 10/11
        self._apply_titlebar(self.resolved == 'dark')

        # Beri tahu semua panel/widget yang mendaftar
        for cb in list(self._subscribers):
            try:
                cb(t)
            except Exception:
                pass

    def _apply_titlebar(self, dark: bool):
        try:
            if sys.platform.startswith('win'):
                import ctypes
                hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
                value = ctypes.c_int(1 if dark else 0)
                for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (baru & lama)
                    ctypes.windll.dwmapi.DwmSetWindowAttribute(
                        hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
        except Exception:
            pass
