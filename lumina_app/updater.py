"""Auto-updater Lumina.

Mendukung:
- Cek rilis terbaru di GitHub Releases (repository publik).
- Delta manifest: bandingkan sha256 file lokal dengan manifest rilis; unduh zip delta
  (hanya file yang berubah) lalu terapkan setelah aplikasi keluar lewat helper PowerShell.
- Fallback: unduh installer penuh (Inno Setup) dan jalankan secara silent.
"""

import hashlib
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QProgressBar, QMessageBox,
)
from qfluentwidgets import BodyLabel, StrongBodyLabel

from . import _build_info
from .qt_utils import ui_call


class UpdateError(Exception):
    pass


class DeltaUnavailable(UpdateError):
    pass


# ============================================================
# Helper versi, HTTP, hash
# ============================================================

def current_version() -> str:
    return str(getattr(_build_info, 'VERSION', '') or '1.0.0')


def current_flavor() -> str:
    return str(getattr(_build_info, 'FLAVOR', 'lite') or 'lite')


def repo_slug() -> str:
    return str(getattr(_build_info, 'REPO', '') or '').strip()


def get_app_dir() -> Path:
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def parse_version(text):
    if not text:
        return None
    t = str(text).strip()
    if t[:1] in ('v', 'V'):
        t = t[1:]
    parts = t.split('.')
    if len(parts) != 3:
        return None
    try:
        nums = tuple(int(p) for p in parts)
    except ValueError:
        return None
    if any(n < 0 for n in nums):
        return None
    return nums


def is_newer(remote_tag, local_version) -> bool:
    r = parse_version(remote_tag)
    l = parse_version(local_version)
    if r is None or l is None:
        return False
    return r > l


def _urlopen(req, timeout=30):
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except Exception as e:
        if 'CERTIFICATE' in str(e).upper() or isinstance(e, ssl.SSLError):
            ctx = ssl._create_unverified_context()
            return urllib.request.urlopen(req, timeout=timeout, context=ctx)
        raise


def sha256_file(path, chunk_size=1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def fetch_latest_release(repo, timeout=20):
    url = f'https://api.github.com/repos/{repo}/releases/latest'
    req = urllib.request.Request(url, headers={
        'User-Agent': 'Lumina-Updater/1.0',
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
    })
    with _urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode('utf-8'))


def download_file(url, dest, progress_cb=None, timeout=60):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={'User-Agent': 'Lumina-Updater/1.0'})
    with _urlopen(req, timeout=timeout) as resp:
        total = int(resp.headers.get('Content-Length') or 0)
        done = 0
        with open(dest, 'wb') as f:
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress_cb:
                    try:
                        progress_cb(done, total)
                    except Exception:
                        pass
    return dest


def extract_zip_safe(zip_path, dest_dir):
    dest = Path(dest_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename.replace('\\', '/')
            target = (dest / name).resolve()
            try:
                target.relative_to(dest)
            except ValueError:
                raise UpdateError(f'Path tidak aman di arsip delta: {info.filename}')
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, 'wb') as out:
                shutil.copyfileobj(src, out)


# ============================================================
# Delta manifest
# ============================================================

def manifest_changed_entries(app_dir, manifest):
    """Bandingkan isi folder aplikasi dengan manifest. Return daftar entry yang berubah."""
    app_dir = Path(app_dir)
    changed = []
    for ent in (manifest.get('files') or []):
        rel = str(ent.get('path') or '').replace('\\', '/')
        if not rel:
            continue
        p = app_dir / rel
        try:
            same = (
                p.exists()
                and p.stat().st_size == int(ent.get('size', -1))
                and sha256_file(p) == ent.get('sha256')
            )
        except Exception:
            same = False
        if not same:
            changed.append(ent)
    return changed


