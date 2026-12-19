"""Konstanta & konfigurasi aplikasi Lumina."""

# ============================================================
# Umum
# ============================================================

POLL_MS = 5000  # interval auto-refresh folder (ms) — 5 dtk, lebih ringan dari 2 dtk

# Opsional: kalau diisi, tab Spreadsheet otomatis memuat link ini saat tab dibuka.
# Kalau dibiarkan placeholder, tab tetap ada tapi kosong -> tinggal tempel link
# secara manual di kolom input tab tersebut.
# Spreadsheet harus di-share dengan akses "Anyone with the link can view",
# karena diambil lewat export CSV publik (tanpa login/API key).
SPREADSHEET_URL = "https://docs.google.com/spreadsheets/d/GANTI_DENGAN_ID_SPREADSHEET_KAMU/edit"

FILE_ICONS = {
    '.md': '📝', '.txt': '📄', '.py': '⚙️', '.js': '⚙️', '.c': '⚙️', '.cpp': '⚙️', '.h': '⚙️',
    '.json': '🧩', '.png': '🖼️', '.jpg': '🖼️', '.jpeg': '🖼️', '.gif': '🖼️', '.svg': '🖼️',
    '.pdf': '📕', '.docx': '📘', '.doc': '📘', '.xlsx': '📗', '.xls': '📗',
    '.pptx': '📙', '.ppt': '📙',
}
FOLDER_ICON = '📁'
DEFAULT_FILE_ICON = '📄'

# Petunjuk nama aplikasi default berdasarkan ekstensi file
APP_HINTS = {
    '.ino': 'Arduino IDE',
    '.py': 'Python Editor',
    '.c': 'C/C++ Editor', '.cpp': 'C/C++ Editor', '.cc': 'C/C++ Editor',
    '.h': 'C/C++ Editor', '.hpp': 'C/C++ Editor',
    '.js': 'JavaScript Editor', '.mjs': 'JavaScript Editor',
    '.html': 'Browser', '.htm': 'Browser',
    '.json': 'Text Editor', '.xml': 'Text Editor',
    '.md': 'Markdown Editor', '.txt': 'Text Editor',
}

# ============================================================
# Preview / batas ukuran preview
# ============================================================

# Catatan: palet syntax highlighting (One Dark / One Light) sekarang ada di theme.py

MAX_PREVIEW_BYTES = 512_000  # 500 KB

LANG_KEYWORDS = {
    'python': {
        'keywords': r'\b(False|None|True|and|as|assert|async|await|break|class|continue|def|del|elif|else|except|finally|for|from|global|if|import|in|is|lambda|nonlocal|not|or|pass|raise|return|try|while|with|yield)\b',
        'builtins': r'\b(print|len|range|int|str|float|list|dict|set|tuple|type|isinstance|hasattr|getattr|setattr|open|input|super|property|staticmethod|classmethod|abs|all|any|bin|bool|bytes|chr|enumerate|filter|format|frozenset|hex|id|iter|map|max|min|next|oct|ord|pow|repr|reversed|round|slice|sorted|sum|vars|zip)\b',
    },
    'c_cpp': {
        'keywords': r'\b(auto|break|case|char|const|continue|default|do|double|else|enum|extern|float|for|goto|if|inline|int|long|register|restrict|return|short|signed|sizeof|static|struct|switch|typedef|union|unsigned|void|volatile|while|class|namespace|template|this|new|delete|public|private|protected|virtual|override|nullptr|bool|true|false|using|throw|try|catch)\b',
        'builtins': r'\b(printf|scanf|malloc|free|calloc|realloc|strlen|strcpy|strcat|strcmp|memcpy|memset|fopen|fclose|fprintf|fscanf|NULL|stdin|stdout|stderr)\b',
    },
    'arduino': {
        'keywords': r'\b(auto|break|case|char|const|continue|default|do|double|else|enum|extern|float|for|goto|if|inline|int|long|register|return|short|signed|sizeof|static|struct|switch|typedef|union|unsigned|void|volatile|while|class|bool|true|false|byte|word)\b',
        'builtins': r'\b(setup|loop|pinMode|digitalWrite|digitalRead|analogRead|analogWrite|Serial|delay|delayMicroseconds|millis|micros|attachInterrupt|detachInterrupt|tone|noTone|pulseIn|shiftOut|shiftIn|Wire|SPI|Servo|INPUT|OUTPUT|INPUT_PULLUP|HIGH|LOW|LED_BUILTIN|A0|A1|A2|A3|A4|A5)\b',
    },
    'javascript': {
        'keywords': r'\b(async|await|break|case|catch|class|const|continue|debugger|default|delete|do|else|export|extends|finally|for|from|function|if|import|in|instanceof|let|new|of|return|static|super|switch|this|throw|try|typeof|var|void|while|with|yield)\b',
        'builtins': r'\b(console|document|window|Array|Object|String|Number|Boolean|Date|Math|JSON|Promise|Map|Set|RegExp|Error|parseInt|parseFloat|undefined|null|true|false|NaN|Infinity)\b',
    },
}

