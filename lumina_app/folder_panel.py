"""Halaman Folder Workspace (PySide6): beberapa tab folder, masing-masing tree lazy + preview."""

import os
import shutil
import datetime
import threading
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTreeWidgetItem,
    QFileDialog, QInputDialog, QMessageBox, QStyle, QAbstractItemView,
    QScrollArea, QPushButton, QStackedWidget, QSizePolicy,
)
from qfluentwidgets import (
    PushButton, PrimaryPushButton, SearchLineEdit, TreeWidget,
    CaptionLabel, StrongBodyLabel, RoundMenu, Action, FluentIcon as FIF,
)

from .constants import (
    POLL_MS,
    IMAGE_EXTS_NATIVE,
    IMAGE_EXTS_PILLOW,
)
from .utils import (
    open_with_default_app,
    copy_to_clipboard,
    build_tree_text,
)
from .preview_panel import PreviewPanel

PATH_ROLE = Qt.UserRole
KIND_ROLE = Qt.UserRole + 1
LOADED_ROLE = Qt.UserRole + 2
PLACEHOLDER_ROLE = Qt.UserRole + 3


# ============================================================
# Tab button (custom strip)
# ============================================================

class _FolderTabButton(QWidget):
    clicked = Signal()
    closeClicked = Signal()

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 2, 0)
        layout.setSpacing(0)

        self.name_btn = QPushButton(title, self)
        self.name_btn.setObjectName('folderTabName')
        self.name_btn.setCursor(Qt.PointingHandCursor)
        self.name_btn.setToolTip(title)
        self.name_btn.clicked.connect(self.clicked.emit)
        layout.addWidget(self.name_btn)

        self.close_btn = QPushButton('×', self)
        self.close_btn.setObjectName('folderTabClose')
        self.close_btn.setFixedSize(22, 22)
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.setToolTip('Tutup tab')
        self.close_btn.clicked.connect(self.closeClicked.emit)
        layout.addWidget(self.close_btn)

        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)

    def set_active(self, active: bool):
        for w in (self, self.name_btn):
            w.setProperty('active', bool(active))
            w.style().unpolish(w)
            w.style().polish(w)
        self.name_btn.update()


# ============================================================
# Folder Workspace (header + tab strip + stacked tabs)
# ============================================================

