"""
Pintara (Lumina) — aplikasi desktop produktivitas berbasis Tkinter.

Package ini berisi modul-modul terpisah yang sebelumnya menyatu di Lumina.py:

    constants.py        : semua konstanta & konfigurasi
    utils.py            : helper umum (path, clipboard, tree text, dll.)
    news_utils.py       : helper RSS / terjemahan
    preview_panel.py    : PreviewPanel (kode, gambar, PDF, CSV)
    folder_panel.py     : FolderPanel (tree folder, auto-refresh, aksi file)
    spreadsheet_panel.py: SpreadsheetPanel (lihat Google Spreadsheet sebagai tabel)
    drive_panel.py      : DriveUploadPanel (upload ke Google Drive)
    news_panel.py       : NewsPanel + NewsFeedView (pembaca RSS)
    calendar_dialog.py  : CalendarDialog (popup kalender)
    task_note_panel.py  : TaskNotePanel (catat tugas ke Spreadsheet & Telegram)
    todo_panel.py       : ToDoListPanel (to-do list tersinkron Spreadsheet)
    app.py              : App (jendela utama + lazy tab)
"""

__version__ = '2.0.0'
__app_name__ = 'Pintara'
