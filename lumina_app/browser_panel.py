"""Halaman Browser mini (PySide6 + QtWebEngine): multi-tab, URL diingat, sesi tersimpan."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlparse

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QKeySequence, QPalette, QShortcut
from PySide6.QtWebEngineCore import (
    QWebEnginePage, QWebEnginePermission, QWebEngineProfile,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QMessageBox, QTabWidget,
    QVBoxLayout, QWidget,
)
from qfluentwidgets import FluentIcon as FIF, LineEdit, TransparentToolButton

from .constants import BROWSER_HOME_URL, BROWSER_SEARCH_URL
from .utils import get_persistent_dir, get_user_data_dir


# ============================================================
# Helper
# ============================================================

def normalize_browser_url(text: str):
    """Ubah input user menjadi URL http(s), atau URL pencarian Google."""
    text = (text or '').strip()
    if not text:
        return None
    if re.match(r'^https?://', text, re.I):
        return text
    if ' ' not in text and re.match(
            r'^(localhost|[\w-]+(\.[\w-]+)+)(:\d+)?(/.*)?$', text, re.I):
        local = re.match(r'^(localhost|127\.0\.0\.1)(:\d+)?(/.*)?$', text, re.I)
        return ('http://' if local else 'https://') + text
    return BROWSER_SEARCH_URL.format(query=quote(text))


def is_web_url(url: str) -> bool:
    return bool(re.match(r'^https?://', url or '', re.I))


_GOOGLE_AUTH_RE = re.compile(r'(^|\.)accounts\.google\.[a-z.]+$', re.I)


def is_google_auth_url(url: str) -> bool:
    """True untuk halaman login Google (yang memblokir browser tertanam)."""
    try:
        host = QUrl(url).host()
    except Exception:
        return False
    return bool(host and _GOOGLE_AUTH_RE.match(host))


def external_signin_url(url: str, fallback: str = '') -> str:
    """URL login Google yang berguna saat dibuka di browser eksternal.

    Google langsung melempar ke parameter `continue` (mis. google.com) bila
    profil browser sudah punya sesi, sehingga halaman login tidak pernah
    tampil. `prompt=select_account` memaksa halaman pilih akun/login muncul
    lebih dulu, dan `continue` diarahkan ke halaman asal pengguna.
    """
    cont = ''
    try:
        cont = (parse_qs(urlparse(url).query).get('continue') or [''])[0]
    except Exception:
        pass
    if not is_web_url(cont) or is_google_auth_url(cont):
        cont = fallback if (is_web_url(fallback) and not is_google_auth_url(fallback)) else ''
    if not cont:
        cont = 'https://www.google.com/'
    return 'https://accounts.google.com/ServiceLogin?' + urlencode({
        'continue': cont,
        'prompt': 'select_account',
    })


def get_app_browser_profile_dir() -> Path:
    """Folder profil khusus Chrome/Edge mode aplikasi untuk sesi Google persisten."""
    profile_dir = get_user_data_dir() / 'browser_app_profile'
    profile_dir.mkdir(parents=True, exist_ok=True)
    return profile_dir


def find_chromium_browser():
    """Cari executable Chrome atau Edge yang terpasang di sistem.

    Mengembalikan tuple (nama_tampilan, path_exe), atau (None, None) jika tidak ada.
    """
    candidates = [
        ('Google Chrome', [
            shutil.which('chrome'),
            shutil.which('google-chrome'),
            os.path.join(os.environ.get('ProgramFiles', ''), 'Google', 'Chrome', 'Application', 'chrome.exe'),
            os.path.join(os.environ.get('ProgramFiles(x86)', ''), 'Google', 'Chrome', 'Application', 'chrome.exe'),
            os.path.join(os.environ.get('LocalAppData', ''), 'Google', 'Chrome', 'Application', 'chrome.exe'),
        ]),
        ('Microsoft Edge', [
            shutil.which('msedge'),
            os.path.join(os.environ.get('ProgramFiles(x86)', ''), 'Microsoft', 'Edge', 'Application', 'msedge.exe'),
            os.path.join(os.environ.get('ProgramFiles', ''), 'Microsoft', 'Edge', 'Application', 'msedge.exe'),
            os.path.join(os.environ.get('LocalAppData', ''), 'Microsoft', 'Edge', 'Application', 'msedge.exe'),
        ]),
    ]
    for name, paths in candidates:
        for p in paths:
            if p and os.path.isfile(p):
                return name, p
    return None, None


def open_in_app_browser(url: str):
    """Buka URL di jendela aplikasi Chrome/Edge dengan profil persisten Lumina.

    Mengembalikan tuple (mode, info):
    - ('app', nama_browser) bila berhasil dibuka di mode aplikasi.
    - ('system', '') bila Chrome/Edge tidak tersedia dan jatuh ke browser default.
    - ('failed', pesan_error) bila semua metode gagal.
    """
    name, exe = find_chromium_browser()
    if exe:
        try:
            profile_dir = get_app_browser_profile_dir()
            args = [
                exe,
                f'--user-data-dir={profile_dir}',
                f'--app={url}',
                '--no-first-run',
                '--no-default-browser-check',
            ]
            subprocess.Popen(args, close_fds=True)
            return 'app', name
        except Exception:
            pass
    try:
        if QDesktopServices.openUrl(QUrl(url)):
            return 'system', ''
        return 'failed', 'Browser default tidak dapat dibuka.'
    except Exception as e:
        return 'failed', str(e)


def short_title(title: str, limit: int = 28) -> str:
    title = ' '.join((title or '').split())
    return title[:limit - 1] + '…' if len(title) > limit else title


def host_of(url: str) -> str:
    try:
        return QUrl(url).host()
    except Exception:
        return ''


# ============================================================
# Satu tab browser
# ============================================================

class BrowserTab(QWidget):
    """Satu tab: toolbar (kembali/maju/muat ulang/home/alamat) + QWebEngineView."""

    def __init__(self, parent, panel: 'BrowserPanel', url: str = ''):
        super().__init__(parent)
        self.panel = panel
        self._current_url = ''
        self._last_safe_url = ''
        self._handoff_active = False
        self._loading = False
        self._build_ui()
        if url:
            self.navigate(url)

    # ---------------- UI ----------------

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.toolbar = QWidget(self)
        bar = QHBoxLayout(self.toolbar)
        bar.setContentsMargins(6, 4, 6, 4)
        bar.setSpacing(2)

        self.back_btn = TransparentToolButton(FIF.LEFT_ARROW, self.toolbar)
        self.back_btn.setToolTip('Kembali (Alt+←)')
        self.back_btn.clicked.connect(self._go_back)
        bar.addWidget(self.back_btn)

        self.forward_btn = TransparentToolButton(FIF.RIGHT_ARROW, self.toolbar)
        self.forward_btn.setToolTip('Maju (Alt+→)')
        self.forward_btn.clicked.connect(self._go_forward)
        bar.addWidget(self.forward_btn)

        self.reload_btn = TransparentToolButton(FIF.SYNC, self.toolbar)
        self.reload_btn.setToolTip('Muat ulang (F5)')
        self.reload_btn.clicked.connect(self.reload_or_stop)
        bar.addWidget(self.reload_btn)

        self.home_btn = TransparentToolButton(FIF.HOME, self.toolbar)
        self.home_btn.setToolTip('Beranda')
        self.home_btn.clicked.connect(lambda: self.navigate(BROWSER_HOME_URL))
        bar.addWidget(self.home_btn)

        self.url_edit = LineEdit(self.toolbar)
        self.url_edit.setClearButtonEnabled(True)
        self.url_edit.setPlaceholderText('Masukkan alamat website atau kata pencarian...')
        self.url_edit.returnPressed.connect(self._on_address_entered)
        self.url_edit.installEventFilter(self)
        bar.addWidget(self.url_edit, 1)

        self.app_browser_btn = TransparentToolButton(FIF.LINK, self.toolbar)
        self.app_browser_btn.setToolTip(
            'Buka di jendela aplikasi Chrome/Edge (login Google tersimpan)'
        )
        self.app_browser_btn.clicked.connect(self._open_current_in_app_browser)
        bar.addWidget(self.app_browser_btn)

        layout.addWidget(self.toolbar)

        self.view = QWebEngineView(self)
        self.page = QWebEnginePage(self.panel.profile, self.view)
        self.view.setPage(self.page)
        layout.addWidget(self.view, 1)

        self.view.urlChanged.connect(self._on_url_changed)
        self.view.titleChanged.connect(self._on_title_changed)
        self.view.iconChanged.connect(lambda icon: self.panel.set_tab_icon(self, icon))
        self.view.loadStarted.connect(self._on_load_started)
        self.view.loadFinished.connect(self._on_load_finished)
        self.page.newWindowRequested.connect(self._on_new_window)
        self.page.fullScreenRequested.connect(self._on_fullscreen)
        self.page.permissionRequested.connect(self.panel._on_permission_requested)
        self._update_nav_buttons()

    def eventFilter(self, obj, event):
        if obj is self.url_edit and event.type() == QEvent.FocusIn:
            self.url_edit.selectAll()
        return super().eventFilter(obj, event)

    # ---------------- navigasi ----------------

    def current_url(self) -> str:
        return self._current_url

    def navigate(self, url: str):
        target = normalize_browser_url(url)
        if not target or not is_web_url(target):
            return
        self._current_url = target
        self.url_edit.setText(target)
        self.view.setUrl(QUrl(target))
        self.panel.schedule_save()

    def _on_address_entered(self):
        target = normalize_browser_url(self.url_edit.text())
        if target:
            self.navigate(target)
        self.view.setFocus()

    def _on_url_changed(self, qurl):
        url = qurl.toString()
        if is_web_url(url):
            # Google menolak login dari browser tertanam (WebView) ->
            # alihkan ke browser default sistem.
            if is_google_auth_url(url) and not self._handoff_active:
                self._handoff_google(url)
                return
            self._current_url = url
            if not is_google_auth_url(url):
                self._last_safe_url = url
            if not self.url_edit.hasFocus():
                self.url_edit.setText(url)
        self._update_nav_buttons()
        self.panel.schedule_save()

    def _open_current_in_app_browser(self):
        target = self._current_url or normalize_browser_url(self.url_edit.text()) or BROWSER_HOME_URL
        if not is_web_url(target):
            target = BROWSER_HOME_URL
        mode, info = open_in_app_browser(target)
        if mode == 'app':
            return
        if mode == 'system':
            QMessageBox.information(
                self, 'Jendela Aplikasi',
                'Google Chrome atau Microsoft Edge tidak ditemukan di komputer ini, '
                'sehingga halaman dibuka di browser default Windows.')
        else:
            QMessageBox.warning(
                self, 'Gagal Membuka',
                f'Tidak bisa membuka halaman:\n{info}')

    def _handoff_google(self, url: str):
        """Buka halaman login Google di jendela aplikasi Chrome/Edge berprofil khusus."""
        self._handoff_active = True
        try:
            self.view.stop()
            external = external_signin_url(url, self._last_safe_url)
            mode, info = open_in_app_browser(external)
            if mode == 'app':
                QMessageBox.information(
                    self, 'Login Google',
                    f'Google memblokir login dari browser tertanam (WebView) demi keamanan, '
                    f'jadi halaman dibuka di jendela aplikasi {info} dengan profil khusus Lumina.\n\n'
                    'Login dan sesi akun Google akan tersimpan permanen di profil ini.\n'
                    'Gunakan tombol tautan di kanan kolom alamat untuk membuka situs lain '
                    'dengan sesi yang sudah login.')
            elif mode == 'system':
                QMessageBox.information(
                    self, 'Login Google',
                    'Google memblokir login dari browser tertanam (WebView) demi keamanan, '
                    'dan Chrome/Edge tidak ditemukan. Halaman login dibuka di browser default Windows.\n\n'
                    'Selesaikan login di sana lalu kembali ke Lumina.')
            else:
                QMessageBox.warning(
                    self, 'Login Google',
                    'Google memblokir login di browser tertanam dan browser eksternal '
                    'tidak bisa dibuka. Salin URL ini ke browser biasa:\n\n' + external)
            target = self._last_safe_url or BROWSER_HOME_URL
            self._current_url = target
            self.url_edit.setText(target)
            self.view.setUrl(QUrl(target))
        finally:
            self._handoff_active = False

    def _on_title_changed(self, title):
        self.panel.update_tab_label(self, title)
        self.panel.schedule_save()

    def _go_back(self):
        self.view.back()

    def _go_forward(self):
        self.view.forward()

    def reload_or_stop(self):
        if self._loading:
            self.view.stop()
        else:
            self.view.reload()

    def _update_nav_buttons(self):
        try:
            history = self.view.history()
            self.back_btn.setEnabled(history.canGoBack())
            self.forward_btn.setEnabled(history.canGoForward())
        except Exception:
            pass

    # ---------------- status muat ----------------

    def _on_load_started(self):
        self._loading = True
        self.reload_btn.setIcon(FIF.CANCEL)
        self.reload_btn.setToolTip('Hentikan')

    def _on_load_finished(self, ok):
        self._loading = False
        self.reload_btn.setIcon(FIF.SYNC)
        self.reload_btn.setToolTip('Muat ulang (F5)')
        self._update_nav_buttons()

    # ---------------- event halaman ----------------

    def _on_new_window(self, request):
        try:
            url = request.requestedUrl().toString()
        except Exception:
            return
        if is_web_url(url):
            self.panel.add_tab(url)

    def _on_fullscreen(self, request):
        try:
            self.toolbar.setVisible(not request.toggleOn())
            request.accept()
        except Exception:
            try:
                request.reject()
            except Exception:
                pass


# ============================================================
# Halaman Browser
# ============================================================

class BrowserPanel(QWidget):
    """Halaman Browser mini: tab bisa ditambah terus, URL terakhir dipulihkan saat dibuka."""

    STATE_FILE = 'browser_tabs.json'
    PROFILE_NAME = 'lumina-browser'

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self._shortcuts = []
        self.profile = self._create_profile()

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(600)
        self._save_timer.timeout.connect(self.save_now)

        self._build_ui()
        self._install_shortcuts()
        self._restore_tabs()

        try:
            self.app.theme.themeChanged.connect(lambda *_: self._apply_theme())
        except Exception:
            pass

        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.aboutToQuit.connect(self.save_now)

    # ---------------- profil (cookie / login tersimpan) ----------------

    def _create_profile(self) -> QWebEngineProfile:
        profile = QWebEngineProfile(self.PROFILE_NAME, self)
        data_dir = get_user_data_dir() / 'browser_data'
        try:
            (data_dir / 'profile').mkdir(parents=True, exist_ok=True)
            (data_dir / 'cache').mkdir(parents=True, exist_ok=True)
            profile.setPersistentStoragePath(str(data_dir / 'profile'))
            profile.setCachePath(str(data_dir / 'cache'))
        except Exception:
            pass
        try:
            profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.DiskHttpCache)
            profile.setPersistentCookiesPolicy(
                QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        except Exception:
            pass
        try:
            # Hilangkan penanda QtWebEngine agar situs melihat browser Chrome biasa.
            ua = re.sub(r'\s*QtWebEngine/[\d.]+', '', profile.httpUserAgent())
            profile.setHttpUserAgent(ua)
        except Exception:
            pass
        profile.downloadRequested.connect(self._on_download_requested)
        return profile

    # ---------------- UI ----------------

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.tabs = QTabWidget(self)
        self.tabs.setDocumentMode(True)
        self.tabs.setMovable(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setElideMode(Qt.ElideRight)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(lambda *_: self.schedule_save())
        self.tabs.tabBar().tabMoved.connect(lambda *_: self.schedule_save())
        layout.addWidget(self.tabs, 1)

        self.add_btn = TransparentToolButton(FIF.ADD, self.tabs)
        self.add_btn.setToolTip('Tab baru (Ctrl+T)')
        self.add_btn.clicked.connect(lambda: self.add_tab(BROWSER_HOME_URL))
        self.tabs.setCornerWidget(self.add_btn, Qt.TopRightCorner)

        self._apply_theme()

    def _apply_theme(self):
        try:
            tokens = self.app.theme.tokens()
        except Exception:
            return
        try:
            palette = self.tabs.palette()
            palette.setColor(QPalette.Window, QColor(tokens['bg']))
            palette.setColor(QPalette.WindowText, QColor(tokens['text']))
            palette.setColor(QPalette.Base, QColor(tokens['surface']))
            palette.setColor(QPalette.Text, QColor(tokens['text']))
            palette.setColor(QPalette.Button, QColor(tokens['surface_alt']))
            palette.setColor(QPalette.ButtonText, QColor(tokens['text']))
            self.tabs.setPalette(palette)
        except Exception:
            pass
        self.tabs.setStyleSheet(f"""
            QTabWidget::pane {{ border: none; }}
            QTabBar {{ background: transparent; }}
            QTabBar::tab {{
                background: transparent;
                color: {tokens['text_secondary']};
                padding: 6px 12px;
                margin: 2px 2px 0 0;
                border-radius: 6px;
                min-width: 60px;
            }}
            QTabBar::tab:hover {{ background: {tokens['surface_alt']}; }}
            QTabBar::tab:selected {{
                background: {tokens['surface_alt']};
                color: {tokens['text']};
            }}
        """)

    def _install_shortcuts(self):
        def add(sequence, handler):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(handler)
            self._shortcuts.append(shortcut)

        add('Ctrl+T', lambda: self.add_tab(BROWSER_HOME_URL))
        add('Ctrl+W', lambda: self.close_tab(self.tabs.currentIndex()))
        add('Ctrl+L', self._focus_address)
        add('F5', self._reload_current)
        add('Ctrl+R', self._reload_current)
        add('Alt+Left', lambda: self._current_tab() and self._current_tab()._go_back())
        add('Alt+Right', lambda: self._current_tab() and self._current_tab()._go_forward())

    def _focus_address(self):
        tab = self._current_tab()
        if tab is not None:
            tab.url_edit.setFocus()
            tab.url_edit.selectAll()

    def _reload_current(self):
        tab = self._current_tab()
        if tab is not None:
            tab.reload_or_stop()

    def _current_tab(self):
        widget = self.tabs.currentWidget()
        return widget if isinstance(widget, BrowserTab) else None

    # ---------------- kelola tab ----------------

    def add_tab(self, url: str = '', activate: bool = True) -> BrowserTab:
        tab = BrowserTab(self.tabs, self, url)
        title = short_title(tab.view.title()) or host_of(tab.current_url()) or 'Tab baru'
        index = self.tabs.addTab(tab, title)
        self.tabs.setTabToolTip(index, tab.current_url() or title)
        if activate:
            self.tabs.setCurrentIndex(index)
        self.schedule_save()
        return tab

    def close_tab(self, index: int):
        if index < 0:
            return
        widget = self.tabs.widget(index)
        self.tabs.removeTab(index)
        if widget is not None:
            widget.deleteLater()
        if self.tabs.count() == 0:
            self.add_tab(BROWSER_HOME_URL)
        self.schedule_save()

    def update_tab_label(self, tab: BrowserTab, title: str):
        index = self.tabs.indexOf(tab)
        if index < 0:
            return
        text = short_title(title) or host_of(tab.current_url()) or 'Tab baru'
        self.tabs.setTabText(index, text)
        self.tabs.setTabToolTip(index, title or tab.current_url())

    def set_tab_icon(self, tab: BrowserTab, icon):
        index = self.tabs.indexOf(tab)
        if index >= 0 and not icon.isNull():
            self.tabs.setTabIcon(index, icon)

    # ---------------- persistensi URL tab ----------------

    def _state_path(self) -> Path:
        return get_persistent_dir() / self.STATE_FILE

    def _load_state(self) -> dict:
        try:
            path = self._state_path()
            if path.exists():
                data = json.loads(path.read_text(encoding='utf-8'))
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
        return {}

    def _restore_tabs(self):
        data = self._load_state()
        urls = []
        for item in data.get('tabs') or []:
            url = item.get('url') if isinstance(item, dict) else str(item)
            if is_web_url(url):
                urls.append(url)
        if not urls:
            urls = [BROWSER_HOME_URL]
        for url in urls:
            self.add_tab(url, activate=False)
        try:
            active = int(data.get('active', 0))
        except Exception:
            active = 0
        self.tabs.setCurrentIndex(min(max(active, 0), self.tabs.count() - 1))

    def schedule_save(self):
        try:
            self._save_timer.start()
        except Exception:
            pass

    def save_now(self):
        try:
            self._save_timer.stop()
        except Exception:
            pass
        data = {'tabs': [], 'active': self.tabs.currentIndex()}
        for i in range(self.tabs.count()):
            tab = self.tabs.widget(i)
            if not isinstance(tab, BrowserTab):
                continue
            data['tabs'].append({'url': tab.current_url(), 'title': tab.view.title()})
        try:
            self._state_path().write_text(
                json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
        except Exception:
            pass

    # ---------------- unduhan & izin ----------------

    def _on_download_requested(self, item):
        try:
            suggested = item.suggestedFileName() or 'unduhan'
            downloads = Path.home() / 'Downloads'
            start_dir = str(downloads / suggested) if downloads.exists() else suggested
            path, _ = QFileDialog.getSaveFileName(self, 'Simpan file', start_dir)
            if not path:
                item.cancel()
                return
            target = Path(path)
            item.setDownloadDirectory(str(target.parent))
            item.setDownloadFileName(target.name)
            item.accept()
        except Exception:
            try:
                item.cancel()
            except Exception:
                pass

    def _on_permission_requested(self, permission):
        try:
            ptype = permission.permissionType()
            origin = permission.origin().toString()
            allowed = {
                QWebEnginePermission.PermissionType.MediaAudioCapture,
                QWebEnginePermission.PermissionType.MediaVideoCapture,
                QWebEnginePermission.PermissionType.MediaAudioVideoCapture,
                QWebEnginePermission.PermissionType.ClipboardReadWrite,
            }
            if ptype in allowed:
                answer = QMessageBox.question(
                    self, 'Izin Website',
                    f'{origin} meminta izin akses ({ptype.name}).\nIzinkan?',
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
                )
                if answer == QMessageBox.Yes:
                    permission.grant()
                    return
            permission.deny()
        except Exception:
            try:
                permission.deny()
            except Exception:
                pass
