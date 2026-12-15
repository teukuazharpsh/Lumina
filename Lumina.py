#!/usr/bin/env python3
"""
Lumina — Entry point aplikasi (PySide6 + Fluent Widgets).

Kode aplikasi berada di package `lumina_app/`:

    lumina_app/constants.py         : konstanta & konfigurasi
    lumina_app/utils.py             : helper umum
    lumina_app/news_utils.py        : helper RSS / terjemahan
    lumina_app/theme.py             : tema Terang/Gelap/Ikuti Sistem (qfluentwidgets)
    lumina_app/qt_utils.py          : helper lintas thread Qt
    lumina_app/preview_panel.py     : PreviewPanel (kode, gambar, PDF, CSV)
    lumina_app/folder_panel.py      : FolderPage (tree folder lazy + auto-sync)
    lumina_app/spreadsheet_panel.py : SpreadsheetPanel (Google Spreadsheet CSV)
    lumina_app/drive_panel.py       : DriveUploadPanel (upload ke Google Drive)
    lumina_app/news_panel.py        : NewsPanel + NewsFeedView (pembaca RSS)
    lumina_app/calendar_dialog.py   : helper CalendarPicker
    lumina_app/task_note_panel.py   : TaskNotePanel (tugas, catatan, status)
    lumina_app/todo_panel.py        : ToDoListPanel (to-do list Spreadsheet)
    lumina_app/app.py               : LuminaWindow (FluentWindow + sidebar)

Jalankan dengan Python 64-bit:  py -3.12-64 Lumina.py
Dependensi utama (lihat requirements.txt):
    pip install PySide6 PySide6-Fluent-Widgets
Dependensi opsional (lihat requirements-optional.txt):
    PyMuPDF (preview PDF), google-api-python-client + google-auth-httplib2 +
    google-auth-oauthlib (upload Google Drive).
"""

import sys
import os

_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from lumina_app.app import main  # noqa: E402


if __name__ == '__main__':
    main()
