"""Select the compiler and resolve one Android channel before its architecture builds."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
import tomllib
import zipfile
from pathlib import Path


def restore_published_lock(workspace, channel, version):
    if not re.fullmatch(r'[0-9A-Za-z.-]+', version):
        raise ValueError('Invalid published core version')
    if ('-nightly.' in version) != (channel == 'nightly') or ('-custom.' in version) != (channel == 'custom'):
        raise ValueError('Previous core version belongs to a different channel')
    archive_name = f'EasyTier-Android-{version}-source.zip'
    with tempfile.TemporaryDirectory() as directory:
        subprocess.run([
            'gh', 'release', 'download', f'core-v{version}', '--pattern', archive_name,
            '--dir', directory,
        ], check=True)
        with zipfile.ZipFile(Path(directory) / archive_name) as archive:
            path = f'easytier-android-{version}/{channel}/Cargo.lock'
            # Stable update workspaces were previously stored at the archive root.
            if channel == 'stable' and path not in archive.namelist():
                path = f'easytier-android-{version}/Cargo.lock'
            data = archive.read(path)
    (workspace / 'Cargo.lock').write_bytes(data)
    print(f'Using tested Android dependency lock from {version}', flush=True)


ANDROID_TARGETS = ('aarch64-linux-android', 'armv7-linux-androideabi', 'x86_64-linux-android')


def version(value):
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]+){0,2}', value):
        raise ValueError(f'Expected an official numeric Rust release, got {value!r}')
    parts = [int(n) for n in value.split('.')]
    return tuple(parts + [0] * (3 - len(parts)))


def source_requirements(workspace):
    yield tomllib.loads((workspace / 'rust-toolchain.toml').read_text())['toolchain']['channel']
    core = workspace / 'core'
    for filename in ('rust-toolchain.toml', 'rust-toolchain'):
        path = core / filename
        if path.exists():
            raw = path.read_text().strip()
            channel = tomllib.loads(raw)['toolchain']['channel'] if filename.endswith('.toml') or raw.startswith('[') else raw
            if channel != 'stable':
                yield channel
            break
    for manifest in (workspace / 'Cargo.toml', core / 'Cargo.toml'):
        data = tomllib.loads(manifest.read_text(encoding='utf-8'))
        for package in (data.get('package', {}), data.get('workspace', {}).get('package', {})):
            if isinstance(package.get('rust-version'), str):
                yield package['rust-version']


def install(required):
    exact = '.'.join(map(str, required))
    subprocess.run(['rustup', 'toolchain', 'install', exact, '--profile', 'minimal', '--no-self-update'], check=True)
    print('Using Rust', exact, flush=True)
    return exact


def android_rust_requirement(workspace, compiler):
    cargo = ['cargo', '+' + compiler]
    target_args = [arg for target in ANDROID_TARGETS for arg in ('--target', target)]
    tree = subprocess.check_output(cargo + [
        'tree', '--locked', '-p', 'easytier-material-native', '--edges', 'normal,build',
        '--prefix', 'none', '--format', '{p}', *target_args,
    ], cwd=workspace, text=True, encoding='utf-8')
    used = {tuple(line.split()[:2]) for line in tree.splitlines()}
    metadata = json.loads(subprocess.check_output(cargo + [
        'metadata', '--locked', '--format-version', '1',
    ], cwd=workspace))
    return max((version(p['rust_version']) for p in metadata['packages']
                if p['rust_version'] and (p['name'], 'v' + p['version']) in used), default=version(compiler))


def conflicting_locked_spec(message, locked, attempted):
    conflict = re.search(r'error: failed to select a version for `([\w-]+)`', message)
    selected = re.search(r'previously selected package `([\w-]+) v([^\s`]+)`', message)
    if not (conflict and selected and conflict[1] == selected[1]):
        return None
    candidates = [selected.groups()]
    # Cargo can select a newly required version while a transitive dependency
    # remains locked to an older one. Unlock that named, explicitly locked
    # version rather than retrying the already-unlocked newly selected version.
    candidates.extend((conflict[1], value) for value in
                      re.findall(r'\(locked to ([^\s)]+)\)', message))
    for name, value in candidates:
        spec = f'{name}@{value}'
        if (name, value) in locked and spec not in attempted:
            return spec
    return None


def resolve(workspace, compiler):
    lock = workspace / 'Cargo.lock'
    packages = tomllib.loads(lock.read_text(encoding='utf-8'))['package']
    locked = {(p['name'], p['version']) for p in packages if 'source' in p}
    updates = []
    while True:
        args = [arg for spec in updates for arg in ('-p', spec)] or ['--workspace']
        result = subprocess.run(
            ['cargo', '+' + compiler, 'update', '--color', 'never', *args], cwd=workspace,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding='utf-8', errors='replace',
        )
        print(result.stdout, end='', flush=True)
        if result.returncode == 0:
            print('Resolved Android dependency lock SHA-256:', hashlib.sha256(lock.read_bytes()).hexdigest())
            return

        # Only unlock an existing package identified by Cargo's version conflict.
        spec = conflicting_locked_spec(result.stdout, locked, updates)
        if spec is None:
            raise SystemExit(result.returncode)
        updates.append(spec)
        print('Retrying Cargo resolution with targeted updates:', ', '.join(updates), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel', choices=('stable', 'nightly', 'custom'), required=True)
    parser.add_argument('--workspace', type=Path)
    parser.add_argument('--previous-version')
    parser.add_argument('--previous-rust')
    args = parser.parse_args()
    if args.workspace is None:
        args.workspace = Path(args.channel)
    if args.previous_version:
        restore_published_lock(args.workspace, args.channel, args.previous_version)
    required = max(map(version, source_requirements(args.workspace)))
    if args.previous_rust:
        required = max(required, version(args.previous_rust))
    while True:
        compiler = install(required)
        resolve(args.workspace, compiler)
        dependency_minimum = android_rust_requirement(args.workspace, compiler)
        if dependency_minimum <= required:
            break
        required = dependency_minimum
    if 'GITHUB_OUTPUT' in os.environ:
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
            print('toolchain=' + compiler, file=output)
