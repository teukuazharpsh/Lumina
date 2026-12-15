"""Helper RSS & terjemahan untuk panel Berita."""

import re
import html
import json
import ssl
import datetime
import email.utils
import urllib.request
import urllib.parse


def normalize_rss_url(url: str) -> str:
    """Normalisasi URL Google News, Reddit, atau link RSS standar."""
    if not url:
        return ''
    url = url.strip()
    url = url.replace('%3Aid', ':id').replace('%3AID', ':id')
    if 'news.google.com/topics/' in url and '/rss/' not in url:
        url = url.replace('news.google.com/topics/', 'news.google.com/rss/topics/')
    elif 'news.google.com/headlines/section/topic/' in url and '/rss/' not in url:
        url = url.replace('news.google.com/headlines/section/topic/', 'news.google.com/rss/headlines/section/topic/')
    elif 'news.google.com/search' in url and '/rss/' not in url:
        url = url.replace('news.google.com/search', 'news.google.com/rss/search')
    elif ('news.google.com' in url or 'news.google.com/home' in url) and '/rss' not in url and 'topics/' not in url and 'section/' not in url:
        url = 'https://news.google.com/rss?hl=id&gl=ID&ceid=ID:id'
    elif 'reddit.com/r/' in url and not url.endswith('.rss') and '.rss?' not in url:
        # Otomatis ubah link subreddit biasa menjadi link feed .rss resmi
        url = url.rstrip('/') + '/.rss'
    return url


def translate_single_chunk(text: str) -> str:
    """Menerjemahkan satu potongan teks ke Bahasa Indonesia dengan multi-engine fallback & bypass SSL."""
    if not text or not text.strip():
        return text
    text_clean = text.strip()
    try:
        ctx = ssl._create_unverified_context()
    except Exception:
        ctx = None

    # 1. Engine 1: Google Chrome Translate API (Cepat & Stabil)
    try:
        url = 'https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=auto&tl=id&q=' + urllib.parse.quote(text_clean)
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
        with urllib.request.urlopen(req, context=ctx, timeout=8) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            if isinstance(data, list):
                parts = []
                for item in data:
                    if isinstance(item, list) and len(item) > 0 and isinstance(item[0], str):
                        parts.append(item[0])
                    elif isinstance(item, str):
                        parts.append(item)
                if parts:
                    return ' '.join(parts)
    except Exception:
        pass

    # 2. Engine 2: Google GTX API
    try:
        url = 'https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=id&dt=t&q=' + urllib.parse.quote(text_clean)
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
        with urllib.request.urlopen(req, context=ctx, timeout=8) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            parts = [p[0] for p in data[0] if p and p[0]]
            if parts:
                return ''.join(parts)
    except Exception:
        pass

    # 3. Engine 3: MyMemory Translation API
    try:
        url = 'https://api.mymemory.translated.net/get?q=' + urllib.parse.quote(text_clean[:450]) + '&langpair=en|id'
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, context=ctx, timeout=8) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            trans = data.get('responseData', {}).get('translatedText')
            if trans and trans != text_clean:
                return trans
    except Exception:
        pass

    return text


def translate_to_indonesian(text: str) -> str:
    """Menerjemahkan teks (baik pendek maupun panjang) ke Bahasa Indonesia."""
    if not text or not text.strip():
        return text
    if len(text) <= 400:
        return translate_single_chunk(text)
    # Pisahkan per baris/paragraf untuk teks panjang agar tidak terpotong
    paragraphs = text.split('\n')
    translated_paras = []
    for p in paragraphs:
        if p.strip():
            translated_paras.append(translate_single_chunk(p))
        else:
            translated_paras.append('')
    return '\n'.join(translated_paras)


def find_rss_element(item_elem, tag_names: list):
    """Mencari tag pertama yang ditemukan (is not None) dari daftar tag kandidat."""
    if item_elem is None:
        return None
    for tag in tag_names:
        el = item_elem.find(tag)
        if el is not None:
            return el
    return None


def parse_rss_date(pub_date_str: str) -> str:
    """Mengubah format tanggal RFC 2822, ISO, atau format waktu lainnya ke format lokal yang rapi."""
    if not pub_date_str:
        return ''
    pub_date_str = pub_date_str.strip()
    try:
        dt = email.utils.parsedate_to_datetime(pub_date_str)
        return dt.astimezone().strftime('%d %b %Y, %H:%M')
    except Exception:
        pass
    try:
        dt = datetime.datetime.fromisoformat(pub_date_str.replace('Z', '+00:00'))
        return dt.astimezone().strftime('%d %b %Y, %H:%M')
    except Exception:
        pass
    return pub_date_str[:25]


def clean_html_text(raw_html: str) -> str:
    """Membersihkan tag HTML dan entity string untuk preview teks berita."""
    if not raw_html:
        return ''
    text = html.unescape(raw_html)
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def extract_rss_image(item_elem, raw_desc: str = '') -> str:
    """Ekstrak URL gambar thumbnail dari enclosure, media namespace, atau tag img di description."""
    if item_elem is not None:
        enc = item_elem.find('enclosure')
        if enc is not None:
            u = enc.attrib.get('url', '').strip()
            if u:
                return u
        for tag in item_elem.findall('.//{http://search.yahoo.com/mrss/}content') + item_elem.findall('.//{http://search.yahoo.com/mrss/}thumbnail'):
            u = tag.attrib.get('url', '').strip()
            if u:
                return u
    if raw_desc:
        m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', raw_desc, re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return ''
