"""Halaman Berita RSS (PySide6 + Fluent Widgets) dengan Reader Mode & terjemahan."""

import os
import sys
import ssl
import html
import json
import hashlib
import tempfile
import datetime
import threading
import webbrowser
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QImage, QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTableWidgetItem,
    QAbstractItemView, QMessageBox, QHeaderView, QTabWidget, QDialog,
    QTextBrowser, QApplication,
)
from qfluentwidgets import (
    PushButton, PrimaryPushButton, LineEdit, SearchLineEdit, BodyLabel,
    StrongBodyLabel, CaptionLabel, SimpleCardWidget, TableWidget,
    RoundMenu, Action, FluentIcon as FIF,
)

from .constants import DEFAULT_NEWS_FEEDS
from .news_utils import (
    normalize_rss_url,
    translate_to_indonesian,
    find_rss_element,
    parse_rss_date,
    clean_html_text,
    extract_rss_image,
)
from .utils import get_persistent_dir
from .qt_utils import ui_call


class NewsFeedView(QWidget):
    """Satu sub-tab RSS Feed dengan Reader Mode & preview artikel."""

    def __init__(self, parent, app, title: str, feed_url: str):
        super().__init__(parent)
        self.app = app
        self.title_name = title
        self.feed_url = normalize_rss_url(feed_url)
        self.articles = []
        self.filtered_articles = []
        self.is_loading = False
        self.is_translated = False
        self._loaded_once = False
        self._image_cache = {}     # url -> local temp file path
        self._image_pending = set()

        self._build_ui()
        try:
            self.app.theme.themeChanged.connect(self._on_theme_changed)
        except Exception:
            pass

    def ensure_loaded(self):
        if not self._loaded_once:
            self.load_feed()

    # ---------------- UI ----------------

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)
        self.refresh_btn = PushButton(FIF.SYNC, 'Segarkan', self)
        self.refresh_btn.clicked.connect(self.load_feed)
        top_bar.addWidget(self.refresh_btn)

        self.search_edit = SearchLineEdit(self)
        self.search_edit.setPlaceholderText('Cari berita...')
        self.search_edit.setFixedWidth(240)
        self.search_edit.textChanged.connect(self._on_search_change)
        top_bar.addWidget(self.search_edit)
        top_bar.addStretch(1)
        self.status_lbl = CaptionLabel('Menyiapkan feed...', self)
        top_bar.addWidget(self.status_lbl)
        layout.addLayout(top_bar)

        splitter = QSplitter(Qt.Horizontal, self)
        splitter.setChildrenCollapsible(False)

        # Kiri: daftar berita
        self.table = TableWidget(splitter)
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels(['Waktu', 'Sumber', 'Judul Berita'])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.cellDoubleClicked.connect(lambda r, c: self.open_in_browser())
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)

        # Kanan: reader
        right = SimpleCardWidget(splitter)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(12, 10, 12, 12)
        right_layout.setSpacing(6)

        nav_bar = QHBoxLayout()
        nav_bar.setSpacing(6)
        self.url_edit = LineEdit(right)
        self.url_edit.setPlaceholderText('Link berita...')
        self.url_edit.returnPressed.connect(self.open_in_browser)
        nav_bar.addWidget(self.url_edit, 1)
        self.translate_btn = PushButton('Terjemahkan', right)
        self.translate_btn.setEnabled(False)
        self.translate_btn.clicked.connect(self._toggle_translate)
        nav_bar.addWidget(self.translate_btn)
        self.copy_url_btn = PushButton(FIF.COPY, 'Salin Link', right)
        self.copy_url_btn.setEnabled(False)
        self.copy_url_btn.clicked.connect(self.copy_link)
        nav_bar.addWidget(self.copy_url_btn)
        self.ext_browser_btn = PushButton(FIF.GLOBE, 'Buka di Browser', right)
        self.ext_browser_btn.setEnabled(False)
        self.ext_browser_btn.clicked.connect(self.open_in_browser)
        nav_bar.addWidget(self.ext_browser_btn)
        right_layout.addLayout(nav_bar)

        self.browser = QTextBrowser(right)
        self.browser.setOpenExternalLinks(True)
        self.browser.setStyleSheet('QTextBrowser { border: none; background: transparent; }')
        right_layout.addWidget(self.browser, 1)

        splitter.addWidget(self.table)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([420, 640])
        layout.addWidget(splitter, 1)

        self._render_placeholder()

    # ---------------- tempat / tema ----------------

    def _on_theme_changed(self, *_):
        art = self._selected_article()
        if art:
            self._render_article_card(art)
        else:
            self._render_placeholder()

    def _render_placeholder(self):
        h = self.app.theme.tokens()['html']
        self.browser.setHtml(f"""
        <html><body style="background-color:{h['body_bg']}; color:{h['text']};
        font-family:'Segoe UI'; margin:0; padding:14px;">
        <table width="100%" cellspacing="0" cellpadding="20" bgcolor="{h['card_bg']}">
        <tr><td align="center">
        <p style="color:{h['badge_fg']}; font-weight:bold;">Pembaca Berita</p>
        <h2 style="color:{h['text']};">Pilih Berita untuk Membaca Preview</h2>
        <p style="color:{h['muted']};">Klik salah satu judul berita pada daftar di sebelah kiri
        untuk melihat ringkasan dan detail artikel.</p>
        </td></tr></table></body></html>
        """)

    # ---------------- ambil feed ----------------

    def load_feed(self):
        if self.is_loading:
            return
        self.is_loading = True
        self._loaded_once = True
        self.refresh_btn.setEnabled(False)
        self.status_lbl.setText('Mengunduh berita...')
        threading.Thread(target=self._fetch_feed_thread, daemon=True).start()

    def _fetch_feed_thread(self):
        items_result = []
        error_msg = None
        try:
            ua = ('windows:com.lumina.newsreader:v1.0 (by /u/lumina_app)'
                  if 'reddit.com' in self.feed_url else
                  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                  '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
            req = urllib.request.Request(
                self.feed_url,
                headers={
                    'User-Agent': ua,
                    'Accept': 'application/rss+xml, application/atom+xml, application/xml, text/xml, */*',
                })
            try:
                ctx = ssl._create_unverified_context()
            except Exception:
                ctx = None
            with urllib.request.urlopen(req, timeout=12, context=ctx) as response:
                content = response.read()
            root = ET.fromstring(content)
            raw_items = root.findall('.//item')
            if not raw_items:
                raw_items = root.findall('.//{http://www.w3.org/2005/Atom}entry')

            for it in raw_items:
                title_elem = find_rss_element(it, ['title', '{http://www.w3.org/2005/Atom}title'])
                title_text = clean_html_text(title_elem.text if title_elem is not None and title_elem.text else '')
                link_elem = find_rss_element(it, ['link', '{http://www.w3.org/2005/Atom}link'])
                if link_elem is not None:
                    link_text = link_elem.text or link_elem.attrib.get('href', '')
                else:
                    link_text = ''
                date_elem = find_rss_element(it, [
                    'pubDate', 'pubdate', 'dc:date',
                    '{http://purl.org/dc/elements/1.1/}date',
                    '{http://www.w3.org/2005/Atom}updated',
                    '{http://www.w3.org/2005/Atom}published',
                ])
                date_text = date_elem.text.strip() if date_elem is not None and date_elem.text else ''
                formatted_date = parse_rss_date(date_text)

                source_elem = find_rss_element(it, ['source', '{http://www.w3.org/2005/Atom}source'])
                if source_elem is not None and source_elem.text:
                    source_name = source_elem.text.strip()
                elif 'antaranews.com' in self.feed_url:
                    source_name = 'Antara News'
                elif 'cnnindonesia.com' in self.feed_url:
                    source_name = 'CNN Indonesia'
                elif 'cnbcindonesia.com' in self.feed_url:
                    source_name = 'CNBC Indonesia'
                elif 'detik.com' in self.feed_url:
                    source_name = 'Detik.com'
                elif 'kompas.com' in self.feed_url:
                    source_name = 'Kompas.com'
                elif 'tempo.co' in self.feed_url:
                    source_name = 'Tempo'
                elif ' - ' in title_text:
                    source_name = title_text.rsplit(' - ', 1)[1].strip()
                else:
                    source_name = 'Berita'

                desc_elem = find_rss_element(it, [
                    'description',
                    '{http://purl.org/rss/1.0/modules/content/}encoded',
                    '{http://www.w3.org/2005/Atom}summary',
                    '{http://www.w3.org/2005/Atom}content',
                ])
                raw_desc = desc_elem.text if desc_elem is not None and desc_elem.text else ''
                clean_desc = clean_html_text(raw_desc)
                image_url = extract_rss_image(it, raw_desc)

                if title_text:
                    items_result.append({
                        'title': title_text,
                        'link': link_text.strip(),
                        'date_raw': date_text,
                        'date_fmt': formatted_date,
                        'source': source_name,
                        'description': clean_desc,
                        'image': image_url,
                    })
        except Exception as e:
            error_msg = str(e)
        ui_call(lambda: self._on_feed_loaded(items_result, error_msg))

    def _on_feed_loaded(self, items, error_msg):
        self.is_loading = False
        self.refresh_btn.setEnabled(True)
        if error_msg:
            self.status_lbl.setText(f'Gagal: {error_msg}')
            QMessageBox.warning(self, 'Gagal Memuat RSS',
                                f'Tidak dapat memuat feed:\n{self.feed_url}\n\nError: {error_msg}')
            return
        self.articles = items
        self.filtered_articles = list(items)
        now_str = datetime.datetime.now().strftime('%H:%M')
        self.status_lbl.setText(f'{len(items)} berita · Diperbarui {now_str}')
        self._populate_table()

    # ---------------- daftar & filter ----------------

    def _on_search_change(self, text):
        query = (text or '').lower().strip()
        if not query:
            self.filtered_articles = list(self.articles)
        else:
            self.filtered_articles = [
                a for a in self.articles
                if query in a['title'].lower()
                or query in a['source'].lower()
                or query in a['description'].lower()
            ]
        self._populate_table()

    def _populate_table(self):
        self.table.setRowCount(0)
        if not self.filtered_articles:
            self._reset_preview()
            return
        self.table.setRowCount(len(self.filtered_articles))
        for r, art in enumerate(self.filtered_articles):
            self.table.setItem(r, 0, QTableWidgetItem(art['date_fmt']))
            self.table.setItem(r, 1, QTableWidgetItem(art['source']))
            self.table.setItem(r, 2, QTableWidgetItem(art['title']))
        self.table.selectRow(0)
        self._on_selection_changed()

    def _selected_article(self):
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return None
        idx = rows[0].row()
        if 0 <= idx < len(self.filtered_articles):
            return self.filtered_articles[idx]
        return None

    def _on_selection_changed(self):
        art = self._selected_article()
        if not art:
            return
        link = art.get('link', '')
        self.url_edit.setText(link)
        self.is_translated = False
        self.ext_browser_btn.setEnabled(bool(link))
        self.copy_url_btn.setEnabled(bool(link))
        self.translate_btn.setEnabled(True)
        self._render_article_card(art)

    def _reset_preview(self):
        self.url_edit.clear()
        self.is_translated = False
        self.ext_browser_btn.setEnabled(False)
        self.copy_url_btn.setEnabled(False)
        self.translate_btn.setEnabled(False)
        self.translate_btn.setText('Terjemahkan')
        self._render_placeholder()

    # ---------------- terjemahan ----------------

    def _toggle_translate(self):
        art = self._selected_article()
        if not art:
            return
        if self.is_translated:
            self.is_translated = False
            self._render_article_card(art)
        elif art.get('title_id') and art.get('desc_id') is not None:
            self.is_translated = True
            self._render_article_card(art)
        else:
            self.translate_btn.setText('Menerjemahkan...')
            self.translate_btn.setEnabled(False)
            self.status_lbl.setText('Menerjemahkan ke Bahasa Indonesia...')
            threading.Thread(target=self._async_translate_thread, args=(art,), daemon=True).start()

    def _async_translate_thread(self, art):
        title_id = translate_to_indonesian(art.get('title', ''))
        desc_id = translate_to_indonesian(art.get('description', ''))
        art['title_id'] = title_id
        art['desc_id'] = desc_id
        ui_call(lambda: self._on_translate_ready(art))

    def _on_translate_ready(self, art):
        self.is_translated = True
        self.status_lbl.setText('Selesai diterjemahkan.')
        self._render_article_card(art)

    # ---------------- render artikel ----------------

    def _fetch_image_async(self, url):
        if not url or url in self._image_cache or url in self._image_pending:
            return
        self._image_pending.add(url)

        def worker():
            path = None
            try:
                req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
                try:
                    ctx = ssl._create_unverified_context()
                except Exception:
                    ctx = None
                with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
                    data = resp.read()
                img = QImage.fromData(data)
                if not img.isNull():
                    digest = hashlib.md5(url.encode('utf-8')).hexdigest()
                    path = os.path.join(tempfile.gettempdir(), f'lumina_news_{digest}.png')
                    img.save(path, 'PNG')
            except Exception:
                path = None
            ui_call(lambda: self._on_image_ready(url, path))

        threading.Thread(target=worker, daemon=True).start()

    def _on_image_ready(self, url, path):
        self._image_pending.discard(url)
        if path:
            self._image_cache[url] = path
            art = self._selected_article()
            if art and art.get('image') == url:
                self._render_article_card(art)

    def _render_article_card(self, art: dict):
        if not art:
            return
        t = self.app.theme.tokens()
        h = t['html']
        if self.is_translated:
            raw_title = art.get('title_id') or art.get('title', 'Tanpa Judul')
            raw_desc = art.get('desc_id') or art.get('description', '')
            trans_mark = f' &nbsp;·&nbsp; <span style="color:{h["badge_success_fg"]};">Terjemahan Indonesia</span>'
            self.translate_btn.setText('Teks Asli')
        else:
            raw_title = art.get('title', 'Tanpa Judul')
            raw_desc = art.get('description', '')
            trans_mark = ''
            self.translate_btn.setText('Terjemahkan')
        self.translate_btn.setEnabled(True)

        title = html.escape(raw_title)
        source = html.escape(art.get('source', 'Berita'))
        date_fmt = html.escape(art.get('date_fmt', ''))
        desc = html.escape(raw_desc).replace('\n', '<br>')
        link = html.escape(art.get('link', '#'))
        img_url = (art.get('image') or '').strip()

        img_html = ''
        if img_url:
            if img_url in self._image_cache:
                file_url = QUrl.fromLocalFile(self._image_cache[img_url]).toString()
                img_html = (f'<p align="center"><img src="{html.escape(file_url)}" width="620" /></p>')
            else:
                self._fetch_image_async(img_url)

        summary_text = desc if desc else 'Klik tombol di bawah untuk membaca artikel selengkapnya di situs web resmi.'
        html_code = f"""
        <html><head><meta charset="utf-8"></head>
        <body style="background-color:{h['body_bg']}; color:{h['text']};
        font-family:'Segoe UI'; margin:0; padding:12px;">
        <table width="100%" cellspacing="0" cellpadding="16" bgcolor="{h['card_bg']}">
        <tr><td>
          <p style="color:{h['muted']}; font-size:9pt;">{source} &nbsp;·&nbsp; {date_fmt}{trans_mark}</p>
          <h2 style="color:{h['text']};">{title}</h2>
          {img_html}
          <p style="color:{h['muted']}; font-size:10pt; line-height:150%;">{summary_text}</p>
          <p><a href="{link}" style="color:{t['accent']}; font-weight:bold;">Buka Berita di Browser</a></p>
        </td></tr></table>
        </body></html>
        """
        self.browser.setHtml(html_code)

    # ---------------- aksi ----------------

    def _show_context_menu(self, pos):
        index = self.table.indexAt(pos)
        if not index.isValid():
            return
        self.table.selectRow(index.row())
        menu = RoundMenu(parent=self)
        menu.addAction(Action(FIF.GLOBE, 'Buka Berita di Browser',
                              triggered=lambda checked=False: self.open_in_browser()))
        menu.addAction(Action(FIF.COPY, 'Salin Link Berita',
                              triggered=lambda checked=False: self.copy_link()))
        menu.addAction(Action(FIF.COPY, 'Salin Judul Berita',
                              triggered=lambda checked=False: self.copy_title()))
        menu.addSeparator()
        menu.addAction(Action(FIF.SYNC, 'Segarkan Feed Ini',
                              triggered=lambda checked=False: self.load_feed()))
        try:
            menu.exec(self.table.viewport().mapToGlobal(pos))
        except Exception:
            pass

    def open_in_browser(self):
        art = self._selected_article()
        link = art.get('link') if art else self.url_edit.text().strip()
        if link:
            QDesktopServices.openUrl(QUrl(link))

    def copy_link(self):
        art = self._selected_article()
        link = art.get('link') if art else self.url_edit.text().strip()
        if link:
            QApplication.clipboard().setText(link)
            self.status_lbl.setText('Link berita disalin ke clipboard.')

    def copy_title(self):
        art = self._selected_article()
        if art and art.get('title'):
            QApplication.clipboard().setText(art['title'])
            self.status_lbl.setText('Judul berita disalin.')


class NewsPanel(QWidget):
    """Halaman Berita: sub-tab RSS dengan penyimpanan otomatis."""

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self._build_ui()

    def _get_config_path(self) -> Path:
        return get_persistent_dir() / 'news_feeds.json'

    def _load_saved_feeds(self) -> list:
        cfg_file = self._get_config_path()
        if cfg_file.exists():
            try:
                with open(cfg_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    if isinstance(data, list) and len(data) > 0:
                        return data
            except Exception:
                pass
        if hasattr(sys, '_MEIPASS'):
            bundled_cfg = Path(sys._MEIPASS) / 'news_feeds.json'
            if bundled_cfg.exists():
                try:
                    with open(bundled_cfg, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                        if isinstance(data, list) and len(data) > 0:
                            return data
                except Exception:
                    pass
        return list(DEFAULT_NEWS_FEEDS)

    def _save_current_feeds(self):
        feeds = []
        for i in range(self.tabs.count()):
            widget = self.tabs.widget(i)
            if isinstance(widget, NewsFeedView):
                feeds.append({'title': widget.title_name, 'url': widget.feed_url})
        if not feeds:
            return
        try:
            with open(self._get_config_path(), 'w', encoding='utf-8') as f:
                json.dump(feeds, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f'Gagal menyimpan feed RSS: {e}')

    # ---------------- UI ----------------

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title_box.addWidget(StrongBodyLabel('Pemantau Berita & Feed RSS', self))
        title_box.addWidget(CaptionLabel(
            'Daftar feed RSS tersimpan otomatis dan dimuat kembali saat aplikasi dibuka.', self))
        header.addLayout(title_box, 1)

        btn_box = QHBoxLayout()
        btn_box.setSpacing(6)
        b_add = PrimaryPushButton(FIF.ADD, 'Tambah Feed', self)
        b_add.clicked.connect(self.add_custom_feed_dialog)
        btn_box.addWidget(b_add)
        b_refresh = PushButton(FIF.SYNC, 'Segarkan Semua', self)
        b_refresh.clicked.connect(self.refresh_all_tabs)
        btn_box.addWidget(b_refresh)
        b_close = PushButton('Tutup Sub-Tab', self)
        b_close.clicked.connect(self.close_current_subtab)
        btn_box.addWidget(b_close)
        b_reset = PushButton('Reset Feed', self)
        b_reset.clicked.connect(self.reset_default_feeds)
        btn_box.addWidget(b_reset)
        header.addLayout(btn_box)
        layout.addLayout(header)

        self.tabs = QTabWidget(self)
        self.tabs.setDocumentMode(True)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self.tabs, 1)

        saved_feeds = self._load_saved_feeds()
        for feed in saved_feeds:
            self.add_feed_tab(feed.get('title', 'Berita'), feed.get('url', ''), auto_save=False)
        QTimer.singleShot(0, self._ensure_current_loaded)

    def _on_tab_changed(self, index):
        widget = self.tabs.widget(index)
        if isinstance(widget, NewsFeedView):
            widget.ensure_loaded()

    def _ensure_current_loaded(self):
        self._on_tab_changed(self.tabs.currentIndex())

    def add_feed_tab(self, title: str, feed_url: str, auto_save: bool = True):
        view = NewsFeedView(self.tabs, self.app, title, feed_url)
        self.tabs.addTab(view, title)
        if auto_save:
            self._save_current_feeds()
            self.tabs.setCurrentWidget(view)
        return view

    def add_custom_feed_dialog(self):
        dlg = QDialog(self)
        dlg.setWindowTitle('Tambah Feed RSS Baru')
        dlg.resize(520, 250)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)
        layout.addWidget(StrongBodyLabel('Tambah Sub-Tab Feed RSS Baru', dlg))
        layout.addWidget(CaptionLabel('Feed yang ditambahkan akan otomatis disimpan secara permanen.', dlg))

        layout.addWidget(BodyLabel('Nama Sub-Tab', dlg))
        title_edit = LineEdit(dlg)
        title_edit.setText('Berita Kustom')
        layout.addWidget(title_edit)

        layout.addWidget(BodyLabel('URL Feed / Link', dlg))
        url_edit = LineEdit(dlg)
        url_edit.setPlaceholderText('https://...')
        try:
            clip = QApplication.clipboard().text().strip()
            if clip.startswith('http://') or clip.startswith('https://'):
                url_edit.setText(clip)
        except Exception:
            pass
        layout.addWidget(url_edit)
        layout.addWidget(CaptionLabel(
            'Contoh: https://www.antaranews.com/rss/... atau https://feeds.bbci.co.uk/...', dlg))

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = PushButton('Batal', dlg)
        cancel_btn.clicked.connect(dlg.reject)
        btn_row.addWidget(cancel_btn)
        save_btn = PrimaryPushButton('Simpan & Tambahkan', dlg)
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

        def on_save():
            t_name = title_edit.text().strip()
            u_link = url_edit.text().strip()
            if not t_name:
                QMessageBox.warning(dlg, 'Nama Kosong', 'Silakan masukkan nama untuk sub-tab ini.')
                return
            if not u_link or not (u_link.startswith('http://') or u_link.startswith('https://')):
                QMessageBox.warning(dlg, 'URL Tidak Valid',
                                    'Silakan masukkan URL RSS yang valid diawali dengan http:// atau https://.')
                return
            dlg.accept()
            self.add_feed_tab(t_name, u_link, auto_save=True)

        save_btn.clicked.connect(on_save)
        dlg.exec()

    def refresh_all_tabs(self):
        for i in range(self.tabs.count()):
            widget = self.tabs.widget(i)
            if isinstance(widget, NewsFeedView):
                widget.load_feed()

    def close_current_subtab(self):
        if self.tabs.count() <= 1:
            QMessageBox.information(self, 'Info', 'Minimal harus ada 1 sub-tab berita yang terbuka.')
            return
        current = self.tabs.currentIndex()
        tab_text = self.tabs.tabText(current).strip()
        reply = QMessageBox.question(
            self, 'Tutup Sub-Tab',
            f'Apakah Anda yakin ingin menghapus sub-tab "{tab_text}"?\n(Perubahan ini akan otomatis disimpan)',
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply == QMessageBox.Yes:
            widget = self.tabs.widget(current)
            self.tabs.removeTab(current)
            if widget is not None:
                widget.deleteLater()
            self._save_current_feeds()

    def reset_default_feeds(self):
        reply = QMessageBox.question(
            self, 'Reset Feed', 'Kembalikan seluruh tab berita ke daftar feed bawaan?',
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply != QMessageBox.Yes:
            return
        while self.tabs.count():
            widget = self.tabs.widget(0)
            self.tabs.removeTab(0)
            if widget is not None:
                widget.deleteLater()
        for feed in DEFAULT_NEWS_FEEDS:
            self.add_feed_tab(feed['title'], feed['url'], auto_save=False)
        self._save_current_feeds()
        self._ensure_current_loaded()
