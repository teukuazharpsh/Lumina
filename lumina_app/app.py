"""Jendela utama aplikasi Lumina — PySide6 + Fluent Widgets (FluentWindow)."""

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QCursor
from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout
from qfluentwidgets import (
    FluentWindow, NavigationItemPosition, FluentIcon as FIF,
    RoundMenu, Action,
)

from .utils import get_app_base_dirs
from .theme import ThemeManager
from .qt_utils import init_invoker
from .folder_panel import FolderPage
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

    def set_factory(self, factory):
        self._factory = factory

    def ensure_built(self):
        if self._inner is None and self._factory is not None:
            self._inner = self._factory(self)
            self._layout.addWidget(self._inner)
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

        self._folder_count = 0
        self._folder_pages = []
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

        # Halaman pertama: Folder (langsung dibuat)
        self.add_folder_page(first=True)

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

        # Menu bawah: tambah folder & tema
        try:
            self.navigationInterface.addItem(
                'add_folder', FIF.FOLDER_ADD, 'Tambah Folder',
                onClick=self._on_add_folder, selectable=False,
                position=NavigationItemPosition.BOTTOM,
            )
            self.navigationInterface.addItem(
                'theme', FIF.BRIGHTNESS, 'Tema',
                onClick=self._show_theme_menu, selectable=False,
                position=NavigationItemPosition.BOTTOM,
            )
        except Exception:
            pass

        self.switchTo(self._folder_pages[0])

    # ---------------- helpers ----------------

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

    # ---------------- folder pages ----------------

    def add_folder_page(self, first=False):
        self._folder_count += 1
        page = FolderPage(self, self)
        page.setObjectName(f'folderPage{self._folder_count}')
        self.addSubInterface(page, FIF.FOLDER, f'Folder {self._folder_count}')
        self._folder_pages.append(page)
        if not first:
            self.switchTo(page)
        return page

    def _on_add_folder(self, *_args):
        self.add_folder_page(first=False)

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


def main():
    app = QApplication(sys.argv)
    app.setApplicationName('Lumina')
    init_invoker()
    window = LuminaWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
