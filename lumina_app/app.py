"""Jendela utama aplikasi Lumina — PySide6 + Fluent Widgets (FluentWindow)."""

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon, QCursor
from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout, QMessageBox
from qfluentwidgets import (
    FluentWindow, NavigationItemPosition, FluentIcon as FIF,
    RoundMenu, Action,
)

from .utils import get_app_base_dirs, migrate_legacy_data
from . import _build_info, updater
from .theme import ThemeManager
from .qt_utils import init_invoker
from .folder_panel import FolderWorkspace
from .spreadsheet_panel import SpreadsheetPanel
from .drive_panel import DriveUploadPanel
from .task_note_panel import TaskNotePanel
from .todo_panel import ToDoListPanel
from .news_panel import NewsPanel


class LazyPage(QWidget):
    """Halaman yang baru membangun isinya saat pertama kali ditampilkan."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._factory = None
        self._inner = None
        self._building = False

    def set_factory(self, factory):
        self._factory = factory

    def ensure_built(self):
        # Guard re-entrancy: pembuatan panel berat (mis. QtWebEngine) bisa
        # memproses event loop dan memicu showEvent lagi sebelum _inner diisi.
        if self._inner is not None or self._factory is None or self._building:
            return self._inner
        self._building = True
        try:
            inner = self._factory(self)
            self._inner = inner
            self._layout.addWidget(inner)
        finally:
            self._building = False
        return self._inner

    def showEvent(self, event):
        super().showEvent(event)
        self.ensure_built()


class LuminaWindow(FluentWindow):
    def __init__(self):
        super().__init__()
        init_invoker()

        self.setWindowTitle('Lumina')
        self.resize(1280, 780)
        self.setMinimumSize(1024, 640)
        self._center_on_screen()

        self._lazy_pages = {}

        self._load_icon()

        # Tema (Terang / Gelap / Ikuti Sistem) berbasis qfluentwidgets
        self.theme = ThemeManager()
        self.theme.start(QApplication.instance())

        try:
            self.setMicaEffectEnabled(True)
        except Exception:
            pass
        try:
            self.navigationInterface.setExpandWidth(220)
        except Exception:
            pass

        # Halaman pertama: Folder Workspace (langsung dibuat; tab folder ada di dalamnya)
        self.folder_page = FolderWorkspace(self, self)
        self.folder_page.setObjectName('folderPage')
        self.addSubInterface(self.folder_page, FIF.FOLDER, 'Folder')

        # Halaman lain: lazy (dibuat saat pertama dibuka)
        self.task_page = self._make_lazy('task', lambda parent: TaskNotePanel(parent, self))
        self.addSubInterface(self.task_page, FIF.EDIT, 'Tugas & Catat')

        self.todo_page = self._make_lazy('todo', lambda parent: ToDoListPanel(parent, self))
        self.addSubInterface(self.todo_page, FIF.COMPLETED, 'To Do List')

        self.sheet_page = self._make_lazy('sheet', lambda parent: SpreadsheetPanel(parent, self))
        self.addSubInterface(self.sheet_page, FIF.LIBRARY, 'Spreadsheet')

        self.drive_page = self._make_lazy('drive', lambda parent: DriveUploadPanel(parent, self))
        self.addSubInterface(self.drive_page, FIF.CLOUD, 'Upload Drive')

        self.news_page = self._make_lazy('news', lambda parent: NewsPanel(parent, self))
        self.addSubInterface(self.news_page, FIF.GLOBE, 'Berita')

        # Browser diimpor saat halaman pertama kali dibuka (QtWebEngine berat saat start).
        self.browser_page = self._make_lazy('browser', self._make_browser_page)
        self.addSubInterface(self.browser_page, FIF.APPLICATION, 'Browser')

        # Menu bawah: Cek Update & tema
        try:
            self.navigationInterface.addItem(
                'update', FIF.UPDATE, 'Cek Update',
                onClick=lambda *_: self._check_updates(manual=True), selectable=False,
                position=NavigationItemPosition.BOTTOM,
            )
            self.navigationInterface.addItem(
                'theme', FIF.BRIGHTNESS, 'Tema',
                onClick=self._show_theme_menu, selectable=False,
                position=NavigationItemPosition.BOTTOM,
            )
        except Exception:
            pass

        self.switchTo(self.folder_page)

        # Cek update otomatis (hanya pada build exe resmi yang punya info repositori)
        if getattr(sys, 'frozen', False) and str(getattr(_build_info, 'REPO', '') or '').strip():
            QTimer.singleShot(3000, lambda: self._check_updates(manual=False))

    # ---------------- helpers ----------------

    def _center_on_screen(self):
        """Pusatkan jendela tepat di tengah area layar yang tersedia (di luar taskbar)."""
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        w = min(self.width(), avail.width())
        h = min(self.height(), avail.height())
        if w != self.width() or h != self.height():
            self.resize(w, h)
        x = avail.x() + (avail.width() - w) // 2
        y = avail.y() + (avail.height() - h) // 2
        self.move(x, y)

    def _check_updates(self, manual=False):
        try:
            updater.check_for_updates(self, manual=manual)
        except Exception as e:
            if manual:
                QMessageBox.warning(self, 'Cek Update', f'Gagal memeriksa update:\n{e}')

    def _load_icon(self):
        for base_dir in get_app_base_dirs():
            for icon_name in ('logo.ico', 'icon.ico', 'logo.png', 'icon.png'):
                icon_path = base_dir / icon_name
                if icon_path.exists():
                    try:
                        self.setWindowIcon(QIcon(str(icon_path)))
                        return
                    except Exception:
                        pass

    def _make_lazy(self, key, factory):
        page = LazyPage(self)
        page.setObjectName(f'page_{key}')
        page.set_factory(factory)
        self._lazy_pages[key] = page
        return page

    def _make_browser_page(self, parent):
        from .browser_panel import BrowserPanel
        return BrowserPanel(parent, self)

    # ---------------- tema ----------------

    def _show_theme_menu(self, *_args):
        menu = RoundMenu(parent=self)
        for mode, label, icon in (
            ('light', 'Terang', FIF.BRIGHTNESS),
            ('dark', 'Gelap', FIF.CONSTRACT),
            ('system', 'Ikuti Sistem', FIF.SETTING),
        ):
            menu.addAction(Action(
                icon, label,
                triggered=lambda checked=False, m=mode: self.theme.set_mode(m),
            ))
        try:
            menu.exec(QCursor.pos())
        except Exception:
            pass

    # ---------------- dipanggil dari FolderPage ----------------

    def send_to_upload(self, file_path: str):
        page = self._lazy_pages.get('drive')
        panel = page.ensure_built() if page is not None else None
        if panel is not None and hasattr(panel, 'load_file_from_path'):
            panel.load_file_from_path(file_path)
            self.switchTo(page)


_APP_MUTEX_HANDLE = None


def _ensure_app_mutex():
    """Named mutex Windows agar installer Inno Setup bisa mendeteksi Lumina yang sedang berjalan."""
    global _APP_MUTEX_HANDLE
    if _APP_MUTEX_HANDLE is not None:
        return
    try:
        if sys.platform.startswith('win'):
            import ctypes
            _APP_MUTEX_HANDLE = ctypes.windll.kernel32.CreateMutexW(None, False, 'LuminaAppMutex')
    except Exception:
        _APP_MUTEX_HANDLE = None


def main():
    app = QApplication(sys.argv)
    app.setApplicationName('Lumina')
    _ensure_app_mutex()
    migrate_legacy_data()
    init_invoker()
    window = LuminaWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
