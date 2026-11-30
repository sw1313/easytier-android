"""Resolve the Android workspace once before the Nightly architecture builds."""

import argparse
import hashlib
import re
import subprocess
import tempfile
import tomllib
import zipfile
from pathlib import Path


def restore_published_lock(workspace, version):
    if not re.fullmatch(r'[0-9A-Za-z.-]+', version):
        raise ValueError('Invalid Nightly version')
    archive_name = f'EasyTier-Android-{version}-source.zip'
    with tempfile.TemporaryDirectory() as directory:
        subprocess.run([
            'gh', 'release', 'download', f'core-v{version}', '--pattern', archive_name,
            '--dir', directory,
        ], check=True)
        with zipfile.ZipFile(Path(directory) / archive_name) as archive:
            data = archive.read(f'easytier-android-{version}/nightly/Cargo.lock')
    (workspace / 'Cargo.lock').write_bytes(data)
    print(f'Using tested Android dependency lock from {version}', flush=True)


def resolve(workspace):
    lock = workspace / 'Cargo.lock'
    packages = tomllib.loads(lock.read_text(encoding='utf-8'))['package']
    locked = {(p['name'], p['version']) for p in packages if 'source' in p}
    updates = []
    while True:
        args = [arg for spec in updates for arg in ('-p', spec)] or ['--workspace']
        result = subprocess.run(
            ['cargo', '+1.95.0', 'update', '--color', 'never', *args], cwd=workspace,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding='utf-8', errors='replace',
        )
        print(result.stdout, end='', flush=True)
        if result.returncode == 0:
            print('Resolved Android dependency lock SHA-256:', hashlib.sha256(lock.read_bytes()).hexdigest())
            return

        # Only unlock an existing package identified by Cargo's version conflict.
        conflict = re.search(r'error: failed to select a version for `([\w-]+)`', result.stdout)
        selected = re.search(r'previously selected package `([\w-]+) v([^\s`]+)`', result.stdout)
        if not (conflict and selected and conflict[1] == selected[1] and selected.groups() in locked):
            raise SystemExit(result.returncode)
        spec = f'{selected[1]}@{selected[2]}'
        if spec in updates:
            raise SystemExit(result.returncode)
        updates.append(spec)
        print('Retrying Cargo resolution with targeted updates:', ', '.join(updates), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=Path('nightly'))
    parser.add_argument('--previous-version')
    args = parser.parse_args()
    if args.previous_version:
        restore_published_lock(args.workspace, args.previous_version)
    resolve(args.workspace)
