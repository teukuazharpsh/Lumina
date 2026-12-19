# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec untuk Lumina (PySide6 + Fluent Widgets) — build mode ONEDIR.

Cara pakai (dari folder proyek, di venv 64-bit yang bersih):
    pip install -r requirements.txt pyinstaller
    pyinstaller --clean --noconfirm Lumina.spec

Profil build lewat environment variable:
    LUMINA_FULL=1  -> ikut sertakan modul PySide6.QtPdf (preview PDF)
    (default 0)    -> build Lite (tanpa preview PDF; upload Drive tetap ada)
    LUMINA_UPX=1   -> kompres DLL dengan UPX (installer/on-disk lebih kecil,
                      tapi startup sedikit lebih lambat & rawan false positive AV)

Contoh (Windows cmd):
    set LUMINA_FULL=1
    pyinstaller --clean --noconfirm Lumina.spec

Hasil: dist/Lumina/Lumina.exe (folder onedir).
File credentials.json / token.json TIDAK dibundel — letakkan di %APPDATA%\\Lumina
atau di samping .exe.
"""

import os

PROJECT_DIR = globals().get('SPECPATH', os.path.abspath('.'))

try:
    from PyInstaller.utils.hooks import collect_data_files
    qfw_datas = collect_data_files('qfluentwidgets')
except Exception:
    qfw_datas = []

LUMINA_FULL = os.environ.get('LUMINA_FULL', '0') == '1'
LUMINA_UPX = os.environ.get('LUMINA_UPX', '0') == '1'

# ------------------------------------------------------------
# Modul yang dibuang untuk memperkecil ukuran
# ------------------------------------------------------------
excludes = [
    # stdlib yang tidak dipakai
    'unittest', 'pydoc', 'pydoc_data', 'doctest', 'test', 'lib2to3',
    'distutils', 'setuptools', 'pip', 'wheel', 'ensurepip',
    'tkinter', 'xmlrpc', 'pdb', 'curses',
    # library berat yang tidak dipakai aplikasi ini
    'numpy', 'pandas', 'matplotlib', 'scipy', 'IPython', 'pytest',
    # library Google API & PyMuPDF sudah tidak dipakai (Drive pakai REST stdlib, PDF pakai QtPdf)
    'google', 'googleapiclient',
    'google_auth_oauthlib', 'google_auth_httplib2',
    'google_auth', 'httplib2', 'oauthlib',
    'pymupdf', 'fitz', 'onnxruntime', 'pymupdf_layout', 'pymupdf4llm', 'networkx', 'tabulate',
    # HTTP client pihak ketiga tidak dipakai (semua pakai urllib stdlib)
    'requests', 'requests_oauthlib', 'urllib3', 'certifi', 'charset_normalizer', 'idna',
    # modul Qt berat yang tidak dipakai (hemat puluhan-ratusan MB)
    # Catatan: QtWebEngineCore/Widgets & QtWebChannel DIPAKAI halaman Browser.
    'PySide6.QtWebEngineQuick',
    'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtQuickWidgets', 'PySide6.QtQuick3D',
    'PySide6.Qt3DCore', 'PySide6.Qt3DRender', 'PySide6.Qt3DInput',
    'PySide6.Qt3DLogic', 'PySide6.Qt3DExtras', 'PySide6.Qt3DAnimation',
    'PySide6.QtMultimedia', 'PySide6.QtMultimediaWidgets',
    'PySide6.QtCharts', 'PySide6.QtDataVisualization', 'PySide6.QtGraphs',
    'PySide6.QtDesigner', 'PySide6.QtUiTools',
    'PySide6.QtBluetooth', 'PySide6.QtNfc',
    'PySide6.QtLocation', 'PySide6.QtPositioning',
    'PySide6.QtNetworkAuth', 'PySide6.QtSql', 'PySide6.QtTest',
    'PySide6.QtPdfWidgets',
    'PySide6.QtSensors', 'PySide6.QtSerialPort', 'PySide6.QtSerialBus',
    'PySide6.QtRemoteObjects', 'PySide6.QtHelp',
]

if not LUMINA_FULL:
    # Build Lite: tanpa modul QtPdf (preview PDF hanya di build Full)
    excludes += ['PySide6.QtPdf']

datas = [
    (os.path.join(PROJECT_DIR, 'logo.ico'), '.'),
    (os.path.join(PROJECT_DIR, 'logo.png'), '.'),
]

# Bundel kredensial Google Drive bila tersedia.
# Di GitHub Actions, file ini dibuat dari secret GOOGLE_CREDENTIALS_JSON.
_creds_file = os.path.join(PROJECT_DIR, 'credentials.json')
if os.path.exists(_creds_file):
    datas.append((_creds_file, '.'))

datas += qfw_datas

a = Analysis(
    [os.path.join(PROJECT_DIR, 'Lumina.py')],
    pathex=[PROJECT_DIR],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=2,
)

# ============================================================
# Trim bundle: buang terjemahan Qt, plugin & resource yang tidak dipakai
# ============================================================

_DROP_PATTERNS = (
    '/translations/',
    '/qml/',
    '/resources/',
    '/plugins/sqldrivers/',
    '/plugins/sceneparsers/',
    '/plugins/assetimporters/',
    '/plugins/renderers/',
    '/plugins/qmltooling/',
    '/plugins/multimedia/',
    '/plugins/designer/',
    '/plugins/canbus/',
    '/plugins/geoservices/',
    '/plugins/position/',
    '/plugins/texttospeech/',
    '/plugins/geometryloaders/',
    '/plugins/webview/',
    '/plugins/sensors/',
    '/plugins/generic/',
    '/plugins/renderplugins/',
    '/plugins/scxmldatamodel/',
    '/plugins/vectorimageformats/',
    '/__pycache__/',
)

# File yang TETAP dipertahankan walaupun cocok dengan pola di atas
# (resource & lokal QtWebEngine dibutuhkan halaman Browser).
_KEEP_OVERRIDES = (
    'webengine',
    'icudtl.dat',
    'v8_context_snapshot',
)


def _trim_toc(entries):
    kept = []
    for entry in entries:
        try:
            dest = str(entry[0]).replace('\\', '/').lower()
        except Exception:
            dest = ''
        # Lokal QtWebEngine: simpan hanya en-US.pak (Chromium fallback ke sini).
        if '/qtwebengine_locales/' in dest and not dest.endswith('/en-us.pak'):
            continue
        if any(keep in dest for keep in _KEEP_OVERRIDES):
            kept.append(entry)
            continue
        if any(pat in dest for pat in _DROP_PATTERNS):
            continue
        kept.append(entry)
    return kept


a.binaries = _trim_toc(a.binaries)
a.datas = _trim_toc(a.datas)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Lumina',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=LUMINA_UPX,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(PROJECT_DIR, 'logo.ico'),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=LUMINA_UPX,
    upx_exclude=[],
    name='Lumina',
)