def prepare_delta_staging(app_dir, manifest, delta_zip_path, staging_dir):
    """Ekstrak zip delta ke staging & validasi hash file yang berubah.
    Return plan dict: {'staging_dir', 'files', 'removed'}."""
    app_dir = Path(app_dir)
    staging_dir = Path(staging_dir)
    delta_zip_path = Path(delta_zip_path)

    with zipfile.ZipFile(delta_zip_path) as zf:
        zip_names = {n.replace('\\', '/') for n in zf.namelist() if not n.endswith('/')}

    changed = manifest_changed_entries(app_dir, manifest)
    changed_paths = [str(e.get('path') or '').replace('\\', '/') for e in changed]
    missing = [p for p in changed_paths if p not in zip_names]
    if missing:
        raise DeltaUnavailable('Delta tidak lengkap untuk file: ' + ', '.join(missing[:5]))

    extract_zip_safe(delta_zip_path, staging_dir)

    for ent in changed:
        rel = str(ent.get('path') or '').replace('\\', '/')
        staged = staging_dir / rel
        if not staged.exists() or sha256_file(staged) != ent.get('sha256'):
            raise DeltaUnavailable(f'Hash delta tidak cocok: {rel}')

    removed = []
    delta_info = manifest.get('delta') or {}
    for rel in (delta_info.get('removed') or []):
        rel = str(rel).replace('\\', '/')
        if not rel or rel.startswith('/') or '..' in rel.split('/'):
            continue
        removed.append(rel)

    return {
        'staging_dir': str(staging_dir),
        'files': changed_paths,
        'removed': removed,
    }


# ============================================================
# Helper PowerShell untuk menerapkan file setelah aplikasi keluar
# ============================================================

def _ps_quote(s) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def launch_apply_helper(app_dir, staging_dir, files, removed, pid=None, cleanup_dir=None):
    """Tulis & jalankan script PowerShell yang menunggu proses ini keluar,
    menyalin file staging ke folder aplikasi, menghapus file lama, lalu membuka Lumina."""
    app_dir = str(Path(app_dir).resolve())
    staging_dir = str(Path(staging_dir).resolve())
    cleanup_dir = str(Path(cleanup_dir).resolve()) if cleanup_dir else staging_dir
    pid = int(pid or os.getpid())
    script_path = Path(tempfile.gettempdir()) / f'lumina_apply_update_{pid}.ps1'

    file_list = ',\n'.join('    ' + _ps_quote(f) for f in files) or '    '
    removed_list = ',\n'.join('    ' + _ps_quote(f) for f in removed) or '    '

    script = f"""$ErrorActionPreference = 'SilentlyContinue'
$appDir = {_ps_quote(app_dir)}
$staging = {_ps_quote(staging_dir)}
$cleanup = {_ps_quote(cleanup_dir)}
$targetPid = {pid}
while (Get-Process -Id $targetPid -ErrorAction SilentlyContinue) {{
    Start-Sleep -Milliseconds 300
}}
$files = @(
{file_list}
)
foreach ($rel in $files) {{
    if (-not $rel) {{ continue }}
    $src = Join-Path $staging $rel
    $dst = Join-Path $appDir $rel
    $parent = Split-Path -Parent $dst
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {{
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }}
    Copy-Item -LiteralPath $src -Destination $dst -Force -Recurse
}}
$removed = @(
{removed_list}
)
foreach ($rel in $removed) {{
    if (-not $rel) {{ continue }}
    $dst = Join-Path $appDir $rel
    Remove-Item -LiteralPath $dst -Force -Recurse
}}
Start-Sleep -Milliseconds 400
Start-Process -FilePath (Join-Path $appDir 'Lumina.exe')
Start-Sleep -Milliseconds 500
Remove-Item -LiteralPath $staging -Recurse -Force
Remove-Item -LiteralPath $cleanup -Recurse -Force
Remove-Item -LiteralPath $PSCommandPath -Force
"""
    script_path.write_text(script, encoding='utf-8-sig')

    creationflags = 0
    if sys.platform.startswith('win'):
        creationflags = (getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
                         | getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    subprocess.Popen(
        ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
         '-WindowStyle', 'Hidden', '-File', str(script_path)],
        close_fds=True,
        creationflags=creationflags,
    )
    return script_path


