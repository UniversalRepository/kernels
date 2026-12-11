# SPDX-License-Identifier: MIT
import json
import subprocess
import sys
from pathlib import Path

from ukern import ROOT, matrix, save


def select(before, after):
    rows = matrix()['include']
    if not before or set(before) == {'0'}:
        return rows
    exists = subprocess.run(['git', '-C', str(ROOT), 'cat-file', '-e', before + '^{commit}'], capture_output=True)
    if exists.returncode:
        return rows
    paths = subprocess.check_output(['git', '-C', str(ROOT), 'diff', '--no-renames', '--name-only', '-z', before, after]).decode().split('\0')
    return [r for r in rows if any(
        p in ('Containerfile', 'targets.toml', 'ukern', '.github/workflows/build.yml') or
        p.startswith(f'kernels/{r["kernel"]}/') or
        (p.startswith('src/') and p not in ('src/upstream.py', 'src/package-commits.sh')) or
        (p.startswith(f'backends/{r["backend"]}/') and not p.endswith('/packages.sh'))
        for p in paths)]


if __name__ == '__main__':
    rows = select(*sys.argv[1:3])
    save(Path('plan.json'), {'include': rows})
    print(json.dumps({'include': rows}))
