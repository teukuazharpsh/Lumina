"""Helper umum aplikasi Pintara (Lumina)."""

import os
import re
import sys
import platform
import subprocess
from pathlib import Path

from tkinter import messagebox

from .constants import FILE_ICONS, DEFAULT_FILE_ICON


def file_icon(name: str) -> str:
    return FILE_ICONS.get(Path(name).suffix.lower(), DEFAULT_FILE_ICON)


def open_with_default_app(path: str):
    """Membuka file/folder dengan software default OS (bukan cuma tab browser)."""
    try:
        system = platform.system()
        if system == 'Windows':
            os.startfile(path)  # type: ignore[attr-defined]
        elif system == 'Darwin':
            subprocess.run(['open', path], check=False)
        else:
            subprocess.run(['xdg-open', path], check=False)
    except Exception as e:
        messagebox.showerror('Gagal membuka', str(e))


def get_persistent_dir() -> Path:
    """Direktori persisten untuk file milik aplikasi (token.json, news_feeds.json, dll.).
    - Mode .exe (frozen): folder tempat .exe berada.
    - Mode .py: folder root proyek (satu tingkat di atas package `pintara/`)."""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_app_base_dirs():
    """Mengembalikan daftar path direktori tempat aplikasi berada (support mode .py dan PyInstaller .exe)."""
    dirs = []
    # 1. PyInstaller bundled temp directory (_MEIPASS jika dibundle via --add-data)
    if hasattr(sys, '_MEIPASS'):
        dirs.append(Path(sys._MEIPASS))
    # 2. Direktori tempat file .exe berada (saat dijalankan sebagai .exe)
    if getattr(sys, 'frozen', False):
        dirs.append(Path(sys.executable).resolve().parent)
    # 3. Direktori package ini + folder root proyek (satu level di atasnya)
    if '__file__' in globals():
        pkg_dir = Path(os.path.dirname(os.path.abspath(__file__)))
        dirs.append(pkg_dir)
        dirs.append(pkg_dir.parent)
    # 4. Current working directory
    dirs.append(Path.cwd())

    # Filter unique paths sambil menjaga urutan
    seen = set()
    unique_dirs = []
    for d in dirs:
        str_d = str(d.resolve()) if d.exists() else str(d)
        if str_d not in seen:
            seen.add(str_d)
            unique_dirs.append(d)
    return unique_dirs


def copy_to_clipboard(root, text: str):
    root.clipboard_clear()
    root.clipboard_append(text)
    root.update()  # supaya isi clipboard tetap ada walau aplikasi ditutup


def to_csv_export_url(sheet_url: str) -> str:
    """
    Ubah link Google Spreadsheet biasa (.../d/<ID>/edit#gid=<GID>) menjadi
    URL export CSV publik. Spreadsheet WAJIB di-share "Anyone with the link
    can view", karena tidak pakai login/API key sama sekali.
    """
    id_match = re.search(r'/d/([a-zA-Z0-9-_]+)', sheet_url)
    if not id_match:
        raise ValueError('Link Google Spreadsheet tidak valid (ID tidak ditemukan).')
    sheet_id = id_match.group(1)
    gid_match = re.search(r'gid=(\d+)', sheet_url)
    gid = gid_match.group(1) if gid_match else '0'
    return f'https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}'


def parse_drive_folder_id(url: str) -> str:
    """
    Ekstrak folder ID dari link Google Drive folder.
    Format: https://drive.google.com/drive/folders/<FOLDER_ID>
    atau   https://drive.google.com/drive/u/0/folders/<FOLDER_ID>
    """
    m = re.search(r'/folders/([a-zA-Z0-9_-]+)', url)
    if not m:
        raise ValueError('Link folder Google Drive tidak valid (ID tidak ditemukan).\n'
                         'Format: https://drive.google.com/drive/folders/...')
    return m.group(1)


def build_tree_text(root_name: str, snapshot) -> str:
    """
    Bangun representasi teks ASCII dari snapshot tree, format mirip perintah `tree`:

        root_name
        ├── file1.md
        ├── folder
        │   └── file2.md
        └── file3.md
    """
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