# ============================================================
# Dialog progress
# ============================================================

class _ProgressDialog(QDialog):
    def __init__(self, parent, title_text, message=''):
        super().__init__(parent)
        self.setWindowTitle('Update Lumina')
        self.setModal(True)
        self.setFixedWidth(470)
        try:
            self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        except Exception:
            pass
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)
        lay.addWidget(StrongBodyLabel(title_text, self))
        self.msg_label = BodyLabel(message, self)
        self.msg_label.setWordWrap(True)
        lay.addWidget(self.msg_label)
        self.bar = QProgressBar(self)
        self.bar.setTextVisible(True)
        self.bar.setRange(0, 0)
        lay.addWidget(self.bar)

    def set_progress(self, done, total):
        if total and total > 0:
            self.bar.setRange(0, int(total))
            self.bar.setValue(min(int(done), int(total)))
            self.bar.setFormat(f'{done / (1024 * 1024):.1f} / {total / (1024 * 1024):.1f} MB')
        else:
            self.bar.setRange(0, 0)

    def set_message(self, text):
        self.msg_label.setText(text)


# ============================================================
# Alur pengecekan & update
# ============================================================

_busy = False


def check_for_updates(parent=None, manual=False):
    """Cek update di background thread. `parent` untuk dialog Qt."""
    global _busy
    if _busy:
        if manual:
            QMessageBox.information(parent, 'Cek Update', 'Pemeriksaan update sedang berjalan.')
        return
    repo = repo_slug()
    if not repo:
        if manual:
            QMessageBox.information(
                parent, 'Cek Update',
                'Info repositori belum dikonfigurasi.\n\n'
                'Update otomatis hanya aktif pada build resmi dari GitHub Actions.')
        return

    _busy = True

    def worker():
        try:
            rel = fetch_latest_release(repo)
            tag = str(rel.get('tag_name', ''))
            if not is_newer(tag, current_version()):
                ui_call(lambda: _after_check(False, None, parent, manual, tag))
                return
            assets = {}
            for a in rel.get('assets', []):
                name = a.get('name')
                url = a.get('browser_download_url')
                if name and url:
                    assets[name] = url
            payload = (rel, tag, assets)
            ui_call(lambda: _after_check(True, payload, parent, manual, tag))
        except Exception as e:
            err = str(e)
            ui_call(lambda: _after_check(False, None, parent, manual, '', error=err))

    threading.Thread(target=worker, daemon=True).start()


