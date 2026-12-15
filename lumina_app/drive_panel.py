"""Halaman Upload ke Google Drive (PySide6 + Fluent Widgets)."""

import os
import sys
import datetime
import tempfile
import mimetypes
import threading
import webbrowser
from pathlib import Path

from PySide6.QtCore import Qt, QEvent, QTimer
from PySide6.QtGui import QPixmap, QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFileDialog, QMessageBox,
    QApplication, QSizePolicy,
)
from qfluentwidgets import (
    PushButton, PrimaryPushButton, LineEdit, BodyLabel, StrongBodyLabel,
    CaptionLabel, SimpleCardWidget, FluentIcon as FIF,
)

from .constants import IMAGE_EXTS_NATIVE, IMAGE_EXTS_PILLOW
from .utils import (
    file_icon,
    get_app_base_dirs,
    get_persistent_dir,
    parse_drive_folder_id,
)
from .qt_utils import ui_call


class DriveUploadPanel(QWidget):
    """Tab upload file / gambar clipboard ke folder Google Drive (OAuth2)."""

    SCOPES = ['https://www.googleapis.com/auth/drive.file']

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self._source_file_path = None
        self._qimage = None
        self._preview_pix = None

        self._build_ui()
        try:
            self._paste_shortcut = QShortcut(QKeySequence('Ctrl+V'), self)
            self._paste_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            self._paste_shortcut.activated.connect(self._paste_clipboard)
            self._paste_shortcut.setEnabled(False)
        except Exception:
            self._paste_shortcut = None

    def showEvent(self, event):
        super().showEvent(event)
        if self._paste_shortcut is not None:
            self._paste_shortcut.setEnabled(True)

    def hideEvent(self, event):
        super().hideEvent(event)
        if self._paste_shortcut is not None:
            self._paste_shortcut.setEnabled(False)

    # ---------------- UI ----------------

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(BodyLabel('Link Folder Drive', self))
        self.url_edit = LineEdit(self)
        self.url_edit.setPlaceholderText('https://drive.google.com/drive/folders/...')
        self.url_edit.installEventFilter(self)
        top.addWidget(self.url_edit, 1)
        self.open_folder_btn = PushButton(FIF.FOLDER, 'Buka Folder', self)
        self.open_folder_btn.clicked.connect(self._open_folder_in_browser)
        top.addWidget(self.open_folder_btn)
        layout.addLayout(top)

        card = SimpleCardWidget(self)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(15, 15, 15, 15)
        self.preview_label = QLabel(
            'Paste gambar dari clipboard\n'
            'atau\n'
            'kirim file dari tab Folder / pilih lewat tombol "Pilih File..."\n\n'
            '(Mendukung semua format: gambar, PDF, Word, Excel, PPT, kode, zip, teks, dll.)',
            card)
        self.preview_label.setAlignment(Qt.AlignCenter)
        self.preview_label.setWordWrap(True)
        self.preview_label.setMinimumHeight(190)
        self.preview_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        card_layout.addWidget(self.preview_label)
        layout.addWidget(card, 1)

        name_row = QHBoxLayout()
        name_row.setSpacing(6)
        name_row.addWidget(BodyLabel('Nama file', self))
        self.filename_edit = LineEdit(self)
        self.filename_edit.setFixedWidth(280)
        name_row.addWidget(self.filename_edit)
        self.ext_label = StrongBodyLabel('.png', self)
        name_row.addWidget(self.ext_label)
        name_row.addStretch(1)
        layout.addLayout(name_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self.paste_btn = PushButton(FIF.PASTE, 'Paste dari Clipboard', self)
        self.paste_btn.clicked.connect(self._paste_clipboard)
        btn_row.addWidget(self.paste_btn)

        self.pick_file_btn = PushButton(FIF.DOCUMENT, 'Pilih File...', self)
        self.pick_file_btn.clicked.connect(self._pick_file)
        btn_row.addWidget(self.pick_file_btn)

        self.upload_btn = PrimaryPushButton(FIF.CLOUD, 'Kirim ke Drive', self)
        self.upload_btn.setEnabled(False)
        self.upload_btn.clicked.connect(self._start_upload)
        btn_row.addWidget(self.upload_btn)

        self.clear_btn = PushButton(FIF.DELETE, 'Hapus / Batal', self)
        self.clear_btn.setEnabled(False)
        self.clear_btn.clicked.connect(self._clear_preview)
        btn_row.addWidget(self.clear_btn)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        self.status = CaptionLabel(
            'Siap. Pilih file atau paste gambar dari clipboard lalu kirim ke Google Drive.', self)
        layout.addWidget(self.status)

        self._auto_filename('.png')

    # ---------------- helpers ----------------

    def eventFilter(self, obj, event):
        if obj is self.url_edit and event.type() == QEvent.FocusIn:
            if not self.url_edit.text().strip():
                try:
                    clip = QApplication.clipboard().text().strip()
                    if 'drive.google.com' in clip and '/folders/' in clip:
                        self.url_edit.setText(clip)
                except Exception:
                    pass
        return super().eventFilter(obj, event)

    def _auto_filename(self, ext='.png'):
        now = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        self.filename_edit.setText(f'upload_{now}')
        self.ext_label.setText(ext)

    @staticmethod
    def _fmt_size(size):
        if size < 1024:
            return f'{size} B'
        if size < 1024 * 1024:
            return f'{size / 1024:.1f} KB'
        return f'{size / (1024 * 1024):.1f} MB'

    def _show_pixmap_preview(self, pix: QPixmap):
        self._preview_pix = pix
        scaled = pix.scaled(520, 320, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.preview_label.setPixmap(scaled)

    # ---------------- inputs ----------------

    def load_file_from_path(self, path: str):
        p = Path(path)
        if not p.exists() or not p.is_file():
            self.status.setText(f'File tidak ditemukan: {path}')
            return
        self._source_file_path = str(p.resolve())
        self._qimage = None
        ext = p.suffix.lower()
        name = p.name
        self.filename_edit.setText(p.stem)
        self.ext_label.setText(ext)

        try:
            size_bytes = os.path.getsize(str(p))
            size_str = self._fmt_size(size_bytes)
        except OSError:
            size_bytes = 0
            size_str = 'Ukuran tidak diketahui'

        previewed = False
        if ext in (IMAGE_EXTS_NATIVE | IMAGE_EXTS_PILLOW):
            pix = QPixmap(str(p))
            if not pix.isNull():
                self._show_pixmap_preview(pix)
                previewed = True
                self.status.setText(
                    f'Gambar siap: {name} ({pix.width()}×{pix.height()} px, {size_str}). '
                    f'Klik "Kirim ke Drive" untuk upload.')

        if not previewed:
            self._preview_pix = None
            self.preview_label.setPixmap(QPixmap())
            self.preview_label.setText(
                f'File Siap Diunggah:\n\n"{name}"\n\n'
                f'Ukuran: {size_str}\n'
                f'Ekstensi: {ext.upper() if ext else "Tanpa Ekstensi"}\n\n'
                f'Lokasi: {p}')
            self.status.setText(
                f'File siap: {name} ({size_str}). Klik "Kirim ke Drive" untuk upload.')

        self.upload_btn.setEnabled(True)
        self.clear_btn.setEnabled(True)

    def _pick_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, 'Pilih File untuk Diupload ke Drive', '',
            'Semua File (*.*);;File Gambar (*.png *.jpg *.jpeg *.gif *.bmp *.webp *.ico);;'
            'Dokumen (*.pdf *.docx *.doc *.xlsx *.xls *.pptx *.ppt *.txt *.csv);;'
            'Kode & Skrip (*.py *.c *.cpp *.h *.hpp *.ino *.js *.html *.css *.json *.md);;'
            'Arsip (*.zip *.rar *.7z *.tar *.gz)'
        )
        if file_path:
            self.load_file_from_path(file_path)

    def _paste_clipboard(self):
        cb = QApplication.clipboard()
        md = cb.mimeData()
        if md is not None and md.hasUrls():
            for url in md.urls():
                if url.isLocalFile():
                    path = url.toLocalFile()
                    if os.path.isfile(path):
                        self.load_file_from_path(path)
                        return
        img = cb.image()
        if img is not None and not img.isNull():
            self._source_file_path = None
            self._qimage = img.copy()
            pix = QPixmap.fromImage(img)
            self._show_pixmap_preview(pix)
            self._auto_filename('.png')
            self.upload_btn.setEnabled(True)
            self.clear_btn.setEnabled(True)
            self.status.setText(
                f'Gambar clipboard siap ({img.width()}×{img.height()} px). '
                f'Klik "Kirim ke Drive" untuk upload.')
            return
        text = cb.text().strip().strip('"\'')
        if text and os.path.isfile(text):
            self.load_file_from_path(text)
            return
        self.status.setText('Clipboard kosong atau tidak berisi gambar / path file.')

    def _clear_preview(self):
        self._source_file_path = None
        self._qimage = None
        self._preview_pix = None
        self.preview_label.setPixmap(QPixmap())
        self.preview_label.setText(
            'Paste gambar dari clipboard\n'
            'atau\n'
            'kirim file dari tab Folder / pilih lewat tombol "Pilih File..."\n\n'
            '(Mendukung semua format: gambar, PDF, Word, Excel, PPT, kode, zip, teks, dll.)')
        self._auto_filename('.png')
        self.upload_btn.setEnabled(False)
        self.clear_btn.setEnabled(False)
        self.status.setText('Siap. Pilih file atau paste gambar dari clipboard lalu kirim ke Google Drive.')

    def _open_folder_in_browser(self):
        url = self.url_edit.text().strip()
        if not url:
            self.status.setText('Kolom link folder masih kosong.')
            return
        try:
            parse_drive_folder_id(url)
        except ValueError as e:
            self.status.setText(str(e))
            return
        webbrowser.open(url)

    # ---------------- Google Drive auth ----------------

    def _authenticate(self):
        try:
            from google.auth.transport.requests import Request  # type: ignore
            from google.oauth2.credentials import Credentials  # type: ignore
            from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore
            from googleapiclient.discovery import build  # type: ignore
        except ImportError:
            raise RuntimeError(
                'Library Google API belum terinstall.\n\n'
                'Jalankan:\n'
                'pip install google-api-python-client '
                'google-auth-httplib2 google-auth-oauthlib')

        creds_file = None
        for base_dir in get_app_base_dirs():
            candidate = base_dir / 'credentials.json'
            if candidate.exists():
                creds_file = candidate
                break

        persistent_dir = get_persistent_dir()
        token_file = persistent_dir / 'token.json'

        if not creds_file or not creds_file.exists():
            searched_list = "\n".join(f" • {d}" for d in get_app_base_dirs())
            raise FileNotFoundError(
                f'File credentials.json tidak ditemukan.\n\n'
                f'Pencarian telah memeriksa di:\n{searched_list}\n\n'
                'Solusi:\n'
                '1. Letakkan file credentials.json di folder yang sama dengan Lumina.exe, ATAU\n'
                '2. Build ulang dengan menyertakan credentials: --add-data "credentials.json;."')

        creds = None
        if token_file.exists():
            creds = Credentials.from_authorized_user_file(str(token_file), self.SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(str(creds_file), self.SCOPES)
                creds = flow.run_local_server(port=0)
            token_file.write_text(creds.to_json(), encoding='utf-8')

        return build('drive', 'v3', credentials=creds)

    # ---------------- upload ----------------

    def _start_upload(self):
        if self._qimage is None and (not self._source_file_path or not os.path.isfile(self._source_file_path)):
            self.status.setText('Belum ada file atau gambar yang dipilih untuk diupload.')
            return
        url = self.url_edit.text().strip()
        if not url:
            self.status.setText('Kolom link folder masih kosong.')
            return
        try:
            folder_id = parse_drive_folder_id(url)
        except ValueError as e:
            self.status.setText(str(e))
            return

        stem = self.filename_edit.text().strip()
        ext = self.ext_label.text().strip()
        if not stem:
            stem = f'upload_{datetime.datetime.now().strftime("%Y%m%d_%H%M%S")}'
        if ext and not stem.lower().endswith(ext.lower()):
            full_filename = stem + ext
        else:
            full_filename = stem

        self.upload_btn.setEnabled(False)
        self.paste_btn.setEnabled(False)
        self.pick_file_btn.setEnabled(False)
        self.status.setText(f'Mengunggah "{full_filename}" ke Google Drive...')

        qimage = self._qimage.copy() if self._qimage is not None else None
        source_path = self._source_file_path
        threading.Thread(
            target=self._do_upload,
            args=(folder_id, full_filename, source_path, qimage),
            daemon=True,
        ).start()

    def _do_upload(self, folder_id, filename, source_path, qimage):
        try:
            service = self._authenticate()
            from googleapiclient.http import MediaFileUpload  # type: ignore

            temp_to_delete = None
            if source_path and os.path.isfile(source_path):
                upload_file_path = source_path
                mimetype = mimetypes.guess_type(source_path)[0] or 'application/octet-stream'
            elif qimage is not None:
                tmp_path = os.path.join(tempfile.gettempdir(), filename)
                if not qimage.save(tmp_path, 'PNG'):
                    raise RuntimeError('Gagal menyimpan gambar clipboard ke file sementara.')
                upload_file_path = tmp_path
                temp_to_delete = tmp_path
                mimetype = 'image/png'
            else:
                raise ValueError('Tidak ada file atau gambar yang dipilih.')

            file_metadata = {'name': filename, 'parents': [folder_id]}
            media = MediaFileUpload(upload_file_path, mimetype=mimetype, resumable=True)
            uploaded = service.files().create(
                body=file_metadata, media_body=media,
                fields='id,name,webViewLink').execute()

            if temp_to_delete and os.path.exists(temp_to_delete):
                try:
                    os.remove(temp_to_delete)
                except OSError:
                    pass

            file_name = uploaded.get('name', filename)
            file_link = uploaded.get('webViewLink', '')
            ui_call(lambda: self._upload_success(file_name, file_link))
        except Exception as e:
            err = str(e)
            ui_call(lambda: self._upload_error(err))

    def _upload_success(self, file_name, file_link):
        self.upload_btn.setEnabled(True)
        self.paste_btn.setEnabled(True)
        self.pick_file_btn.setEnabled(True)
        now = datetime.datetime.now().strftime('%H:%M:%S')
        self.status.setText(f'Berhasil dikirim ke Drive: {file_name} ({now})')
        self._auto_filename(self.ext_label.text())

    def _upload_error(self, error_msg):
        self.upload_btn.setEnabled(True)
        self.paste_btn.setEnabled(True)
        self.pick_file_btn.setEnabled(True)
        self.status.setText(f'Gagal upload: {error_msg}')
