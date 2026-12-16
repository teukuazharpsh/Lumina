#!/usr/bin/env python3
"""Buat delta zip berisi hanya file yang berubah dari rilis sebelumnya."""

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
    ap.add_argument('--current-dir', required=True, help='Folder build versi baru (dist/Lumina)')
    ap.add_argument('--current-version', required=True)
    ap.add_argument('--prev-dir', required=True, help='Folder aplikasi versi sebelumnya (hasil extract)')
    ap.add_argument('--prev-manifest', required=True, help='manifest-<flavor>.json rilis sebelumnya')
    ap.add_argument('--prev-version', required=True)
    ap.add_argument('--flavor', required=True, choices=['lite', 'full'])
    ap.add_argument('--out-dir', required=True)
    args = ap.parse_args()

    current_dir = Path(args.current_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    prev_manifest = json.loads(Path(args.prev_manifest).read_text(encoding='utf-8'))
    prev_map = {}
    for ent in (prev_manifest.get('files') or []):
        rel = str(ent.get('path') or '').replace('\\', '/')
        if rel:
            prev_map[rel] = (int(ent.get('size', -1)), str(ent.get('sha256', '')))

    current_files = {}
    for p in sorted(current_dir.rglob('*')):
        if p.is_file():
            rel = p.relative_to(current_dir).as_posix()
            current_files[rel] = (p, p.stat().st_size, sha256_file(p))

    changed = []
    for rel, (p, size, digest) in current_files.items():
        prev = prev_map.get(rel)
        if prev is None or prev[0] != size or prev[1] != digest:
            changed.append((rel, p))

    removed = sorted(set(prev_map.keys()) - set(current_files.keys()))

    delta_name = (f'Lumina-delta-v{args.prev_version}'
                  f'-to-v{args.current_version}-{args.flavor}.zip')
    delta_path = out_dir / delta_name
    with zipfile.ZipFile(delta_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for rel, p in changed:
            zf.write(p, rel)

    meta = {
        'from_version': args.prev_version,
        'asset': delta_name,
        'sha256': sha256_file(delta_path),
        'size': delta_path.stat().st_size,
        'removed': removed,
    }
    meta_path = out_dir / f'delta-meta-{args.flavor}.json'
    meta_path.write_text(json.dumps(meta, indent=2), encoding='utf-8')

    print(f'[delta] {delta_name}: {len(changed)} changed, {len(removed)} removed, '
          f'{delta_path.stat().st_size} bytes')
    if changed:
        for rel, _p in changed[:20]:
            print('  changed:', rel)
        if len(changed) > 20:
            print(f'  ... +{len(changed) - 20} lainnya')


if __name__ == '__main__':
    main()
