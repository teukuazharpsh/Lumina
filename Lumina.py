#!/usr/bin/env python3
"""
Lumina — Entry point aplikasi.

Kode aplikasi sudah dipecah menjadi package `lumina_app/`:

    lumina_app/constants.py         : konstanta & konfigurasi
    lumina_app/utils.py             : helper umum
    lumina_app/news_utils.py        : helper RSS / terjemahan
    lumina_app/preview_panel.py     : PreviewPanel
    lumina_app/folder_panel.py      : FolderPanel
    lumina_app/spreadsheet_panel.py : SpreadsheetPanel
    lumina_app/drive_panel.py       : DriveUploadPanel
    lumina_app/news_panel.py        : NewsPanel + NewsFeedView
    lumina_app/calendar_dialog.py   : CalendarDialog
    lumina_app/task_note_panel.py   : TaskNotePanel
    lumina_app/todo_panel.py        : ToDoListPanel
    lumina_app/app.py               : App (jendela utama, lazy tab)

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

from lumina_app.app import main  # noqa: E402


if __name__ == '__main__':
    main()
