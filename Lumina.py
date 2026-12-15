#!/usr/bin/env python3
"""
Pintara (Lumina) — Entry point aplikasi.

Kode aplikasi sudah dipecah menjadi package `pintara/`:

    pintara/constants.py         : konstanta & konfigurasi
    pintara/utils.py             : helper umum
    pintara/news_utils.py        : helper RSS / terjemahan
    pintara/preview_panel.py     : PreviewPanel
    pintara/folder_panel.py      : FolderPanel
    pintara/spreadsheet_panel.py : SpreadsheetPanel
    pintara/drive_panel.py       : DriveUploadPanel
    pintara/news_panel.py        : NewsPanel + NewsFeedView
    pintara/calendar_dialog.py   : CalendarDialog
    pintara/task_note_panel.py   : TaskNotePanel
    pintara/todo_panel.py        : ToDoListPanel
    pintara/app.py               : App (jendela utama, lazy tab)

Jalankan dengan:  python Lumina.py
Butuh Python 3.8+. Paket opsional:
    - Pillow            (preview gambar jpg/webp/bmp + paste gambar clipboard)
    - PyMuPDF           (preview PDF)
    - google-api-python-client, google-auth-httplib2, google-auth-oauthlib
                        (upload ke Google Drive)
    - tkinterweb        (preview berita mode HTML; tanpa ini pakai teks biasa)
"""

import sys
import os

# Pastikan folder root proyek (tempat file ini berada) ada di sys.path,
# baik saat dijalankan sebagai script maupun saat dibundel PyInstaller.
_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from pintara.app import main  # noqa: E402


if __name__ == '__main__':
    main()