EXT_TO_LANG = {
    '.py': 'python',
    '.c': 'c_cpp', '.cpp': 'c_cpp', '.cc': 'c_cpp', '.h': 'c_cpp', '.hpp': 'c_cpp',
    '.ino': 'arduino',
    '.js': 'javascript', '.mjs': 'javascript',
}

TEXT_EXTS = {'.txt', '.log', '.cfg', '.ini', '.md', '.rst', '.yaml', '.yml',
             '.toml', '.xml', '.html', '.css', '.json'}
IMAGE_EXTS_NATIVE = {'.png', '.gif', '.pgm', '.ppm'}
IMAGE_EXTS_PILLOW = {'.jpg', '.jpeg', '.bmp', '.tiff', '.webp', '.ico'}
TABLE_EXTS = {'.csv'}
PDF_EXTS = {'.pdf'}
CODE_EXTS = set(EXT_TO_LANG.keys()) | TEXT_EXTS

# ============================================================
# StudyLog (Tugas & Catatan) — Apps Script & Spreadsheet
# ============================================================

STUDYLOG_SPREADSHEET_ID = '1xRI3Io00Igfkbii8mt4u1j8kNAyeiLN5auSnxMxGQ_g'
STUDYLOG_APPS_SCRIPT_URL = 'https://script.google.com/macros/s/AKfycbzuV7-RtO3jwF0uSpMKzmN_XMHX9YLeINWZ8v30AxQg4IQEHeMntE_HrNvIfvrudurp/exec'
STUDYLOG_CHAT_ID = 1150804862

# GID tab pada Spreadsheet StudyLog — dipakai untuk export CSV (data selalu fresh,
# tidak terkena cache seperti endpoint gviz/tq)
STUDYLOG_SHEET_GID_TODO = '2030359864'    # sheet: ToDoList
STUDYLOG_SHEET_GID_TUGAS = '543726230'    # sheet: Tugas

# ============================================================
# To-Do List Telegram Bot (TERPISAH dari StudyLog bot)
# ============================================================

# Konfigurasi Bot Telegram khusus To-Do List (TERPISAH dari StudyLog bot)
# Buat bot baru via @BotFather di Telegram, lalu isi token di bawah ini.
# Jika dikosongkan, To-Do List tetap berfungsi penuh tanpa notifikasi Telegram.
TODO_BOT_TOKEN = ''  # Contoh: '1234567890:ABCDefGhIjKlMnOpQrStUvWxYz'
TODO_CHAT_ID = 1150804862

# ============================================================
# Browser mini (QtWebEngine)
# ============================================================

BROWSER_HOME_URL = 'https://www.google.com'
BROWSER_SEARCH_URL = 'https://www.google.com/search?q={query}'

# ============================================================
# Berita / RSS
# ============================================================

DEFAULT_NEWS_FEEDS = [
    {
        'title': 'Terpopuler (Antara)',
        'url': 'https://www.antaranews.com/rss/top-news.xml',
    },
    {
        'title': 'Nasional (CNN)',
        'url': 'https://www.cnnindonesia.com/nasional/rss',
    },
    {
        'title': 'Teknologi (CNBC)',
        'url': 'https://www.cnbcindonesia.com/tech/rss',
    },
    {
        'title': 'Bisnis & Ekonomi',
        'url': 'https://www.antaranews.com/rss/ekonomi.xml',
    },
    {
        'title': 'Internasional',
        'url': 'https://www.antaranews.com/rss/dunia.xml',
    },
    {
        'title': 'Google News',
        'url': 'https://news.google.com/rss?hl=id&gl=ID&ceid=ID:id',
    },
]
