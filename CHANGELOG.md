# Changelog

Semua perubahan penting pada Lumina dicatat di file ini.
Format mengikuti [Keep a Changelog](https://keepachangelog.com/id/1.1.0/).

## [Unreleased]

### Added

- Halaman **Browser** mini (QtWebEngine): banyak tab yang bisa ditambah terus, URL tiap tab dipulihkan saat aplikasi dibuka lagi, login/cookie tersimpan, unduhan ke folder pilihan, serta izin situs (mikrofon/kamera) dengan konfirmasi.

## [1.0.3] - 2026-12-16

### Changed

- Build GitHub Actions membundel `credentials.json` dari repository secret `GOOGLE_CREDENTIALS_JSON` ke dalam `.exe`, sehingga pengguna tidak perlu menaruh file kredensial secara manual. Build tetap berjalan normal bila secret kosong.

## [1.0.2] - 2026-12-16

### Changed

- Preview PDF memakai **QtPdf** (modul bawaan PySide6, khusus build Full) — dependensi PyMuPDF dihapus.
- Upload Google Drive memakai OAuth2 + REST Google Drive berbasis `urllib` (stdlib) — dependensi Google API client dihapus.

## [1.0.1] - 2026-12-16

### Changed

- Build **Lite** lebih ramping: modul, terjemahan, plugin, dan resource Qt yang tidak terpakai dipangkas dari paket PyInstaller.

## [1.0.0] - 2026-12-16

### Added

- Rilis publik pertama Lumina sebagai aplikasi desktop Windows (PySide6 + Fluent Widgets).
- Folder Explorer dengan lazy loading, auto-sync, pencarian, rename/hapus, dan salin struktur folder.
- Preview file: kode (syntax highlighting), gambar (zoom), PDF, dan CSV.
- Spreadsheet Viewer (export CSV publik) dengan auto-refresh.
- Upload file/gambar ke Google Drive via OAuth2.
- Halaman Tugas & Catatan dengan papan status/riwayat tugas, To Do List, dan pembaca berita RSS.
- Tema Terang / Gelap / Ikuti Sistem.
- Auto-update dari GitHub Releases (delta + fallback installer) dan installer Inno Setup per-user.

### Fixed

- Data sheet `Tugas` dan `ToDoList` diambil lewat endpoint export CSV agar tidak terkena cache basi.
