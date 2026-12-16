"""Info build Lumina.

File ini ditimpa otomatis oleh GitHub Actions sebelum build PyInstaller
dengan versi rilis, flavor build, dan nama repositori GitHub.

Nilai default dipakai saat menjalankan dari source code (mode development).
"""

VERSION = '1.0.0'   # contoh: '1.0.1'
FLAVOR = 'lite'     # 'lite' | 'full'
REPO = ''           # format 'owner/repo' — diisi saat build di GitHub Actions
