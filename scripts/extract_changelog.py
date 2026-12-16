#!/usr/bin/env python3
"""Ambil section changelog untuk satu versi dari CHANGELOG.md sebagai catatan rilis."""

import argparse
import re
from pathlib import Path


def extract_section(text: str, version: str) -> str:
    """Kembalikan isi section `## [version]` sampai heading `##` berikutnya."""
    heading = re.compile(r'^##\s+\[?v?' + re.escape(version) + r'\]?(?:\s|$)')
    next_heading = re.compile(r'^##\s')
    lines = text.splitlines()
    result = []
    capturing = False
    for line in lines:
        if capturing:
            if next_heading.match(line):
                break
            result.append(line)
        elif heading.match(line.strip()):
            capturing = True
    return '\n'.join(result).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--version', required=True, help='Versi yang sedang dirilis, mis. 1.0.4')
    ap.add_argument('--file', default='CHANGELOG.md', help='Path file changelog')
    ap.add_argument('--out', required=True, help='File output catatan rilis')
    ap.add_argument('--tag', default='', help='Tag rilis, mis. v1.0.4')
    ap.add_argument('--prev-tag', default='', help='Tag rilis sebelumnya (opsional)')
    ap.add_argument('--repo', default='', help='owner/repo GitHub (opsional)')
    args = ap.parse_args()

    changelog_path = Path(args.file)
    section = ''
    if changelog_path.exists():
        section = extract_section(changelog_path.read_text(encoding='utf-8'), args.version)

    if not section:
        section = (
            f'## Perubahan\n\n'
            f'- Rilis Lumina v{args.version}. Belum ada entri changelog khusus untuk versi ini; '
            f'lihat riwayat perubahan pada tautan di bawah.'
        )
        print(f'[changelog] Section untuk v{args.version} tidak ditemukan, memakai catatan fallback.')
    else:
        print(f'[changelog] Section v{args.version} diambil dari {changelog_path}.')

    tag = args.tag or f'v{args.version}'
    if args.repo and args.prev_tag:
        section += (
            f'\n\n**Full Changelog**: '
            f'https://github.com/{args.repo}/compare/{args.prev_tag}...{tag}'
        )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(section + '\n', encoding='utf-8')
    print(f'[changelog] Catatan rilis ditulis ke {out_path} ({len(section)} karakter).')


if __name__ == '__main__':
    main()
