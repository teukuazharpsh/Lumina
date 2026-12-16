#!/usr/bin/env python3
"""Buat manifest-<flavor>.json + zip seluruh file aplikasi untuk rilis Lumina."""

import argparse
import hashlib
import json
import zipfile
from pathlib import Path


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(chunk_size), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--app-dir', required=True, help='Folder hasil build (dist/Lumina)')
    ap.add_argument('--flavor', required=True, choices=['lite', 'full'])
    ap.add_argument('--version', required=True)
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--delta-meta', default='', help='Opsional: file JSON metadata delta')
    args = ap.parse_args()

    app_dir = Path(args.app_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    files = []
    full_zip_path = out_dir / f'Lumina-files-v{args.version}-{args.flavor}.zip'
    with zipfile.ZipFile(full_zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(app_dir.rglob('*')):
            if not path.is_file():
                continue
            rel = path.relative_to(app_dir).as_posix()
            files.append({
                'path': rel,
                'size': path.stat().st_size,
                'sha256': sha256_file(path),
            })
            zf.write(path, rel)

    manifest = {
        'version': args.version,
        'flavor': args.flavor,
        'files': files,
    }

    if args.delta_meta:
        meta_path = Path(args.delta_meta)
        if meta_path.exists():
            manifest['delta'] = json.loads(meta_path.read_text(encoding='utf-8'))

    manifest_path = out_dir / f'manifest-{args.flavor}.json'
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')

    print(f'[manifest] {len(files)} files -> {manifest_path}')
    print(f'[full-zip] {full_zip_path} ({full_zip_path.stat().st_size} bytes)')


if __name__ == '__main__':
    main()
