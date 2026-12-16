"""Sistem tema Lumina — berbasis qfluentwidgets (PySide6).

Tema terang/gelap/ikuti sistem ditangani qfluentwidgets (`setTheme`).
Modul ini menambahkan:
- persistensi pilihan mode ke settings.json (`Terang / Gelap / Ikuti Sistem`),
- pembacaan warna aksen Windows sebagai warna aksen aplikasi,
- sinyal `themeChanged` untuk widget yang menggambar konten kustom
  (HTML berita & syntax highlighting preview kode),
- palet token LIGHT/DARK untuk konten kustom tersebut.
"""

import json
import sys

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor
from qfluentwidgets import Theme, setTheme, setThemeColor, isDarkTheme, qconfig

from .utils import get_persistent_dir

# ============================================================
# Token warna untuk konten kustom (HTML berita, syntax highlight)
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
    'danger': '#B4453C',
    'danger_bg': '#FBEAE8',
    'success': '#247A55',
    'success_bg': '#E7F4EE',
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
    'danger': '#E5857C',
    'danger_bg': '#351F1E',
    'success': '#63C79C',
    'success_bg': '#173128',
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

MODE_LABELS = {
    'light': 'Terang',
    'dark': 'Gelap',
    'system': 'Ikuti Sistem',
}


class ThemeManager(QObject):
    """Mengatur mode tema (light/dark/system) di atas qfluentwidgets."""

    themeChanged = Signal(str)  # 'light' | 'dark'

    def __init__(self):
        super().__init__()
        self.mode = 'system'
        self.resolved = 'light'
        self._load_mode()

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

    # ---------------- warna aksen sistem ----------------

    @staticmethod
    def _system_accent() -> QColor:
        try:
            if sys.platform.startswith('win'):
                import winreg
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r'Software\Microsoft\Windows\DWM'
                ) as key:
                    val, _ = winreg.QueryValueEx(key, 'AccentColor')
                    val = int(val)
                    # Disimpan format 0xAABBGGRR
                    r = val & 0xFF
                    g = (val >> 8) & 0xFF
                    b = (val >> 16) & 0xFF
                    if (r, g, b) != (0, 0, 0):
                        return QColor(r, g, b)
        except Exception:
            pass
        return QColor('#3B6FD8')

    # ---------------- mulai & terapkan ----------------

    def start(self, app=None):
        self._app = app
        try:
            qconfig.themeChanged.connect(self._on_qconfig_theme_changed)
        except Exception:
            pass
        self.apply()

    def apply(self):
        theme = {
            'light': Theme.LIGHT,
            'dark': Theme.DARK,
            'system': Theme.AUTO,
        }.get(self.mode, Theme.AUTO)
        try:
            setTheme(theme)
        except Exception:
            pass
        color = self._system_accent()
        try:
            setThemeColor(color, save=False)
        except TypeError:
            try:
                setThemeColor(color)
            except Exception:
                pass
        except Exception:
            pass
        self._refresh_resolved()

    def _refresh_resolved(self):
        try:
            self.resolved = 'dark' if isDarkTheme() else 'light'
        except Exception:
            self.resolved = 'dark' if self.mode == 'dark' else 'light'
        try:
            self.themeChanged.emit(self.resolved)
        except Exception:
            pass

    def _on_qconfig_theme_changed(self, *args):
        self._refresh_resolved()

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

    def tokens(self):
        return DARK if self.resolved == 'dark' else LIGHT

    def is_dark(self):
        return self.resolved == 'dark'
