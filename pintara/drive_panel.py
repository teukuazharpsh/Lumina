"""Tab upload file / gambar dari clipboard ke folder Google Drive (OAuth2)."""

import os
import sys
import datetime
import tempfile
import mimetypes
import threading
import webbrowser
from pathlib import Path

import tkinter as tk
from tkinter import ttk, filedialog

from .constants import IMAGE_EXTS_NATIVE, IMAGE_EXTS_PILLOW
from .utils import (
    file_icon,
    get_app_base_dirs,
    get_persistent_dir,
    parse_drive_folder_id,
)


class DriveUploadPanel(ttk.Frame):
    """
    Tab untuk upload file (gambar, dokumen, spreadsheet, presentasi, kode, arsip, dll.)
    maupun gambar langsung dari clipboard ke folder Google Drive.
    Butuh credentials.json dari Google Cloud Console (OAuth2 Desktop App)
    dan pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib.
    Pertama kali pakai, browser akan terbuka untuk login & izinkan akses.
    """

    SCOPES = ['https://www.googleapis.com/auth/drive.file']

    def __init__(self, master, app_root: tk.Tk):
        super().__init__(master)
        self.app_root = app_root
        self._source_file_path = None  # Path file asli jika diupload dari disk
        self._pil_image = None         # PIL Image jika di-paste dari clipboard
        self._photo_ref = None         # tk.PhotoImage untuk preview gambar
        self._credentials_dir = Path(os.path.dirname(os.path.abspath(__file__)))
        self._build_ui()
        # Bind Ctrl+V ke panel ini
        self.bind_all_paste = False

    def _build_ui(self):
        # ---- Row 1: Input link folder ----
        top = ttk.Frame(self)
        top.pack(fill='x', padx=10, pady=(10, 4))

        ttk.Label(top, text='🔗 Link Folder Drive:',
                  font=('Segoe UI', 10)).pack(side='left')
        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(top, textvariable=self.url_var,
                                   font=('Segoe UI', 10))
        self.url_entry.pack(side='left', fill='x', expand=True, padx=6)
        self.url_entry.bind('<FocusIn>', self._autofill_from_clipboard)

        self.open_folder_btn = ttk.Button(
            top, text='📂 Buka Folder', command=self._open_folder_in_browser)
        self.open_folder_btn.pack(side='left', padx=(0, 4))

        # ---- Row 2: Preview area ----
        preview_frame = tk.LabelFrame(
            self, text=' Preview File / Gambar ',
            bg='#f5f5f5', fg='#555',
            font=('Segoe UI', 10), padx=10, pady=10)
        preview_frame.pack(fill='both', expand=True, padx=10, pady=6)

        self.preview_label = tk.Label(
            preview_frame, bg='#e8e8e8',
            text='📋 Paste gambar dari clipboard\n'
                 'ATAU\n'
                 '📤 Kirim file apa saja dari tab Folder / pilih via tombol "Pilih File..."\n\n'
                 '(Mendukung semua format: Gambar, PDF, Word, Excel, PPT, Kode, Zip, Teks, dll.)',
            fg='#666', font=('Segoe UI', 11),
            justify='center', wraplength=450,
            relief='groove', bd=2)
        self.preview_label.pack(fill='both', expand=True)

        # ---- Row 3: Nama file & ekstensi ----
        name_row = ttk.Frame(self)
        name_row.pack(fill='x', padx=10, pady=(4, 2))

        ttk.Label(name_row, text='📝 Nama file:',
                  font=('Segoe UI', 10)).pack(side='left')
        self.filename_var = tk.StringVar()
        self.ext_var = tk.StringVar(value='.png')
        self._auto_filename()  # generate nama default

        self.filename_entry = ttk.Entry(name_row, textvariable=self.filename_var,
                                         font=('Segoe UI', 10), width=35)
        self.filename_entry.pack(side='left', padx=(6, 2))

        self.ext_label = ttk.Label(name_row, textvariable=self.ext_var, foreground='#555',
                                   font=('Segoe UI', 10, 'bold'))
        self.ext_label.pack(side='left', padx=(0, 6))

        # ---- Row 4: Tombol aksi ----
        btn_row = ttk.Frame(self)
        btn_row.pack(fill='x', padx=10, pady=6)

        self.paste_btn = ttk.Button(
            btn_row, text='📋 Paste dari Clipboard', command=self._paste_image)
        self.paste_btn.pack(side='left', padx=(0, 8))

        self.pick_file_btn = ttk.Button(
            btn_row, text='📁 Pilih File...', command=self._pick_file)
        self.pick_file_btn.pack(side='left', padx=(0, 8))

        self.upload_btn = ttk.Button(
            btn_row, text='📤 Kirim ke Drive', command=self._start_upload,
            state='disabled')
        self.upload_btn.pack(side='left', padx=(0, 8))

        self.clear_btn = ttk.Button(
            btn_row, text='🗑️ Hapus / Batal', command=self._clear_preview,
            state='disabled')
        self.clear_btn.pack(side='left')

        # ---- Row 5: Status bar ----
        self.status = ttk.Label(
            self, text='Siap. Pilih file atau paste gambar dari clipboard lalu kirim ke Google Drive.',
            foreground='#888', font=('Segoe UI', 10))
        self.status.pack(fill='x', padx=10, pady=(2, 10))

        # Bind Ctrl+V ke window saat tab ini aktif
        self.app_root.bind('<Control-v>', self._on_ctrl_v)
        self.app_root.bind('<Control-V>', self._on_ctrl_v)

    # ---- auto-fill link dari clipboard ----

    def _autofill_from_clipboard(self, event):
        if self.url_var.get().strip():
            return
        try:
            clip = self.app_root.clipboard_get().strip()
        except tk.TclError:
            return
        if 'drive.google.com' in clip and '/folders/' in clip:
            self.url_var.set(clip)

    # ---- generate nama file otomatis ----

    def _auto_filename(self, ext='.png'):
        now = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        self.filename_var.set(f'upload_{now}')
        self.ext_var.set(ext)

    # ---- paste gambar / file dari clipboard ----

    def _on_ctrl_v(self, event):
        """Handle Ctrl+V global — hanya proses kalau tab upload aktif."""
        try:
            notebook = self.master
            if isinstance(notebook, ttk.Notebook):
                current = notebook.nametowidget(notebook.select())
                if current is not self:
                    return  # tab lain yang aktif, abaikan
        except Exception:
            return
        self._paste_image()

    def _pick_file(self):
        """Pilih file apa saja dari dialog file explorer."""
        file_path = filedialog.askopenfilename(
            title='Pilih File untuk Diupload ke Drive',
            filetypes=[
                ('Semua File', '*.*'),
                ('File Gambar', '*.png;*.jpg;*.jpeg;*.gif;*.bmp;*.webp;*.ico'),
                ('Dokumen', '*.pdf;*.docx;*.doc;*.xlsx;*.xls;*.pptx;*.ppt;*.txt;*.csv'),
                ('Kode & Skrip', '*.py;*.c;*.cpp;*.h;*.hpp;*.ino;*.js;*.html;*.css;*.json;*.md'),
                ('Arsip / Zip', '*.zip;*.rar;*.7z;*.tar;*.gz'),
            ]
        )
        if file_path:
            self.load_file_from_path(file_path)

    def load_file_from_path(self, path: str):
        """Memuat file (gambar atau tipe file apa saja) dari path file langsung dan menampilkan preview."""
        p = Path(path)
        if not p.exists() or not p.is_file():
            self.status.configure(
                text=f'⚠️ File tidak ditemukan: {path}',
                foreground='#c0392b')
            return

        self._source_file_path = str(p.resolve())
        ext = p.suffix.lower()
        name = p.name
        stem = p.stem
        self.filename_var.set(stem)
        self.ext_var.set(ext if ext else '')

        try:
            size_bytes = os.path.getsize(str(p))
            size_str = self._fmt_size(size_bytes)
        except OSError:
            size_bytes = 0
            size_str = 'Ukuran tidak diketahui'

        # Cek apakah tipe file adalah gambar yang bisa di-preview secara visual
        is_image_ext = ext in (IMAGE_EXTS_NATIVE | IMAGE_EXTS_PILLOW)
        previewed_as_image = False

        if is_image_ext:
            try:
                from PIL import Image, ImageTk
                img = Image.open(str(p))
                self._pil_image = img.copy()
                ow, oh = img.size
                img.thumbnail((500, 400), Image.LANCZOS)
                photo = ImageTk.PhotoImage(img)
                self._photo_ref = photo
                self.preview_label.configure(
                    image=photo, text='',
                    bg='#e8e8e8', relief='groove')
                previewed_as_image = True
                self.status.configure(
                    text=f'✅ Gambar siap: {name} ({ow}×{oh} px, {size_str}). Klik "📤 Kirim ke Drive" untuk upload.',
                    foreground='#2e7d32')
            except Exception:
                previewed_as_image = False

        if not previewed_as_image:
            self._pil_image = None
            self._photo_ref = None
            icon = file_icon(name)
            self.preview_label.configure(
                image='',
                text=f'{icon}\n\n'
                     f'📄 File Siap Diunggah:\n'
                     f'"{name}"\n\n'
                     f'📊 Ukuran: {size_str}\n'
                     f'📂 Ekstensi: {ext.upper() if ext else "Tanpa Ekstensi"}\n\n'
                     f'📍 Lokasi: {p}',
                bg='#e8e8e8', relief='groove', font=('Segoe UI', 11), fg='#333')
            self.status.configure(
                text=f'✅ File siap: {name} ({size_str}). Klik "📤 Kirim ke Drive" untuk upload.',
                foreground='#2e7d32')

        self.upload_btn.configure(state='normal')
        self.clear_btn.configure(state='normal')

    def _paste_image(self):
        """Ambil gambar dari clipboard atau tangkap path file jika teks clipboard adalah path."""
        # 1. Cek apakah ada gambar di clipboard (misal hasil Snipping Tool / Copy Image)
        img = None
        try:
            from PIL import Image, ImageTk, ImageGrab  # type: ignore
            img = ImageGrab.grabclipboard()
        except Exception:
            pass

        # 2. Jika clipboard berisi list path dari Windows Explorer
        if isinstance(img, list):
            if img and os.path.isfile(img[0]):
                self.load_file_from_path(img[0])
                return

        # 3. Jika clipboard berisi teks yang merupakan path file di disk
        if img is None:
            try:
                clip_text = self.app_root.clipboard_get().strip().strip('"\'')
                if os.path.isfile(clip_text):
                    self.load_file_from_path(clip_text)
                    return
            except Exception:
                pass

        # 4. Jika clipboard berisi PIL Image langsung
        if img is not None:
            try:
                from PIL import Image, ImageTk
                self._source_file_path = None
                self._pil_image = img.copy()
                ow, oh = img.size
                img.thumbnail((500, 400), Image.LANCZOS)
                photo = ImageTk.PhotoImage(img)
                self._photo_ref = photo
                self.preview_label.configure(
                    image=photo, text='',
                    bg='#e8e8e8', relief='groove')

                self._auto_filename(ext='.png')
                self.upload_btn.configure(state='normal')
                self.clear_btn.configure(state='normal')
                self.status.configure(
                    text=f'✅ Gambar clipboard siap ({ow}×{oh} px). Klik "📤 Kirim ke Drive" untuk upload.',
                    foreground='#2e7d32')
                return
            except Exception as e:
                self.status.configure(
                    text=f'⚠️ Gagal memproses gambar clipboard: {e}',
                    foreground='#c0392b')
                return

        self.status.configure(
            text='⚠️ Clipboard kosong atau tidak berisi gambar / path file.',
            foreground='#c0392b')

    # ---- clear preview ----

    def _clear_preview(self):
        self._source_file_path = None
        self._pil_image = None
        self._photo_ref = None
        self.preview_label.configure(
            image='', text='📋 Paste gambar dari clipboard\n'
                           'ATAU\n'
                           '📤 Kirim file apa saja dari tab Folder / pilih via tombol "Pilih File..."\n\n'
                           '(Mendukung semua format: Gambar, PDF, Word, Excel, PPT, Kode, Zip, Teks, dll.)',
            fg='#666')
        self._auto_filename(ext='.png')
        self.upload_btn.configure(state='disabled')
        self.clear_btn.configure(state='disabled')
        self.status.configure(
            text='Siap. Pilih file atau paste gambar dari clipboard lalu kirim ke Google Drive.',
            foreground='#888')

    # ---- buka folder di browser ----

    def _open_folder_in_browser(self):
        url = self.url_var.get().strip()
        if not url:
            self.status.configure(
                text='⚠️ Kolom link folder masih kosong.',
                foreground='#c0392b')
            return
        try:
            parse_drive_folder_id(url)  # validasi
        except ValueError as e:
            self.status.configure(text=f'⚠️ {e}', foreground='#c0392b')
            return
        webbrowser.open(url)

    # ---- autentikasi Google Drive ----

    def _authenticate(self):
        """
        Handle OAuth2 authentication. Return Google Drive service object.
        Mendukung pencarian credentials.json di folder bundle, sebelah .exe, atau sebelah .py.
        """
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

        # Cari credentials.json di semua kemungkinan direktori
        creds_file = None
        for base_dir in get_app_base_dirs():
            candidate = base_dir / 'credentials.json'
            if candidate.exists():
                creds_file = candidate
                break

        # Tentukan lokasi token.json agar tersimpan persisten (sebelah .exe atau folder root proyek)
        persistent_dir = get_persistent_dir()
        token_file = persistent_dir / 'token.json'

        if not creds_file or not creds_file.exists():
            searched_list = "\n".join(f" • {d}" for d in get_app_base_dirs())
            raise FileNotFoundError(
                f'File credentials.json tidak ditemukan.\n\n'
                f'Pencarian telah memeriksa di:\n{searched_list}\n\n'
                'Solusi:\n'
                '1. Letakkan file credentials.json di folder yang sama dengan Pintara.exe, ATAU\n'
                '2. Build ulang dengan menyertakan credentials: --add-data "credentials.json;."')

        creds = None
        if token_file.exists():
            creds = Credentials.from_authorized_user_file(str(token_file), self.SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(creds_file), self.SCOPES)
                creds = flow.run_local_server(port=0)
            # Simpan token untuk penggunaan berikutnya
            token_file.write_text(creds.to_json(), encoding='utf-8')

        service = build('drive', 'v3', credentials=creds)
        return service

    # ---- upload ke Google Drive ----

    def _start_upload(self):
        """Validasi input lalu jalankan upload di background thread."""
        if self._pil_image is None and (not self._source_file_path or not os.path.isfile(self._source_file_path)):
            self.status.configure(
                text='⚠️ Belum ada file atau gambar yang dipilih untuk diupload.',
                foreground='#c0392b')
            return

        url = self.url_var.get().strip()
        if not url:
            self.status.configure(
                text='⚠️ Kolom link folder masih kosong.',
                foreground='#c0392b')
            return

        try:
            folder_id = parse_drive_folder_id(url)
        except ValueError as e:
            self.status.configure(text=f'⚠️ {e}', foreground='#c0392b')
            return

        stem = self.filename_var.get().strip()
        ext = self.ext_var.get().strip()

        if not stem:
            stem = f'upload_{datetime.datetime.now().strftime("%Y%m%d_%H%M%S")}'

        # Gabungkan stem + ext tanpa duplikasi
        if ext and not stem.lower().endswith(ext.lower()):
            full_filename = stem + ext
        else:
            full_filename = stem

        # Disable tombol selama upload
        self.upload_btn.configure(state='disabled')
        self.paste_btn.configure(state='disabled')
        self.pick_file_btn.configure(state='disabled')
        self.status.configure(
            text=f'⏳ Mengunggah "{full_filename}" ke Google Drive...',
            foreground='#1565c0')
        self.update_idletasks()

        # Jalankan upload di thread terpisah supaya UI tidak freeze
        thread = threading.Thread(
            target=self._do_upload,
            args=(folder_id, full_filename, self._source_file_path),
            daemon=True)
        thread.start()

    def _do_upload(self, folder_id, filename, source_path):
        """Upload yang berjalan di background thread."""
        try:
            service = self._authenticate()

            from googleapiclient.http import MediaFileUpload  # type: ignore

            temp_to_delete = None

            if source_path and os.path.isfile(source_path):
                upload_file_path = source_path
                mimetype = mimetypes.guess_type(source_path)[0] or 'application/octet-stream'
            elif self._pil_image is not None:
                tmp_path = os.path.join(tempfile.gettempdir(), filename)
                self._pil_image.save(tmp_path, 'PNG')
                upload_file_path = tmp_path
                temp_to_delete = tmp_path
                mimetype = 'image/png'
            else:
                raise ValueError('Tidak ada file atau gambar yang dipilih.')

            # Upload ke Google Drive
            file_metadata = {
                'name': filename,
                'parents': [folder_id],
            }
            media = MediaFileUpload(upload_file_path, mimetype=mimetype,
                                    resumable=True)
            uploaded = service.files().create(
                body=file_metadata, media_body=media,
                fields='id,name,webViewLink').execute()

            # Hapus file temp jika dibuat saat upload gambar clipboard
            if temp_to_delete and os.path.exists(temp_to_delete):
                try:
                    os.remove(temp_to_delete)
                except OSError:
                    pass

            # Update UI dari main thread
            file_name = uploaded.get('name', filename)
            file_link = uploaded.get('webViewLink', '')
            self.app_root.after(0, self._upload_success, file_name, file_link)

        except Exception as e:
            self.app_root.after(0, self._upload_error, str(e))

    def _upload_success(self, file_name, file_link):
        """Callback sukses upload — dipanggil di main thread."""
        self.upload_btn.configure(state='normal')
        self.paste_btn.configure(state='normal')
        self.pick_file_btn.configure(state='normal')
        now = datetime.datetime.now().strftime('%H:%M:%S')
        self.status.configure(
            text=f'✅ Berhasil dikirim ke Drive: {file_name} ({now})',
            foreground='#2e7d32')
        # Auto-generate nama baru untuk upload berikutnya
        self._auto_filename(ext=self.ext_var.get())

    def _upload_error(self, error_msg):
        """Callback gagal upload — dipanggil di main thread."""
        self.upload_btn.configure(state='normal')
        self.paste_btn.configure(state='normal')
        self.pick_file_btn.configure(state='normal')
        self.status.configure(
            text=f'❌ Gagal upload: {error_msg}',
            foreground='#c0392b')

    @staticmethod
    def _fmt_size(size):
        if size < 1024:
            return f'{size} B'
        if size < 1024 * 1024:
            return f'{size / 1024:.1f} KB'
        return f'{size / (1024 * 1024):.1f} MB'