class FolderWorkspace(QWidget):
    """Halaman Folder: tombol Tambah Folder + tab untuk tiap folder yang dibuka."""

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self._items = []   # list of {'button': _FolderTabButton, 'tab': FolderTab}

        self._build_ui()
        self._apply_theme(self.app.theme.tokens())
        try:
            self.app.theme.themeChanged.connect(self._on_theme_changed)
        except Exception:
            pass
        self._update_view()

    # ---------------- UI ----------------

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(8)
        header.addWidget(StrongBodyLabel('Folder', self))
        header.addWidget(CaptionLabel('Kelola beberapa folder dalam tab terpisah', self))
        header.addStretch(1)
        self.add_btn = PrimaryPushButton(FIF.FOLDER_ADD, 'Tambah Folder', self)
        self.add_btn.clicked.connect(self.add_folder_dialog)
        header.addWidget(self.add_btn)
        layout.addLayout(header)

        # Tab strip
        self.tab_scroll = QScrollArea(self)
        self.tab_scroll.setWidgetResizable(False)
        self.tab_scroll.setFixedHeight(44)
        self.tab_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tab_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.tab_scroll.setFrameShape(QScrollArea.NoFrame)
        self.tab_scroll.setStyleSheet('QScrollArea { background: transparent; border: none; }')

        self._tab_host = QWidget()
        self._tab_host.setStyleSheet('background: transparent;')
        self._tab_layout = QHBoxLayout(self._tab_host)
        self._tab_layout.setContentsMargins(0, 0, 0, 0)
        self._tab_layout.setSpacing(4)
        self.tab_scroll.setWidget(self._tab_host)
        layout.addWidget(self.tab_scroll)

        # Halaman konten tab
        self.stack = QStackedWidget(self)
        layout.addWidget(self.stack, 1)

        # Empty state
        self.empty_page = QWidget(self)
        empty_layout = QVBoxLayout(self.empty_page)
        empty_layout.addStretch(1)
        title = StrongBodyLabel('Belum ada folder yang dibuka', self.empty_page)
        title.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(title)
        sub = CaptionLabel('Tambahkan folder untuk mulai menjelajah file dan preview-nya.', self.empty_page)
        sub.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(sub)
        empty_btn = PrimaryPushButton(FIF.FOLDER_ADD, 'Tambah Folder', self.empty_page)
        empty_btn.clicked.connect(self.add_folder_dialog)
        empty_layout.addSpacing(6)
        empty_layout.addWidget(empty_btn, 0, Qt.AlignHCenter)
        empty_layout.addStretch(2)
        self.stack.addWidget(self.empty_page)
        self._update_view()

    def _apply_theme(self, t):
        self._tab_host.setStyleSheet(f"""
        QPushButton#folderTabName {{
            background: transparent;
            border: 1px solid transparent;
            border-radius: 6px;
            padding: 5px 8px;
            color: {t['text_secondary']};
            font-family: 'Segoe UI';
            font-size: 10pt;
            text-align: left;
        }}
        QPushButton#folderTabName:hover {{
            background: {t['surface_alt']};
            color: {t['text']};
        }}
        QPushButton#folderTabName[active="true"] {{
            background: {t['accent_soft']};
            color: {t['accent']};
            border: 1px solid {t['border']};
            font-weight: 600;
        }}
        QPushButton#folderTabClose {{
            background: transparent;
            border: none;
            color: {t['text_muted']};
            font-family: 'Segoe UI';
            font-size: 12pt;
            padding: 0px;
        }}
        QPushButton#folderTabClose:hover {{
            background: {t['danger_bg']};
            color: {t['danger']};
            border-radius: 4px;
        }}
        """)

    def _on_theme_changed(self, *_):
        try:
            self._apply_theme(self.app.theme.tokens())
        except Exception:
            pass

    # ---------------- tab management ----------------

    def add_folder_dialog(self):
        folder = QFileDialog.getExistingDirectory(self, 'Pilih folder')
        if not folder:
            return
        self.add_folder(folder)

    def add_folder(self, folder_path: str):
        if not folder_path:
            return None
        try:
            path_str = str(Path(folder_path).resolve())
        except Exception:
            path_str = str(folder_path)

        # Jika folder sudah dibuka di tab lain → langsung pilih tab tersebut
        for item in self._items:
            tab = item['tab']
            if tab.root_path is not None and str(tab.root_path) == path_str:
                self._select_item(item)
                return tab

        tab = FolderTab(self.stack, self.app)
        tab.setObjectName(f'folderTab{len(self._items) + 1}')
        self.stack.addWidget(tab)

        base_title = Path(path_str).name or path_str
        existing_titles = {item['tab'].property('tabTitle') for item in self._items}
        title = base_title
        n = 2
        while title in existing_titles:
            title = f'{base_title} ({n})'
            n += 1
        tab.setProperty('tabTitle', title)

        button = _FolderTabButton(title, self._tab_host)
        self._tab_layout.addWidget(button)
        item = {'button': button, 'tab': tab}
        self._items.append(item)

        button.clicked.connect(lambda b=button: self._select_button(b))
        button.closeClicked.connect(lambda b=button: self._close_button(b))

        tab.open_root(path_str)
        self.stack.setCurrentWidget(tab)
        self.tab_scroll.show()
        self._tab_host.adjustSize()
        self._update_active_styles()
        QTimer.singleShot(0, lambda b=button: self.tab_scroll.ensureWidgetVisible(b))
        return tab

    def _item_by_button(self, button):
        for item in self._items:
            if item['button'] is button:
                return item
        return None

    def _select_button(self, button):
        item = self._item_by_button(button)
        if item is not None:
            self._select_item(item)

    def _select_item(self, item):
        self.stack.setCurrentWidget(item['tab'])
        self._update_active_styles()
        try:
            self.tab_scroll.ensureWidgetVisible(item['button'])
        except Exception:
            pass

    def _close_button(self, button):
        item = self._item_by_button(button)
        if item is None:
            return
        idx = self._items.index(item)
        tab = item['tab']

        try:
            tab.close_tab()
        except Exception:
            pass
        self.stack.removeWidget(tab)
        tab.deleteLater()

        self._tab_layout.removeWidget(button)
        button.setParent(None)
        button.deleteLater()
        self._items.pop(idx)

        if self._items:
            new_idx = min(idx, len(self._items) - 1)
            self._select_item(self._items[new_idx])
        else:
            self.stack.setCurrentWidget(self.empty_page)
        self._tab_host.adjustSize()
        self._update_view()

    def _update_active_styles(self):
        current = self.stack.currentWidget()
        for item in self._items:
            item['button'].set_active(item['tab'] is current)

    def _update_view(self):
        has_tabs = bool(self._items)
        self.tab_scroll.setVisible(has_tabs)
        if not has_tabs:
            self.stack.setCurrentWidget(self.empty_page)
        self._update_active_styles()

    def closeEvent(self, event):
        for item in self._items:
            try:
                item['tab'].close_tab()
            except Exception:
                pass
        super().closeEvent(event)


