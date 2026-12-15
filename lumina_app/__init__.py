"""
Lumina — aplikasi desktop produktivitas berbasis PySide6 + Fluent Widgets.

Package ini berisi modul-modul terpisah:

    constants.py         : semua konstanta & konfigurasi
    utils.py             : helper umum (path, clipboard, tree text, dll.)
    news_utils.py        : helper RSS / terjemahan
    theme.py             : tema Terang/Gelap/Ikuti Sistem (qfluentwidgets)
    qt_utils.py          : helper lintas thread Qt
    preview_panel.py     : PreviewPanel (kode, gambar, PDF, CSV)
    folder_panel.py      : FolderPage (tree folder lazy + preview + auto-sync)
    spreadsheet_panel.py : SpreadsheetPanel (lihat Google Spreadsheet sebagai tabel)
    drive_panel.py       : DriveUploadPanel (upload ke Google Drive)
    news_panel.py        : NewsPanel + NewsFeedView (pembaca RSS)
    calendar_dialog.py   : helper CalendarPicker
    task_note_panel.py   : TaskNotePanel (catat tugas ke Spreadsheet & Telegram)
    todo_panel.py        : ToDoListPanel (to-do list tersinkron Spreadsheet)
    app.py               : LuminaWindow (FluentWindow + sidebar navigation)
"""

__version__ = '3.0.0'
__app_name__ = 'Lumina'
