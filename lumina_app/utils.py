"""Helper umum aplikasi Lumina (PySide6)."""

import os
import re
import sys
import shutil
import platform
import subprocess
from pathlib import Path

from .constants import FILE_ICONS, DEFAULT_FILE_ICON


def file_icon(name: str) -> str:
    return FILE_ICONS.get(Path(name).suffix.lower(), DEFAULT_FILE_ICON)


def open_with_default_app(path: str):
    """Membuka file/folder dengan software default OS."""
    try:
        system = platform.system()
        if system == 'Windows':
            os.startfile(path)  # type: ignore[attr-defined]
        elif system == 'Darwin':
            subprocess.run(['open', path], check=False)
        else:
            subprocess.run(['xdg-open', path], check=False)
    except Exception as e:
        try:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(None, 'Gagal membuka', str(e))
        except Exception:
            pass


def copy_to_clipboard(text):
    """Salin teks ke clipboard sistem (fungsi ini kompatibel dengan pemanggilan lama)."""
    try:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            app.clipboard().setText(str(text))
    except Exception:
        pass


def get_user_data_dir() -> Path:
    """Direktori data user Lumina (tidak ikut tertimpa saat update/install ulang)."""
    if sys.platform.startswith('win'):
        base = os.environ.get('APPDATA')
        if base:
            return Path(base) / 'Lumina'
    return Path.home() / '.lumina'


def get_persistent_dir() -> Path:
    """Direktori persisten untuk file milik aplikasi (token.json, news_feeds.json, settings.json).
    - Mode .exe (frozen): %APPDATA%\\Lumina (aman dari update installer).
    - Mode .py: folder root proyek (satu tingkat di atas package `lumina_app/`)."""
    if getattr(sys, 'frozen', False):
        d = get_user_data_dir()
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        return d
    return Path(__file__).resolve().parent.parent


# File yang dulu disimpan di folder .exe dan sekarang dipindah ke %APPDATA%\Lumina
LEGACY_DATA_FILES = ('credentials.json', 'token.json', 'settings.json', 'news_feeds.json')


def migrate_legacy_data():
    """Salin data user dari folder .exe lama ke %APPDATA%\\Lumina (sekali saja)."""
    if not getattr(sys, 'frozen', False):
        return
    try:
        exe_dir = Path(sys.executable).resolve().parent
    except Exception:
        return
    target = get_persistent_dir()
    for name in LEGACY_DATA_FILES:
        src = exe_dir / name
        dst = target / name
        try:
            if src.exists() and not dst.exists():
                shutil.copy2(str(src), str(dst))
        except Exception:
            pass


def get_app_base_dirs():
    """Mengembalikan daftar path direktori tempat aplikasi berada (mode .py dan PyInstaller .exe)."""
    dirs = []
    if hasattr(sys, '_MEIPASS'):
        dirs.append(Path(sys._MEIPASS))
    if getattr(sys, 'frozen', False):
        dirs.append(Path(sys.executable).resolve().parent)
        # data user (credentials.json, dll.) juga dicari di %APPDATA%\Lumina
        dirs.append(get_user_data_dir())
    if '__file__' in globals():
        pkg_dir = Path(os.path.dirname(os.path.abspath(__file__)))
        dirs.append(pkg_dir)
        dirs.append(pkg_dir.parent)
    dirs.append(Path.cwd())

    seen = set()
    unique_dirs = []
    for d in dirs:
        str_d = str(d.resolve()) if d.exists() else str(d)
        if str_d not in seen:
            seen.add(str_d)
            unique_dirs.append(d)
    return unique_dirs


def to_csv_export_url(sheet_url: str) -> str:
    """Ubah link Google Spreadsheet biasa menjadi URL export CSV publik."""
    id_match = re.search(r'/d/([a-zA-Z0-9-_]+)', sheet_url)
    if not id_match:
        raise ValueError('Link Google Spreadsheet tidak valid (ID tidak ditemukan).')
    sheet_id = id_match.group(1)
    gid_match = re.search(r'gid=(\d+)', sheet_url)
    gid = gid_match.group(1) if gid_match else '0'
    return f'https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}'


def parse_drive_folder_id(url: str) -> str:
    """Ekstrak folder ID dari link Google Drive folder."""
    m = re.search(r'/folders/([a-zA-Z0-9_-]+)', url)
    if not m:
        raise ValueError('Link folder Google Drive tidak valid (ID tidak ditemukan).\n'
                         'Format: https://drive.google.com/drive/folders/...')
    return m.group(1)


def build_tree_text(root_name: str, snapshot) -> str:
    """Bangun representasi teks ASCII dari snapshot tree."""
    lines = [root_name]

    def walk(entries, prefix: str):
        count = len(entries)
        for i, (name, kind, children) in enumerate(entries):
            is_last = (i == count - 1)
            connector = '└── ' if is_last else '├── '
            lines.append(f'{prefix}{connector}{name}')
            if kind == 'folder':
                extension = '    ' if is_last else '│   '
                walk(children or [], prefix + extension)

    walk(snapshot or [], '')
    return '\n'.join(lines)
