#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request

from ukern import ROOT, load, require


def api(path):
    return json.loads(subprocess.check_output(['gh', 'api', path], text=True))


def download(url, algorithm='sha256', destination=None):
    digest = hashlib.new(algorithm)
    with urllib.request.urlopen(url, timeout=120) as response:
        while chunk := response.read(1024 * 1024):
            digest.update(chunk)
            if destination is not None:
                destination.write(chunk)
    return digest.hexdigest()


def version_key(version):
    match = re.fullmatch(r'(\d+)\.(\d+)(?:\.(\d+))?\+(?:zen|cachyos)(\d+)', version)
    require(match, f'unsupported version: {version}')
    return tuple(int(n or 0) for n in match.groups())


def latest(repository, pattern):
    candidates = []
    for release in api(f'repos/{repository}/releases?per_page=100'):
        match = re.fullmatch(pattern, release['tag_name'])
        if match and not release['draft'] and not release['prerelease']:
            candidates.append((tuple(int(n or 0) for n in match.groups()), release))
    require(candidates, f'no stable release found for {repository}')
    return max(candidates, key=lambda item: item[0])[1]


def raw(repository, ref, path):
    return f'https://raw.githubusercontent.com/{repository}/{ref}/{path}'


def commit(repository, path):
    rows = api(f'repos/{repository}/commits?path={path}&per_page=1')
    require(rows, f'no upstream history for {repository}/{path}')
    return rows[0]['sha']


def patch_check(archive, patches, directory):
    wanted = {'Makefile'}
    for patch in patches:
        wanted.update(re.findall(r'^--- a/(.+)$', patch.read_text(), re.M))
    with tarfile.open(archive, 'r|gz') as tar:
        for member in tar:
            path = Path(member.name.partition('/')[2])
            if str(path) not in wanted:
                continue
            require(member.isfile() and not path.is_absolute() and '..' not in path.parts, 'unsafe source archive member')
            target = directory / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(member) as source, target.open('wb') as destination:
                shutil.copyfileobj(source, destination)
    require((directory / 'Makefile').is_file(), 'source archive lacks Makefile')
    for patch in patches:
        if patch.name == 'znver5.patch' and re.search(r'^config MZEN5$', (directory / 'arch/x86/Kconfig.cpu').read_text(), re.M):
            continue
        subprocess.run(['patch', '--batch', '--forward', '-p1', '-F0', '-d', str(directory), '-i', str(patch)], check=True)


def candidate(kernel, current, directory):
    if kernel == 'zen':
        release = latest('zen-kernel/zen-kernel', r'v(\d+)\.(\d+)(?:\.(\d+))?-zen(\d+)')
        tag = release['tag_name']
        version = tag[1:].replace('-zen', '+zen')
        source = f'https://github.com/zen-kernel/zen-kernel/archive/{tag}.tar.gz'
    elif kernel == 'cachyos':
        release = latest('CachyOS/linux', r'cachyos-(\d+)\.(\d+)(?:\.(\d+))?-(\d+)')
        tag = release['tag_name']
        base, upstream_revision = tag.removeprefix('cachyos-').rsplit('-', 1)
        version = f'{base}+cachyos{upstream_revision}'
        source = next((a['browser_download_url'] for a in release['assets'] if a['name'] == tag + '.tar.gz'), None)
        require(source, f'missing source archive for {tag}')
    else:
        raise ValueError(f'no upstream updater for {kernel}')
    base_version, suffix = version.split('+')
    version = base_version + ('.0' if base_version.count('.') == 1 else '') + '+' + suffix
    if version_key(version) <= version_key(current['version']):
        print(f'{kernel}: already at {current["version"]}')
        return None
    changes = dict(version=version, revision=1, source_url=source)
    patches = []
    if kernel == 'cachyos':
        config_ref = commit('CachyOS/linux-cachyos', 'linux-cachyos')
        pkgbuild = urllib.request.urlopen(raw('CachyOS/linux-cachyos', config_ref, 'linux-cachyos/PKGBUILD'), timeout=60).read().decode()
        def value(key):
            match = re.search(rf'^{re.escape(key)}=([0-9.]+)$', pkgbuild, re.M)
            require(match, f'unsupported upstream PKGBUILD: {key}')
            return match[1]
        packaged = f'{value("_major")}.{value("_minor")}-{value("_tagrel")}'
        if version_key(packaged.replace('-', '+cachyos')) != version_key(version):
            print(f'cachyos: waiting for upstream config for {tag}')
            return None
        config_url = raw('CachyOS/linux-cachyos', config_ref, 'linux-cachyos/config')
        bore_path = f'{".".join(base.split(".")[:2])}/sched/0001-bore-cachy.patch'
        bore_url = raw('CachyOS/kernel-patches', commit('CachyOS/kernel-patches', bore_path), bore_path)
        bore = directory / 'bore.patch'
        with bore.open('wb') as destination:
            bore_hash = download(bore_url, destination=destination)
        changes.update(config_url=config_url, config_hash=download(config_url), bore_url=bore_url, bore_hash=bore_hash)
        patches = [bore, ROOT / 'kernels/cachyos/znver5.patch']
    archive = directory / 'source.tar.gz'
    with archive.open('wb') as destination:
        changes['source_hash'] = download(source, 'blake2b' if current['source_hash_type'] == 'b2' else current['source_hash_type'], destination)
    if patches:
        source_directory = directory / 'source'
        source_directory.mkdir()
        patch_check(archive, patches, source_directory)
    return changes


def update():
    require(not subprocess.check_output(['git', '-C', str(ROOT), 'status', '--porcelain'], text=True).strip(),
            'upstream updates require a clean checkout')
    changes = []
    for path in sorted((ROOT / 'kernels').glob('*/kernel.toml')):
        with tempfile.TemporaryDirectory() as tmp:
            values = candidate(path.parent.name, load(path), Path(tmp))
        if not values:
            continue
        text = path.read_text()
        for key, value in values.items():
            text, count = re.subn(rf'^{re.escape(key)} = .+$', f'{key} = {json.dumps(value)}', text, flags=re.M)
            require(count == 1, f'expected one {key} in {path}')
        changes.append((path, text, values['version']))
    for path, text, version in changes:
        path.write_text(text)
        subprocess.run(['git', '-C', str(ROOT), 'add', '--', str(path.relative_to(ROOT))], check=True)
        subprocess.run(['git', '-C', str(ROOT), 'commit', '-m', f'kernels/{path.parent.name}: update to {version}'], check=True)


if __name__ == '__main__':
    try:
        update()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        raise SystemExit(f'ukern: {error}')