def _after_check(has_update, payload, parent, manual, tag, error=''):
    global _busy
    if error:
        _busy = False
        if manual:
            QMessageBox.warning(parent, 'Cek Update', f'Gagal memeriksa update:\n{error}')
        return
    if not has_update:
        _busy = False
        if manual:
            QMessageBox.information(
                parent, 'Cek Update',
                f'Lumina sudah versi terbaru (v{current_version()}).')
        return

    rel, tag, assets = payload
    new_ver = str(tag).lstrip('vV')
    notes = (rel.get('body') or '').strip()
    lines = [
        f'Versi baru Lumina v{new_ver} tersedia.',
        f'Versi terpasang: v{current_version()}',
        '',
    ]
    if notes:
        short_notes = notes if len(notes) <= 900 else notes[:900] + '\n...'
        lines.append(short_notes)
        lines.append('')
    lines.append('Perbarui sekarang?')

    reply = QMessageBox.question(
        parent, 'Update Tersedia', '\n'.join(lines),
        QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
    if reply != QMessageBox.Yes:
        _busy = False
        return

    _start_update(parent, new_ver, assets)


def _start_update(parent, new_ver, assets):
    flavor = current_flavor()
    app_dir = get_app_dir()
    progress = _ProgressDialog(
        parent, f'Memperbarui ke v{new_ver}', 'Menyiapkan pembaruan...')
    progress.show()

    def worker():
        root = Path(tempfile.mkdtemp(prefix='lumina_update_'))

        def on_progress(done, total):
            ui_call(lambda: progress.set_progress(done, total))

        def set_msg(text):
            ui_call(lambda: progress.set_message(text))

        try:
            manifest_url = assets.get(f'manifest-{flavor}.json')
            delta_prepared = None

            if manifest_url:
                set_msg('Mengunduh manifest...')
                manifest_path = root / 'manifest.json'
                download_file(manifest_url, manifest_path, timeout=30)
                manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
                delta_info = manifest.get('delta') or {}
                delta_asset = delta_info.get('asset')
                delta_url = assets.get(delta_asset) if delta_asset else None
                from_ver = str(delta_info.get('from_version') or '')
                if delta_url and delta_info.get('sha256') and from_ver == current_version():
                    set_msg('Mengunduh update delta...')
                    delta_zip = root / 'delta.zip'
                    download_file(delta_url, delta_zip, progress_cb=on_progress, timeout=120)
                    if sha256_file(delta_zip) != delta_info.get('sha256'):
                        raise DeltaUnavailable('Hash zip delta tidak cocok.')
                    set_msg('Menyiapkan file pembaruan...')
                    staging = root / 'staging'
                    plan = prepare_delta_staging(app_dir, manifest, delta_zip, staging)
                    if not plan['files'] and not plan['removed']:
                        raise UpdateError('Tidak ada file yang perlu diperbarui.')
                    delta_prepared = (root, plan)
                else:
                    raise DeltaUnavailable('Delta untuk versi terpasang tidak tersedia.')

            if delta_prepared is None:
                raise DeltaUnavailable('Delta tidak tersedia.')

            root_dir, plan = delta_prepared
            ui_call(lambda: _finish_with_delta(parent, progress, root_dir, plan, new_ver))

        except DeltaUnavailable as e_delta:
            # Fallback: unduh installer penuh dan jalankan silent
            try:
                set_msg('Mengunduh installer penuh...')
                installer_name = f'Lumina-Setup-v{new_ver}-{flavor}.exe'
                installer_url = assets.get(installer_name)
                if not installer_url:
                    raise UpdateError(
                        f'{e_delta}\nAsset installer {installer_name} tidak ditemukan di rilis.')
                installer_path = root / installer_name
                download_file(installer_url, installer_path, progress_cb=on_progress, timeout=300)
                ui_call(lambda: _finish_with_installer(progress, installer_path, root))
            except Exception as e2:
                err = str(e2)
                ui_call(lambda: _fail_update(progress, root, err))
        except Exception as e:
            err = str(e)
            ui_call(lambda: _fail_update(progress, root, err))

    threading.Thread(target=worker, daemon=True).start()


def _fail_update(progress, root, msg):
    global _busy
    _busy = False
    try:
        progress.close()
    except Exception:
        pass
    try:
        shutil.rmtree(root, ignore_errors=True)
    except Exception:
        pass
    QMessageBox.critical(progress.parent(), 'Update Gagal', f'Gagal memperbarui Lumina:\n{msg}')


def launch_installer_helper(app_dir, installer_path, pid=None, cleanup_dir=None):
    """Tulis & jalankan script PowerShell yang menunggu proses ini benar-benar keluar
    (melepas AppMutex & lock file), menjalankan installer Inno Setup secara silent
    sampai selesai, membuka kembali Lumina, lalu membersihkan file sementara."""
    app_dir = str(Path(app_dir).resolve())
    installer_path = str(Path(installer_path).resolve())
    cleanup_dir = str(Path(cleanup_dir).resolve()) if cleanup_dir else str(Path(installer_path).parent)
    pid = int(pid or os.getpid())
    script_path = Path(tempfile.gettempdir()) / f'lumina_install_update_{pid}.ps1'
    log_path = Path(tempfile.gettempdir()) / f'lumina_installer_update_{pid}.log'

    script = f"""$ErrorActionPreference = 'Continue'
$appDir = {_ps_quote(app_dir)}
$installer = {_ps_quote(installer_path)}
$cleanup = {_ps_quote(cleanup_dir)}
$logFile = {_ps_quote(str(log_path))}
$targetPid = {pid}

while (Get-Process -Id $targetPid -ErrorAction SilentlyContinue) {{
    Start-Sleep -Milliseconds 300
}}
Start-Sleep -Milliseconds 600

$argsList = @(
    '/SP-',
    '/VERYSILENT',
    '/SUPPRESSMSGBOXES',
    '/NORESTART',
    '/CLOSEAPPLICATIONS',
    ('/LOG="' + $logFile + '"')
)
$exitCode = -1
try {{
    $proc = Start-Process -FilePath $installer -ArgumentList $argsList -Wait -PassThru
    $exitCode = $proc.ExitCode
}} catch {{
    $errMsg = $_.Exception.Message
    Add-Type -AssemblyName System.Windows.Forms -ErrorAction SilentlyContinue
    [System.Windows.Forms.MessageBox]::Show(
        "Gagal menjalankan installer Lumina:`n$errMsg",
        'Update Lumina Gagal'
    ) | Out-Null
}}

$exe = Join-Path $appDir 'Lumina.exe'
if ($exitCode -eq 0) {{
    Start-Sleep -Milliseconds 400
    if (Test-Path -LiteralPath $exe) {{
        Start-Process -FilePath $exe
    }}
    Remove-Item -LiteralPath $cleanup -Recurse -Force -ErrorAction SilentlyContinue
}} elseif ($exitCode -ne -1) {{
    Add-Type -AssemblyName System.Windows.Forms -ErrorAction SilentlyContinue
    [System.Windows.Forms.MessageBox]::Show(
        "Installer Lumina gagal (kode keluar: $exitCode).`nLog: $logFile",
        'Update Lumina Gagal'
    ) | Out-Null
}}

Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
"""
    script_path.write_text(script, encoding='utf-8-sig')

    creationflags = 0
    if sys.platform.startswith('win'):
        creationflags = (getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
                         | getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    subprocess.Popen(
        ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
         '-WindowStyle', 'Hidden', '-File', str(script_path)],
        close_fds=True,
        creationflags=creationflags,
    )
    return script_path


def _finish_with_installer(progress, installer_path, root):
    global _busy
    _busy = False
    try:
        progress.close()
    except Exception:
        pass
    try:
        launch_installer_helper(
            get_app_dir(), installer_path,
            pid=os.getpid(), cleanup_dir=root)
    except Exception as e:
        QMessageBox.critical(None, 'Update Gagal', f'Gagal menyiapkan installer:\n{e}')
        return
    QMessageBox.information(
        progress.parent(), 'Update Siap',
        'Lumina akan ditutup, diperbarui, lalu dibuka kembali otomatis.')
    QTimer.singleShot(400, QApplication.instance().quit)


def _finish_with_delta(parent, progress, root, plan, new_ver):
    global _busy
    _busy = False
    try:
        progress.close()
    except Exception:
        pass
    try:
        launch_apply_helper(
            get_app_dir(), plan['staging_dir'], plan['files'], plan['removed'],
            pid=os.getpid(), cleanup_dir=root)
    except Exception as e:
        QMessageBox.critical(parent, 'Update Gagal', f'Gagal menyiapkan helper update:\n{e}')
        return
    QMessageBox.information(
        parent, 'Update Siap',
        f'Lumina akan ditutup, diperbarui ke v{new_ver}, lalu dibuka kembali otomatis.')
    QTimer.singleShot(400, QApplication.instance().quit)
