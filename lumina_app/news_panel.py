"""Panel Berita: pembaca RSS dengan Reader Mode, terjemahan, dan preview (lazy HtmlFrame)."""

import os
import sys
import html
import json
import datetime
import threading
import webbrowser
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import tkinter as tk
from tkinter import ttk, messagebox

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
from .theme import style_menu, style_text


# ------------------------------------------------------------
# tkinterweb di-import secara lazy: hanya saat artikel berita
# pertama kali ditampilkan, supaya startup aplikasi tetap ringan.
# ------------------------------------------------------------

_HTMLFRAME_CLASS = None
_HTMLFRAME_CHECKED = False


def _get_htmlframe_class():
    global _HTMLFRAME_CLASS, _HTMLFRAME_CHECKED
    if not _HTMLFRAME_CHECKED:
        _HTMLFRAME_CHECKED = True
        try:
            from tkinterweb import HtmlFrame as _HF  # type: ignore
            _HTMLFRAME_CLASS = _HF
        except Exception:
            _HTMLFRAME_CLASS = None
    return _HTMLFRAME_CLASS


class NewsFeedView(ttk.Frame):
    """Komponen tampilan untuk satu sub-tab RSS Feed dengan Reader Mode & Web Preview."""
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
        self._tokens = self.app.theme.tokens()

        self._build_ui()
        try:
            self.app.theme.register(self._apply_theme)
        except Exception:
            pass
        # Feed TIDAK dimuat otomatis di sini — NewsPanel akan memanggil
        # ensure_loaded() hanya untuk sub-tab yang benar-benar dibuka.

    def _apply_theme(self, t):
        self._tokens = t
        try:
            self.tree.tag_configure('odd', background=t['zebra_odd'])
            self.tree.tag_configure('even', background=t['zebra_even'])
        except Exception:
            pass
        style_menu(self.context_menu, t)
        if self.desc_text is not None:
            style_text(self.desc_text, t, bg_key='surface')
        # Render ulang konten agar HTML ikut tema
        art = self._get_selected_article()
        if art:
            try:
                self._render_article_card(art)
            except Exception:
                pass
        elif self.browser is not None:
            try:
                self._load_placeholder_page()
            except Exception:
                pass

    def ensure_loaded(self):
        """Muat feed saat sub-tab pertama kali dibuka (hindari 6 fetch serentak saat startup)."""
        if not self._loaded_once:
            self.load_feed()

    def _build_ui(self):
        t = self._tokens
        # Top toolbar untuk search & refresh
        top_bar = ttk.Frame(self)
        top_bar.pack(fill='x', padx=6, pady=(6, 4))

        self.refresh_btn = ttk.Button(top_bar, text='Segarkan', style='Secondary.TButton', command=self.load_feed)
        self.refresh_btn.pack(side='left', padx=(0, 8))

        ttk.Label(top_bar, text='Cari', style='Muted.TLabel').pack(side='left', padx=(0, 4))
        self.search_var = tk.StringVar()
        self.search_var.trace_add('write', self._on_search_change)
        self.search_entry = ttk.Entry(top_bar, textvariable=self.search_var, width=28)
        self.search_entry.pack(side='left', padx=(0, 4))

        self.clear_search_btn = ttk.Button(top_bar, text='X', width=3, style='Ghost.TButton', command=self._clear_search)
        self.clear_search_btn.pack(side='left', padx=(0, 8))

        self.status_var = tk.StringVar(value='Menyiapkan feed...')
        self.status_lbl = ttk.Label(top_bar, textvariable=self.status_var, style='StatusMuted.TLabel')
        self.status_lbl.pack(side='right', padx=4)

        # PanedWindow: Kiri Daftar Berita, Kanan Preview Berita (Reader Mode)
        paned = ttk.PanedWindow(self, orient='horizontal')
        paned.pack(fill='both', expand=True, padx=6, pady=(0, 6))

        # --- PANEL KIRI: DAFTAR BERITA (Treeview) ---
        left_frame = ttk.Frame(paned)
        paned.add(left_frame, weight=2)

        tree_scroll_y = ttk.Scrollbar(left_frame, orient='vertical')
        tree_scroll_y.pack(side='right', fill='y')

        tree_scroll_x = ttk.Scrollbar(left_frame, orient='horizontal')
        tree_scroll_x.pack(side='bottom', fill='x')

        self.tree = ttk.Treeview(
            left_frame,
            columns=('time', 'source', 'title'),
            show='headings',
            selectmode='browse',
            yscrollcommand=tree_scroll_y.set,
            xscrollcommand=tree_scroll_x.set
        )
        tree_scroll_y.config(command=self.tree.yview)
        tree_scroll_x.config(command=self.tree.xview)
        self.tree.pack(fill='both', expand=True)

        self.tree.heading('time', text='Waktu')
        self.tree.heading('source', text='Sumber')
        self.tree.heading('title', text='Judul Berita')

        self.tree.column('time', width=120, minwidth=100, stretch=False, anchor='center')
        self.tree.column('source', width=130, minwidth=100, stretch=False, anchor='w')
        self.tree.column('title', width=360, minwidth=220, stretch=True, anchor='w')

        self.tree.tag_configure('odd', background=t['zebra_odd'])
        self.tree.tag_configure('even', background=t['zebra_even'])

        self.tree.bind('<<TreeviewSelect>>', self._on_select_article)
        self.tree.bind('<Double-1>', lambda e: self.open_in_browser())
        self.tree.bind('<Return>', lambda e: self.open_in_browser())

        # Menu Klik Kanan
        self.context_menu = tk.Menu(self, tearoff=False)
        self.context_menu.add_command(label='Buka Berita di Browser', command=self.open_in_browser)
        self.context_menu.add_command(label='Salin Link Berita', command=self.copy_link)
        self.context_menu.add_command(label='Salin Judul Berita', command=self.copy_title)
        self.context_menu.add_separator()
        self.context_menu.add_command(label='Segarkan Feed Ini', command=self.load_feed)

        self.tree.bind('<Button-3>', self._show_context_menu)

        # --- PANEL KANAN: READER MODE / PREVIEW BERITA ---
        right_frame = ttk.LabelFrame(paned, text='Preview & Pembaca Berita')
        paned.add(right_frame, weight=3)

        # Toolbar Aksi Browser / Artikel
        nav_bar = ttk.Frame(right_frame)
        nav_bar.pack(fill='x', padx=6, pady=4)

        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(nav_bar, textvariable=self.url_var)
        self.url_entry.pack(side='left', fill='x', expand=True, padx=(0, 6))
        self.url_entry.bind('<Return>', lambda e: self.open_in_browser())

        self.ext_browser_btn = ttk.Button(nav_bar, text='Buka di Browser', style='Secondary.TButton', command=self.open_in_browser, state='disabled')
        self.ext_browser_btn.pack(side='right', padx=(2, 0))

        self.copy_url_btn = ttk.Button(nav_bar, text='Salin Link', style='Secondary.TButton', command=self.copy_link, state='disabled')
        self.copy_url_btn.pack(side='right', padx=(2, 2))

        self.translate_btn = ttk.Button(nav_bar, text='Terjemahkan', style='Secondary.TButton', command=self._toggle_translate, state='disabled')
        self.translate_btn.pack(side='right', padx=(0, 2))

        # Kontainer Preview — HtmlFrame baru dibuat saat artikel pertama dipilih
        browser_container = ttk.Frame(right_frame)
        browser_container.pack(fill='both', expand=True, padx=4, pady=(0, 4))
        self._browser_container = browser_container
        self.browser = None

        desc_scroll = ttk.Scrollbar(browser_container, orient='vertical')
        desc_scroll.pack(side='right', fill='y')

        self.desc_text = tk.Text(
            browser_container,
            wrap='word',
            font=('Segoe UI', 10),
            padx=12,
            pady=12,
            yscrollcommand=desc_scroll.set
        )
        desc_scroll.config(command=self.desc_text.yview)
        self.desc_text.pack(fill='both', expand=True)
        self.desc_text.insert('1.0', 'Pilih salah satu berita di sebelah kiri untuk membaca preview.')
        self.desc_text.configure(state='disabled')

    def _ensure_browser(self):
        """Buat HtmlFrame (tkinterweb) secara lazy saat pertama kali dibutuhkan."""
        if self.browser is not None:
            return self.browser
        HtmlFrame = _get_htmlframe_class()
        if HtmlFrame is None:
            return None
        try:
            browser = HtmlFrame(self._browser_container, messages_enabled=False)
        except Exception:
            return None
        # Ganti fallback Text dengan HtmlFrame
        for w in list(self._browser_container.winfo_children()):
            try:
                w.destroy()
            except Exception:
                pass
        self.desc_text = None
        self.browser = browser
        self.browser.pack(fill='both', expand=True)
        self._load_placeholder_page()
        return self.browser

    def _load_placeholder_page(self):
        if self.browser:
            h = self._tokens['html']
            html_code = f"""
            <!DOCTYPE html>
            <html>
            <head>
              <meta charset="utf-8">
              <style>
                body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background-color: {h['body_bg']}; color: {h['text']}; margin: 0; padding: 24px; text-align: center; }}
                .box {{ background: {h['card_bg']}; border: 1px solid {h['border']}; border-radius: 12px; padding: 36px 24px; max-width: 540px; margin: 40px auto; }}
                .badge {{ display: inline-block; background: {h['badge_bg']}; color: {h['badge_fg']}; padding: 6px 14px; border-radius: 16px; font-size: 13px; font-weight: bold; margin-bottom: 14px; }}
                h2 {{ color: {h['text']}; margin: 0 0 10px 0; font-size: 20px; }}
                p {{ color: {h['muted']}; font-size: 14px; line-height: 1.6; margin: 0; }}
              </style>
            </head>
            <body>
              <div class="box">
                <div class="badge">Pembaca Berita</div>
                <h2>Pilih Berita untuk Membaca Preview</h2>
                <p>Klik salah satu judul berita pada daftar di sebelah kiri untuk melihat ringkasan, gambar, dan detail artikel secara instan.</p>
              </div>
            </body>
            </html>
            """
            self.browser.load_html(html_code)

    def _toggle_translate(self):
        art = self._get_selected_article()
        if not art:
            return

        if self.is_translated:
            # Kembali ke teks asli
            self.is_translated = False
            self._render_article_card(art)
        else:
            # Jika sudah pernah diterjemahkan sebelumnya, pakai cache
            if art.get('title_id') and art.get('desc_id') is not None:
                self.is_translated = True
                self._render_article_card(art)
            else:
                self.translate_btn.configure(text='Menerjemahkan...', state='disabled')
                self.status_var.set('Menerjemahkan ke Bahasa Indonesia...')
                threading.Thread(target=self._async_translate_thread, args=(art,), daemon=True).start()

    def _async_translate_thread(self, art: dict):
        title = art.get('title', '')
        desc = art.get('description', '')
        title_id = translate_to_indonesian(title)
        desc_id = translate_to_indonesian(desc)
        art['title_id'] = title_id
        art['desc_id'] = desc_id
        self.after(0, self._on_translate_ready, art)

    def _on_translate_ready(self, art: dict):
        self.is_translated = True
        self.status_var.set('Selesai diterjemahkan.')
        self._render_article_card(art)

    def _render_article_card(self, art: dict):
        if not art:
            return

        # Tentukan teks yang ditampilkan (terjemahan atau asli)
        if self.is_translated:
            raw_title = art.get('title_id') or art.get('title', 'Tanpa Judul')
            raw_desc = art.get('desc_id') or art.get('description', '')
            trans_badge_html = '<span class="badge-trans">Terjemahan Indonesia</span>'
            self.translate_btn.configure(text='Teks Asli', state='normal')
        else:
            raw_title = art.get('title', 'Tanpa Judul')
            raw_desc = art.get('description', '')
            trans_badge_html = ''
            self.translate_btn.configure(text='Terjemahkan', state='normal')

        title = html.escape(raw_title)
        source = html.escape(art.get('source', 'Berita'))
        date_fmt = html.escape(art.get('date_fmt', ''))
        desc = html.escape(raw_desc)
        link = html.escape(art.get('link', '#'))
        img_url = art.get('image', '').strip()

        img_html = ""
        if img_url:
            safe_img = html.escape(img_url)
            img_html = f'<div style="text-align: center; margin: 16px 0;"><img src="{safe_img}" style="max-width: 100%; max-height: 280px; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.12);" /></div>'

        summary_text = desc if desc else "Klik tombol di bawah untuk membaca artikel selengkapnya di situs web resmi."

        t = self._tokens
        h = t['html']
        browser = self._ensure_browser()
        if browser is not None:
            html_code = f"""
            <!DOCTYPE html>
            <html>
            <head>
              <meta charset="utf-8">
              <style>
                body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: {h['body_bg']}; color: {h['text']}; margin: 0; padding: 16px; }}
                .card {{ background: {h['card_bg']}; border-radius: 10px; padding: 20px; max-width: 740px; margin: 0 auto; border: 1px solid {h['border']}; }}
                .meta {{ margin-bottom: 12px; line-height: 2.2; }}
                .badge-source {{ display: inline-block; white-space: nowrap !important; background: {h['badge_bg']}; color: {h['badge_fg']}; padding: 4px 10px; border-radius: 6px; font-size: 12px; font-weight: bold; border: 1px solid {h['border']}; margin-right: 8px; margin-bottom: 4px; }}
                .badge-date {{ display: inline-block; white-space: nowrap !important; background: {h['badge_neutral_bg']}; color: {h['badge_neutral_fg']}; padding: 4px 12px; border-radius: 6px; font-size: 12px; border: 1px solid {h['border']}; margin-right: 8px; margin-bottom: 4px; }}
                .badge-trans {{ display: inline-block; white-space: nowrap !important; background: {h['badge_success_bg']}; color: {h['badge_success_fg']}; padding: 4px 10px; border-radius: 6px; font-size: 12px; font-weight: bold; border: 1px solid {h['border']}; margin-right: 8px; margin-bottom: 4px; }}
                h1 {{ font-size: 19px; line-height: 1.4; color: {h['text']}; margin: 10px 0 14px 0; font-weight: 700; }}
                .content {{ font-size: 14px; line-height: 1.7; color: {h['muted']}; margin: 14px 0 20px 0; white-space: pre-line; }}
                .actions {{ text-align: center; padding-top: 14px; border-top: 1px solid {h['border']}; }}
                .btn {{ display: inline-block; white-space: nowrap !important; background: {t['accent']}; color: {t['accent_fg']} !important; padding: 6px 16px; border-radius: 6px; text-decoration: none; font-size: 13px; font-weight: 600; }}
                .btn:hover {{ background: {t['accent_hover']}; }}
              </style>
            </head>
            <body>
              <div class="card">
                <div class="meta">
                  <span class="badge-source">{source}</span>
                  <span class="badge-date">{date_fmt}</span>
                  {trans_badge_html}
                </div>
                <h1>{title}</h1>
                {img_html}
                <div class="content">{summary_text}</div>
                <div class="actions">
                  <a href="{link}" class="btn" target="_blank">Buka Berita di Browser</a>
                </div>
              </div>
            </body>
            </html>
            """
            try:
                browser.load_html(html_code)
            except Exception:
                pass
        elif self.desc_text is not None:
            self.desc_text.configure(state='normal')
            self.desc_text.delete('1.0', 'end')
            status_trans = " [DITERJEMAHKAN]" if self.is_translated else ""
            text_content = (
                f"SUMBER : {art.get('source', '')}{status_trans}\n"
                f"WAKTU  : {art.get('date_fmt', '')}\n"
                f"JUDUL  : {raw_title}\n"
                f"{'─'*50}\n\n"
                f"{raw_desc or 'Tidak ada ringkasan teks.'}\n\n"
                f"{'─'*50}\n"
                f"LINK WEBSITE:\n{art.get('link', '')}\n\n"
                f"(Klik tombol 'Buka di Browser' di kanan atas untuk membaca halaman penuh)"
            )
            self.desc_text.insert('1.0', text_content)
            self.desc_text.configure(state='disabled')

    def _show_context_menu(self, event):
        item = self.tree.identify_row(event.y)
        if item:
            self.tree.selection_set(item)
            self._on_select_article()
            self.context_menu.tk_popup(event.x_root, event.y_root)

    def _clear_search(self):
        self.search_var.set('')

    def _on_search_change(self, *args):
        query = self.search_var.get().lower().strip()
        if not query:
            self.filtered_articles = list(self.articles)
        else:
            self.filtered_articles = [
                a for a in self.articles
                if query in a['title'].lower() or query in a['source'].lower() or query in a['description'].lower()
            ]
        self._populate_tree()

    def load_feed(self):
        """Memuat feed RSS di background thread agar UI tetap responsif."""
        if self.is_loading:
            return
        self.is_loading = True
        self._loaded_once = True
        self.refresh_btn.configure(state='disabled')
        self.status_var.set('Mengunduh berita...')

        t = threading.Thread(target=self._fetch_feed_thread, daemon=True)
        t.start()

    def _fetch_feed_thread(self):
        items_result = []
        error_msg = None
        try:
            ua = 'windows:com.lumina.newsreader:v1.0 (by /u/lumina_app)' if 'reddit.com' in self.feed_url else 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
            req = urllib.request.Request(
                self.feed_url,
                headers={
                    'User-Agent': ua,
                    'Accept': 'application/rss+xml, application/atom+xml, application/xml, text/xml, */*'
                }
            )
            with urllib.request.urlopen(req, timeout=12) as response:
                content = response.read()

            root = ET.fromstring(content)

            # Mendukung format RSS 2.0 (<channel><item>) dan Atom (<entry>)
            raw_items = root.findall('.//item')
            if not raw_items:
                raw_items = root.findall('.//{http://www.w3.org/2005/Atom}entry')

            for it in raw_items:
                # Title
                title_elem = find_rss_element(it, ['title', '{http://www.w3.org/2005/Atom}title'])
                title_text = title_elem.text if title_elem is not None and title_elem.text else ''
                title_text = clean_html_text(title_text)

                # Link
                link_elem = find_rss_element(it, ['link', '{http://www.w3.org/2005/Atom}link'])
                if link_elem is not None:
                    link_text = link_elem.text or link_elem.attrib.get('href', '')
                else:
                    link_text = ''

                # Pub Date / Updated
                date_elem = find_rss_element(it, [
                    'pubDate', 'pubdate', 'dc:date',
                    '{http://purl.org/dc/elements/1.1/}date',
                    '{http://www.w3.org/2005/Atom}updated',
                    '{http://www.w3.org/2005/Atom}published'
                ])
                date_text = date_elem.text.strip() if date_elem is not None and date_elem.text else ''
                formatted_date = parse_rss_date(date_text)

                # Source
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
                    parts = title_text.rsplit(' - ', 1)
                    source_name = parts[1].strip()
                else:
                    source_name = 'Berita'

                # Description / Content
                desc_elem = find_rss_element(it, [
                    'description',
                    '{http://purl.org/rss/1.0/modules/content/}encoded',
                    '{http://www.w3.org/2005/Atom}summary',
                    '{http://www.w3.org/2005/Atom}content'
                ])
                raw_desc = desc_elem.text if desc_elem is not None and desc_elem.text else ''
                clean_desc = clean_html_text(raw_desc)

                # Image URL
                image_url = extract_rss_image(it, raw_desc)

                if title_text:
                    items_result.append({
                        'title': title_text,
                        'link': link_text.strip(),
                        'date_raw': date_text,
                        'date_fmt': formatted_date,
                        'source': source_name,
                        'description': clean_desc,
                        'image': image_url
                    })

        except Exception as e:
            error_msg = str(e)

        self.after(0, self._on_feed_loaded, items_result, error_msg)

    def _on_feed_loaded(self, items, error_msg):
        self.is_loading = False
        self.refresh_btn.configure(state='normal')

        if error_msg:
            self.status_var.set(f'Gagal: {error_msg}')
            messagebox.showerror('Gagal Memuat RSS', f'Tidak dapat memuat feed:\n{self.feed_url}\n\nError: {error_msg}')
            return

        self.articles = items
        self.filtered_articles = list(items)
        now_str = datetime.datetime.now().strftime('%H:%M')
        self.status_var.set(f'{len(items)} berita · Diperbarui {now_str}')
        self._populate_tree()

    def _populate_tree(self):
        for item_id in self.tree.get_children():
            self.tree.delete(item_id)

        for i, art in enumerate(self.filtered_articles):
            tag = 'even' if i % 2 == 0 else 'odd'
            self.tree.insert(
                '',
                'end',
                iid=str(i),
                values=(art['date_fmt'], art['source'], art['title']),
                tags=(tag,)
            )

        # Otomatis pilih baris pertama jika tersedia
        if self.filtered_articles:
            self.tree.selection_set('0')
            self._on_select_article()
        else:
            self._reset_preview()

    def _get_selected_article(self):
        sel = self.tree.selection()
        if not sel:
            return None
        try:
            idx = int(sel[0])
            if 0 <= idx < len(self.filtered_articles):
                return self.filtered_articles[idx]
        except Exception:
            pass
        return None

    def _on_select_article(self, event=None):
        art = self._get_selected_article()
        if not art:
            return

        link = art.get('link', '')
        self.url_var.set(link)
        self.is_translated = False
        self.ext_browser_btn.configure(state='normal' if link else 'disabled')
        self.copy_url_btn.configure(state='normal' if link else 'disabled')
        self.translate_btn.configure(state='normal')

        # Tampilkan kartu preview artikel (Reader Mode)
        self._render_article_card(art)

    def _reset_preview(self):
        self.url_var.set('')
        self.is_translated = False
        self.ext_browser_btn.configure(state='disabled')
        self.copy_url_btn.configure(state='disabled')
        self.translate_btn.configure(text='Terjemahkan', state='disabled')
        if self.browser:
            self._load_placeholder_page()
        elif self.desc_text is not None:
            self.desc_text.configure(state='normal')
            self.desc_text.delete('1.0', 'end')
            self.desc_text.insert('1.0', 'Pilih salah satu berita di sebelah kiri untuk membaca preview.')
            self.desc_text.configure(state='disabled')

    def open_in_browser(self):
        art = self._get_selected_article()
        link = art.get('link') if art else self.url_var.get().strip()
        if link:
            webbrowser.open(link)

    def copy_link(self):
        art = self._get_selected_article()
        link = art.get('link') if art else self.url_var.get().strip()
        if link:
            self.clipboard_clear()
            self.clipboard_append(link)
            self.status_var.set('Link berita disalin ke clipboard.')

    def copy_title(self):
        art = self._get_selected_article()
        if art and art.get('title'):
            self.clipboard_clear()
            self.clipboard_append(art['title'])
            self.status_var.set('Judul berita disalin.')