# ============================================================
# FolderTab — isi satu tab folder (tree lazy + preview)
# ============================================================

class FolderTab(QWidget):
    """Satu tab folder: tree folder lazy-load di kiri, preview file di kanan."""

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.root_path = None
        self.open_paths = set()
        self._dir_cache = {}
        self._suppress_events = False
        self._search_mode = False
        self._search_token = 0
        self._pending_query = ''

        self._dir_icon = self.style().standardIcon(QStyle.SP_DirIcon)
        self._file_icon = self.style().standardIcon(QStyle.SP_FileIcon)

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(POLL_MS)
        self._poll_timer.timeout.connect(self._poll)

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(350)
        self._search_timer.timeout.connect(self._start_search)

        self._build_ui()

    # ---------------- UI ----------------

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(6)
        self.new_folder_btn = PushButton(FIF.FOLDER_ADD, 'Folder Baru', self)
        self.new_folder_btn.clicked.connect(self._toolbar_new_folder)
        top.addWidget(self.new_folder_btn)

        self.expand_btn = PushButton('Expand All', self)
        self.expand_btn.clicked.connect(self.expand_all)
        top.addWidget(self.expand_btn)

        self.collapse_btn = PushButton('Collapse All', self)
        self.collapse_btn.clicked.connect(self.collapse_all)
        top.addWidget(self.collapse_btn)

        self.copy_tree_btn = PushButton(FIF.COPY, 'Salin Tree', self)
        self.copy_tree_btn.clicked.connect(self.copy_tree_text)
        top.addWidget(self.copy_tree_btn)

        self.path_label = CaptionLabel('Belum dipilih', self)
        top.addWidget(self.path_label, 1)
        layout.addLayout(top)

        self.search_edit = SearchLineEdit(self)
        self.search_edit.setPlaceholderText('Cari file / folder...')
        self.search_edit.textChanged.connect(self._on_search_changed)
        layout.addWidget(self.search_edit)

        splitter = QSplitter(Qt.Horizontal, self)
        splitter.setChildrenCollapsible(False)

        self.tree = TreeWidget(splitter)
        self.tree.setHeaderHidden(True)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.setIndentation(16)
        self.tree.itemExpanded.connect(self._on_item_expanded)
        self.tree.itemCollapsed.connect(self._on_item_collapsed)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree.currentItemChanged.connect(self._on_current_item_changed)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)

        self.preview = PreviewPanel(splitter, self.app)

        splitter.addWidget(self.tree)
        splitter.addWidget(self.preview)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([420, 760])
        layout.addWidget(splitter, 1)

        self.status = CaptionLabel('—', self)
        layout.addWidget(self.status)

        try:
            self._sc_rename = QShortcut(QKeySequence('F2'), self.tree, activated=self._shortcut_rename)
            self._sc_delete = QShortcut(QKeySequence.Delete, self.tree, activated=self._shortcut_delete)
        except Exception:
            pass

    # ---------------- open / close ----------------

    def open_root(self, folder: str):
        self.root_path = Path(folder)
        self.open_paths = {str(self.root_path)}
        self._search_mode = False
        try:
            self.search_edit.blockSignals(True)
            self.search_edit.clear()
            self.search_edit.blockSignals(False)
        except Exception:
            pass
        self.path_label.setText(str(self.root_path))
        self._rebuild_tree()
        if not self._poll_timer.isActive():
            self._poll_timer.start()

    def close_tab(self):
        try:
            self._poll_timer.stop()
            self._search_timer.stop()
        except Exception:
            pass

    # ---------------- helpers ----------------

    @staticmethod
    def _is_dir_entry(entry) -> bool:
        try:
            return entry.is_dir(follow_symlinks=False)
        except OSError:
            return False

    @classmethod
    def _list_dir(cls, path):
        try:
            entries = list(os.scandir(path))
        except (PermissionError, FileNotFoundError, OSError):
            return []
        entries.sort(key=lambda e: (not cls._is_dir_entry(e), e.name.lower()))
        return [
            (e.name, 'folder' if cls._is_dir_entry(e) else 'file', str(Path(path) / e.name))
            for e in entries
        ]

    def _scan_recursive(self, path):
        result = []
        for name, kind, full in self._list_dir(path):
            if kind == 'folder':
                result.append((name, 'folder', self._scan_recursive(full)))
            else:
                result.append((name, 'file', None))
        return result

    @staticmethod
    def _item_path(item):
        return item.data(0, PATH_ROLE)

    @staticmethod
    def _item_kind(item):
        return item.data(0, KIND_ROLE)

    def _make_item(self, parent_item, name, kind, full_path):
        item = QTreeWidgetItem([name])
        item.setData(0, PATH_ROLE, full_path)
        item.setData(0, KIND_ROLE, kind)
        item.setData(0, LOADED_ROLE, False)
        item.setIcon(0, self._dir_icon if kind == 'folder' else self._file_icon)
        if parent_item is None:
            self.tree.addTopLevelItem(item)
        else:
            parent_item.addChild(item)
        if kind == 'folder':
            ph = QTreeWidgetItem([''])
            ph.setData(0, PLACEHOLDER_ROLE, True)
            item.addChild(ph)
        return item

    def _load_children(self, item, full_path, force=False):
        if not force and item.data(0, LOADED_ROLE):
            return
        if not os.path.isdir(full_path):
            return
        entries = self._list_dir(full_path)
        item.takeChildren()
        self._dir_cache[full_path] = entries
        prev = self._suppress_events
        self._suppress_events = True
        try:
            for name, kind, child_path in entries:
                child = self._make_item(item, name, kind, child_path)
                if kind == 'folder' and child_path in self.open_paths:
                    child.setExpanded(True)
                    self._load_children(child, child_path)
            item.setData(0, LOADED_ROLE, True)
        finally:
            self._suppress_events = prev

    # ---------------- events ----------------

    def _on_item_expanded(self, item):
        if self._suppress_events:
            return
        path = self._item_path(item)
        if not path:
            return
        self.open_paths.add(path)
        if self._search_mode:
            return
        if self._item_kind(item) == 'folder':
            self._load_children(item, path)

    def _on_item_collapsed(self, item):
        if self._suppress_events:
            return
        path = self._item_path(item)
        if not path:
            return
        self.open_paths.discard(path)
        if not self._search_mode:
            item.setData(0, LOADED_ROLE, False)

    def _on_item_double_clicked(self, item, _col):
        path = self._item_path(item)
        if path and self._item_kind(item) == 'file':
            open_with_default_app(path)

    def _on_current_item_changed(self, current, _previous):
        if current is None:
            return
        path = self._item_path(current)
        if path and self._item_kind(current) == 'file' and os.path.isfile(path):
            self.preview.show_file(path)

    # ---------------- tree rebuild ----------------

    def _rebuild_tree(self):
        if not self.root_path or not self.root_path.exists():
            return
        self._search_mode = False
        self._suppress_events = True
        try:
            self.tree.clear()
            self._dir_cache = {}
            root_name = self.root_path.name or str(self.root_path)
            root_item = self._make_item(None, root_name, 'folder', str(self.root_path))
            root_item.setExpanded(True)
            self._load_children(root_item, str(self.root_path))
        finally:
            self._suppress_events = False
        self._update_status()

    def refresh(self, force=True):
        self._rebuild_tree()

    # ---------------- poll ----------------

    def _poll(self):
        if self.root_path and self.root_path.exists() and not self._search_mode:
            self._refresh_visible_dirs()

    def _iter_items(self):
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            it = stack.pop()
            if it is None:
                continue
            yield it
            for i in range(it.childCount()):
                stack.append(it.child(i))

    def _refresh_visible_dirs(self):
        root_str = str(self.root_path)
        for item in list(self._iter_items()):
            if self._item_kind(item) != 'folder':
                continue
            path = self._item_path(item)
            if not path or not os.path.isdir(path):
                continue
            if not item.data(0, LOADED_ROLE):
                continue
            if path != root_str and path not in self.open_paths:
                continue
            entries = self._list_dir(path)
            if entries != self._dir_cache.get(path):
                self._load_children(item, path, force=True)

    # ---------------- context menu & file actions ----------------

    def _show_context_menu(self, pos):
        item = self.tree.itemAt(pos)
        if item is None:
            return
        path = self._item_path(item)
        if not path:
            return
        self.tree.setCurrentItem(item)
        is_file = self._item_kind(item) == 'file'
        ext = Path(path).suffix.lower() if is_file else ''

        menu = RoundMenu(parent=self)
        menu.addAction(Action(FIF.FOLDER, 'Buka', triggered=lambda checked=False: open_with_default_app(path)))
        menu.addSeparator()
        menu.addAction(Action(FIF.EDIT, 'Ganti Nama', triggered=lambda checked=False: self._rename_item(item, path)))
        menu.addAction(Action(FIF.FOLDER_ADD, 'Buat Folder Baru di Sini', triggered=lambda checked=False: self._new_folder_here(path)))
        menu.addAction(Action(FIF.DELETE, 'Hapus', triggered=lambda checked=False: self._delete_item(path)))
        menu.addSeparator()
        if is_file:
            menu.addAction(Action(FIF.CLOUD, 'Kirim ke Tab Upload ke Drive',
                                  triggered=lambda checked=False: self.app.send_to_upload(path)))
            if ext in (IMAGE_EXTS_NATIVE | IMAGE_EXTS_PILLOW):
                menu.addAction(Action(FIF.COPY, 'Salin Path Gambar',
                                      triggered=lambda checked=False: self._copy_path(path)))
            menu.addSeparator()
        menu.addAction(Action(FIF.COPY, 'Salin Path Lengkap',
                              triggered=lambda checked=False: self._copy_path(path)))
        try:
            menu.exec(self.tree.viewport().mapToGlobal(pos))
        except Exception:
            pass

    def _shortcut_rename(self):
        item = self.tree.currentItem()
        if item is not None:
            path = self._item_path(item)
            if path:
                self._rename_item(item, path)

    def _shortcut_delete(self):
        item = self.tree.currentItem()
        if item is not None:
            path = self._item_path(item)
            if path:
                self._delete_item(path)

    def _toolbar_new_folder(self):
        if not self.root_path:
            QMessageBox.information(self, 'Info', 'Pilih folder terlebih dahulu.')
            return
        item = self.tree.currentItem()
        target = self._item_path(item) if item is not None else str(self.root_path)
        self._new_folder_here(target or str(self.root_path))

    def _rename_item(self, item, path):
        old_path = Path(path)
        if not old_path.exists():
            QMessageBox.warning(self, 'Error', 'File atau folder tidak ditemukan.')
            return
        is_folder = old_path.is_dir()
        item_type = 'Folder' if is_folder else 'File'
        new_name, ok = QInputDialog.getText(
            self, f'Ganti Nama {item_type}',
            f'Masukkan nama baru untuk {item_type.lower()}:',
            text=old_path.name,
        )
        if not ok or not new_name or not new_name.strip() or new_name == old_path.name:
            return
        new_path = old_path.parent / new_name.strip()
        if new_path.exists():
            QMessageBox.warning(self, 'Gagal', f'{item_type} dengan nama "{new_name}" sudah ada.')
            return
        try:
            old_path.rename(new_path)
            if is_folder and str(old_path) in self.open_paths:
                self.open_paths.discard(str(old_path))
                self.open_paths.add(str(new_path))
            self.refresh(force=True)
            self.status.setText(f'Berhasil ganti nama: {new_name}')
            QTimer.singleShot(2800, self._update_status)
        except Exception as e:
            QMessageBox.critical(self, 'Gagal Mengganti Nama', str(e))

    def _new_folder_here(self, target_path):
        target_dir = Path(target_path)
        if target_dir.is_file():
            target_dir = target_dir.parent
        if not target_dir.exists() or not target_dir.is_dir():
            QMessageBox.information(self, 'Info', 'Pilih folder terlebih dahulu.')
            return
        folder_name, ok = QInputDialog.getText(
            self, 'Tambah Folder Baru',
            f'Nama folder baru (di dalam "{target_dir.name}"):',
        )
        if not ok or not folder_name or not folder_name.strip():
            return
        new_folder_path = target_dir / folder_name.strip()
        if new_folder_path.exists():
            QMessageBox.warning(self, 'Gagal', f'Folder "{folder_name}" sudah ada.')
            return
        try:
            new_folder_path.mkdir(parents=True, exist_ok=False)
            self.open_paths.add(str(target_dir))
            self.refresh(force=True)
            self.status.setText(f'Folder baru dibuat: {folder_name}')
            QTimer.singleShot(2800, self._update_status)
        except Exception as e:
            QMessageBox.critical(self, 'Gagal Membuat Folder', str(e))

    def _delete_item(self, path):
        target_path = Path(path)
        if not target_path.exists():
            QMessageBox.warning(self, 'Error', 'File atau folder tidak ditemukan.')
            return
        if self.root_path and target_path == self.root_path:
            QMessageBox.warning(self, 'Peringatan', 'Tidak bisa menghapus root folder yang sedang dibuka.')
            return
        is_folder = target_path.is_dir()
        item_type = 'Folder' if is_folder else 'File'
        confirm_msg = f'Apakah Anda yakin ingin menghapus {item_type.lower()}:\n"{target_path.name}"?'
        if is_folder:
            confirm_msg += '\n\nSemua isi di dalam folder ini juga akan terhapus!'
        reply = QMessageBox.question(self, f'Konfirmasi Hapus {item_type}', confirm_msg,
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply != QMessageBox.Yes:
            return
        try:
            if is_folder:
                shutil.rmtree(str(target_path))
                self.open_paths.discard(str(target_path))
            else:
                target_path.unlink()
            self.refresh(force=True)
            self.status.setText(f'{item_type} berhasil dihapus: {target_path.name}')
            QTimer.singleShot(2800, self._update_status)
        except Exception as e:
            QMessageBox.critical(self, 'Gagal Menghapus', str(e))

    def _copy_path(self, path):
        copy_to_clipboard(path)
        self.status.setText(f'Disalin: {path}')
        QTimer.singleShot(2800, self._update_status)

    # ---------------- copy tree ----------------

    def copy_tree_text(self):
        if not self.root_path:
            QMessageBox.information(self, 'Info', 'Pilih folder terlebih dahulu.')
            return
        self.status.setText('Memindai struktur folder...')
        root_path = self.root_path

        def worker():
            snapshot = self._scan_recursive(str(root_path))
            text = build_tree_text(root_path.name, snapshot)
            from .qt_utils import ui_call
            ui_call(lambda: self._finish_copy_tree(text))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_copy_tree(self, text):
        copy_to_clipboard(text)
        self.status.setText(f'Struktur tree disalin ({len(text.splitlines())} baris)')
        QTimer.singleShot(2800, self._update_status)

    # ---------------- expand / collapse ----------------

    def expand_all(self):
        if not self.root_path:
            return
        self._suppress_events = True
        try:
            stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
            while stack:
                item = stack.pop()
                if item is None:
                    continue
                if self._item_kind(item) == 'folder':
                    path = self._item_path(item)
                    if path:
                        self.open_paths.add(path)
                        self._load_children(item, path)
                    item.setExpanded(True)
                for i in range(item.childCount()):
                    stack.append(item.child(i))
        finally:
            self._suppress_events = False

    def collapse_all(self):
        self._suppress_events = True
        try:
            for item in list(self._iter_items()):
                if self._item_kind(item) == 'folder':
                    path = self._item_path(item)
                    if path:
                        self.open_paths.discard(path)
                    item.setData(0, LOADED_ROLE, False)
                    item.setExpanded(False)
        finally:
            self._suppress_events = False

    # ---------------- search ----------------

    def _on_search_changed(self, text):
        query = (text or '').strip()
        self._search_token += 1
        self._search_timer.stop()
        if not self.root_path or not self.root_path.exists():
            return
        if not query:
            if self._search_mode:
                self._search_mode = False
                self._rebuild_tree()
            else:
                self._update_status()
            return
        self._pending_query = query
        self._search_timer.start()

    def _start_search(self):
        query = self._pending_query
        if not query or not self.root_path:
            return
        token = self._search_token
        self.status.setText(f'Mencari "{query}"...')
        root_path = self.root_path

        def worker():
            snapshot = self._scan_recursive(str(root_path))
            from .qt_utils import ui_call
            ui_call(lambda: self._show_search_results(query, token, snapshot))

        threading.Thread(target=worker, daemon=True).start()

    def _show_search_results(self, query, token, snapshot):
        if token != self._search_token or not self.root_path:
            return
        if self.search_edit.text().strip() != query:
            return
        self._search_mode = True
        q = query.lower()
        matches = [0]

        def filter_tree(entries, parent_full):
            out = []
            for name, kind, children in entries:
                full = str(Path(parent_full) / name)
                self_match = q in name.lower()
                if kind == 'folder':
                    sub = filter_tree(children or [], full)
                    if self_match or sub:
                        out.append((name, 'folder', full, sub, self_match))
                elif self_match:
                    out.append((name, 'file', full, None, True))
            return out

        filtered = filter_tree(snapshot, str(self.root_path))

        self._suppress_events = True
        try:
            self.tree.clear()
            self._dir_cache = {}
            root_name = self.root_path.name or str(self.root_path)
            root_item = QTreeWidgetItem([root_name])
            root_item.setData(0, PATH_ROLE, str(self.root_path))
            root_item.setData(0, KIND_ROLE, 'folder')
            root_item.setIcon(0, self._dir_icon)
            self.tree.addTopLevelItem(root_item)

            def insert(entries, parent_item):
                for name, kind, full, sub, self_match in entries:
                    child = QTreeWidgetItem([name])
                    child.setData(0, PATH_ROLE, full)
                    child.setData(0, KIND_ROLE, kind)
                    child.setIcon(0, self._dir_icon if kind == 'folder' else self._file_icon)
                    parent_item.addChild(child)
                    if kind == 'folder':
                        if self_match:
                            matches[0] += 1
                        insert(sub or [], child)
                        if sub:
                            child.setExpanded(True)
                    else:
                        matches[0] += 1

            insert(filtered, root_item)
            root_item.setExpanded(True)
        finally:
            self._suppress_events = False

        self.status.setText(f'{matches[0]} cocok untuk "{query}"')

    def _update_status(self):
        if self.search_edit.text().strip():
            return
        now = datetime.datetime.now().strftime('%H:%M:%S')
        self.status.setText(f'Auto-sync setiap {POLL_MS // 1000} dtk · terakhir {now}')
