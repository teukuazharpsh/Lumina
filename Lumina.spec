# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec untuk Pintara (Lumina) — build mode ONEDIR (disarankan,
startup cepat karena tidak extract ulang ke %TEMP% setiap kali dibuka).

Cara pakai (dari folder proyek, di venv yang bersih):
    pip install pyinstaller
    pyinstaller --clean --noconfirm Lumina.spec

Profil build lewat environment variable:
    PINTARA_FULL=1        -> ikut sertakan Pillow + Google API client
                             (preview gambar & upload Drive aktif)
    PINTARA_TKINTERWEB=1  -> ikut sertakan tkinterweb (preview berita HTML)
    (default keduanya 0)  -> build Lite, ukuran paling kecil

Contoh (Windows cmd):
    set PINTARA_FULL=1
    pyinstaller --clean --noconfirm Lumina.spec

Hasil: dist/Pintara/Pintara.exe (folder onedir).
File credentials.json / token.json TIDAK dibundel — letakkan di samping .exe.
"""

import os

PROJECT_DIR = globals().get('SPECPATH', os.path.abspath('.'))

PINTARA_FULL = os.environ.get('PINTARA_FULL', '0') == '1'
PINTARA_TKINTERWEB = os.environ.get('PINTARA_TKINTERWEB', '0') == '1'

# ------------------------------------------------------------
# Modul yang selalu dibuang untuk memperkecil ukuran
# ------------------------------------------------------------
excludes = [
    # stdlib yang tidak dipakai
    'unittest', 'pydoc', 'doctest', 'test', 'lib2to3',
    'distutils', 'setuptools', 'pip', 'wheel',
    # library berat yang tidak dipakai aplikasi ini
    'numpy', 'pandas', 'matplotlib', 'scipy', 'IPython', 'pytest',
    'requests',
]

if not PINTARA_FULL:
    # Build Lite: tanpa preview gambar via Pillow & tanpa upload Google Drive
    excludes += [
        'PIL', 'PIL.ImageTk', 'PIL.ImageGrab',
        'google', 'googleapiclient',
        'google_auth_oauthlib', 'google_auth_httplib2',
        'google_auth', 'httplib2', 'oauthlib',
    ]

if not PINTARA_TKINTERWEB:
    # Tanpa tkinterweb: panel Berita memakai fallback Text bawaan Tkinter
    excludes += ['tkinterweb', 'tkinterhtml', 'tkinterweb_tkhtml']

datas = [
    (os.path.join(PROJECT_DIR, 'logo.ico'), '.'),
    (os.path.join(PROJECT_DIR, 'logo.png'), '.'),
]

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
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Pintara',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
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
    upx=False,
    upx_exclude=[],
    name='Pintara',
)