class NewsPanel(ttk.Frame):
    """Panel Tab Berita Utama yang menampung sub-tab topik RSS dengan penyimpanan otomatis (auto-save)."""
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self._build_ui()

    def _get_config_path(self) -> Path:
        """Mengembalikan path file konfigurasi news_feeds.json (sebelah .exe / folder root proyek)."""
        return get_persistent_dir() / 'news_feeds.json'

    def _load_saved_feeds(self) -> list:
        """Memuat daftar feed RSS tersimpan dari file news_feeds.json."""
        # 1. Cek file konfigurasi aktif di sebelah .exe / folder root proyek
        cfg_file = self._get_config_path()
        if cfg_file.exists():
            try:
                with open(cfg_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    if isinstance(data, list) and len(data) > 0:
                        return data
            except Exception:
                pass

        # 2. Cek apakah ada file default yang dibundle via PyInstaller (_MEIPASS)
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
        """Menyimpan seluruh sub-tab feed RSS aktif ke file news_feeds.json."""
        feeds = []
        for tab_id in self.sub_notebook.tabs():
            widget = self.sub_notebook.nametowidget(tab_id)
            if isinstance(widget, NewsFeedView):
                feeds.append({
                    'title': widget.title_name,
                    'url': widget.feed_url
                })
        if not feeds:
            return

        cfg_file = self._get_config_path()
        try:
            with open(cfg_file, 'w', encoding='utf-8') as f:
                json.dump(feeds, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"Gagal menyimpan feed RSS ke {cfg_file}: {e}")

    def _build_ui(self):
        # Header atas dengan tombol tambah, refresh, dan reset
        header = ttk.Frame(self)
        header.pack(fill='x', padx=8, pady=8)

        info_frame = ttk.Frame(header)
        info_frame.pack(side='left', fill='x', expand=True)

        ttk.Label(info_frame, text='Pemantau Berita & Feed RSS', style='PanelTitle.TLabel').pack(anchor='w')
        ttk.Label(info_frame, text='Daftar feed RSS tersimpan otomatis dan dimuat kembali saat aplikasi dibuka.', style='Subtitle.TLabel').pack(anchor='w')

        btn_box = ttk.Frame(header)
        btn_box.pack(side='right')

        ttk.Button(btn_box, text='+ Tambah Feed', style='Primary.TButton', command=self.add_custom_feed_dialog).pack(side='left', padx=(0, 6))
        ttk.Button(btn_box, text='Segarkan Semua', style='Secondary.TButton', command=self.refresh_all_tabs).pack(side='left', padx=(0, 6))
        ttk.Button(btn_box, text='Tutup Sub-Tab', style='Secondary.TButton', command=self.close_current_subtab).pack(side='left', padx=(0, 6))
        ttk.Button(btn_box, text='Reset Feed', style='Ghost.TButton', command=self.reset_default_feeds).pack(side='left')

        # Sub-Notebook untuk Tab-Tab Topik Berita
        self.sub_notebook = ttk.Notebook(self)
        self.sub_notebook.pack(fill='both', expand=True, padx=8, pady=(0, 8))

        # Muat feed yang tersimpan dari file konfigurasi (belum fetch — fetch saat sub-tab aktif)
        saved_feeds = self._load_saved_feeds()
        for feed in saved_feeds:
            self.add_feed_tab(feed.get('title', 'Berita'), feed.get('url', ''), auto_save=False)

        self.sub_notebook.bind('<<NotebookTabChanged>>', self._on_subtab_changed)
        # Muat feed untuk sub-tab yang sedang aktif saja
        self.after(80, self._on_subtab_changed)

    def _on_subtab_changed(self, event=None):
        try:
            current = self.sub_notebook.nametowidget(self.sub_notebook.select())
        except Exception:
            return
        if isinstance(current, NewsFeedView):
            current.ensure_loaded()

    def add_feed_tab(self, title: str, feed_url: str, auto_save: bool = True):
        """Menambahkan satu sub-tab RSS baru ke dalam Sub-Notebook dan auto-save."""
        view = NewsFeedView(self.sub_notebook, self.app, title, feed_url)
        self.sub_notebook.add(view, text=f' {title} ')
        if auto_save:
            self._save_current_feeds()
        return view

    def add_custom_feed_dialog(self):
        """Dialog modal untuk menambah feed RSS kustom."""
        dlg = tk.Toplevel(self)
        dlg.title('Tambah Feed RSS Baru')
        dlg.configure(bg=self.app.theme.tokens()['bg'])
        dlg.geometry('540x260')
        dlg.resizable(False, False)
        dlg.transient(self)
        dlg.grab_set()

        # Center dialog
        dlg.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() // 2) - 270
        y = self.winfo_rooty() + (self.winfo_height() // 2) - 130
        dlg.geometry(f'+{x}+{y}')

        ttk.Label(dlg, text='Tambah Sub-Tab Feed RSS Baru', style='PanelTitle.TLabel').pack(anchor='w', padx=14, pady=(12, 4))
        ttk.Label(dlg, text='Feed yang ditambahkan akan otomatis disimpan secara permanen.', style='Subtitle.TLabel').pack(anchor='w', padx=14, pady=(0, 8))

        form = ttk.Frame(dlg)
        form.pack(fill='x', padx=14, pady=4)

        ttk.Label(form, text='Nama Sub-Tab:', width=15, anchor='w').grid(row=0, column=0, sticky='w', pady=4)
        title_entry = ttk.Entry(form, width=42)
        title_entry.grid(row=0, column=1, sticky='ew', pady=4)
        title_entry.insert(0, 'Berita Kustom')

        ttk.Label(form, text='URL Feed / Link:', width=15, anchor='w').grid(row=1, column=0, sticky='w', pady=4)
        url_entry = ttk.Entry(form, width=42)
        url_entry.grid(row=1, column=1, sticky='ew', pady=4)

        # Auto-fill clipboard jika URL valid
        try:
            clip = self.clipboard_get().strip()
            if clip.startswith('http://') or clip.startswith('https://'):
                url_entry.insert(0, clip)
        except Exception:
            pass

        hint_lbl = ttk.Label(dlg, text='Contoh: https://www.antaranews.com/rss/... atau https://feeds.bbci.co.uk/...', style='Muted.TLabel')
        hint_lbl.pack(anchor='w', padx=14, pady=(4, 10))

        btn_row = ttk.Frame(dlg)
        btn_row.pack(fill='x', padx=14, pady=(6, 12))

        def _on_submit():
            t_name = title_entry.get().strip()
            u_link = url_entry.get().strip()
            if not t_name:
                messagebox.showwarning('Nama Kosong', 'Silakan masukkan nama untuk sub-tab ini.', parent=dlg)
                return
            if not u_link or not (u_link.startswith('http://') or u_link.startswith('https://')):
                messagebox.showwarning('URL Tidak Valid', 'Silakan masukkan URL RSS yang valid diawali dengan http:// atau https://.', parent=dlg)
                return

            new_view = self.add_feed_tab(t_name, u_link, auto_save=True)
            self.sub_notebook.select(new_view)
            dlg.destroy()

        ttk.Button(btn_row, text='Simpan & Tambahkan', style='Primary.TButton', command=_on_submit).pack(side='right', padx=(6, 0))
        ttk.Button(btn_row, text='Batal', style='Secondary.TButton', command=dlg.destroy).pack(side='right')

        title_entry.focus_set()

    def refresh_all_tabs(self):
        """Menyegarkan seluruh sub-tab berita yang ada."""
        for tab_id in self.sub_notebook.tabs():
            widget = self.sub_notebook.nametowidget(tab_id)
            if isinstance(widget, NewsFeedView):
                widget.load_feed()

    def close_current_subtab(self):
        tabs = self.sub_notebook.tabs()
        if len(tabs) <= 1:
            messagebox.showinfo('Info', 'Minimal harus ada 1 sub-tab berita yang terbuka.', parent=self)
            return

        current_tab = self.sub_notebook.select()
        tab_text = self.sub_notebook.tab(current_tab, 'text').strip()
        if messagebox.askyesno('Tutup Sub-Tab', f'Apakah Anda yakin ingin menghapus sub-tab "{tab_text}"?\n(Perubahan ini akan otomatis disimpan)', parent=self):
            self.sub_notebook.forget(current_tab)
            self._save_current_feeds()

    def reset_default_feeds(self):
        """Mereset daftar feed RSS kembali ke konfigurasi bawaan."""
        if messagebox.askyesno('Reset Feed', 'Kembalikan seluruh tab berita ke daftar feed bawaan?'):
            # Hapus semua tab yang ada
            for tab_id in list(self.sub_notebook.tabs()):
                self.sub_notebook.forget(tab_id)
            # Muat ulang feed bawaan
            for feed in DEFAULT_NEWS_FEEDS:
                self.add_feed_tab(feed['title'], feed['url'], auto_save=False)
            self._save_current_feeds()
