#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
FIELDS = 'backend kernel cpu libc version revision compiler source_url source_hash source_hash_type config_url config_hash'.split()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(path):
    return (tomllib.loads if path.suffix == '.toml' else json.loads)(path.read_text())


def save(path, data):
    path.write_text(json.dumps(data, indent=2) + '\n')


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def run(*args, **kwargs):
    return subprocess.run(list(map(str, args)), check=True, **kwargs)


def images():
    names = re.findall(r'^FROM[^\n]+?\s+AS\s+(ukern-[a-z0-9-]+)\s*(?:#.*)?$',
                       (ROOT / 'Containerfile').read_text(), re.M | re.I)
    require(names and len(names) == len(set(names)) and all(n == n.lower() for n in names), 'invalid image stages')
    return [{'name': name} for name in names]


def matrix(family=None):
    config = load(ROOT / 'targets.toml')
    names = {image['name'] for image in images()}
    rows, defaults, definitions = [], {}, {}
    for target in config['targets']:
        require(set(target) == {'backend', 'kernel', 'cpu', 'libc'} and
                all(re.fullmatch('[a-z0-9]+', v) for v in target.values()), 'invalid target')
        backend, kernel, cpu, libc = (target[k] for k in ('backend', 'kernel', 'cpu', 'libc'))
        key = (backend, kernel)
        if key not in definitions:
            data = load(ROOT / 'kernels' / kernel / 'kernel.toml')
            data['revision'] = str(data['revision'])
            paths = [ROOT / 'Containerfile', ROOT / 'ukern']
            for directory in ('src', f'backends/{backend}', f'kernels/{kernel}'):
                paths += [p for p in sorted((ROOT / directory).rglob('*')) if p.is_file() and '__pycache__' not in p.parts]
            data['inputs'] = hashlib.sha256(b''.join(str(p.relative_to(ROOT)).encode() + b'\0' + p.read_bytes() for p in paths)).hexdigest()[:20]
            definitions[key] = data
        distro = backend + ('' if libc == defaults.setdefault(backend, libc) else '-' + libc)
        image = next((n for n in (f'ukern-{backend}-{libc}', f'ukern-{backend}') if n in names), None)
        require(image, f'no image for {backend}/{libc}')
        row = dict(target, **definitions[key])
        row.update(id='-'.join((backend, kernel, cpu, libc)), target=f'{distro}/{kernel}' + ('' if cpu == 'generic' else '-' + cpu),
                   image=f'ghcr.io/{config["repository"].split("/")[0].lower()}/{image}:latest')
        row['cache'] = f'{row["id"]}-{row["compiler"]}'
        rows.append(row)
    for key in ('id', 'target'):
        require(len({r[key] for r in rows}) == len(rows), f'duplicate {key}')
    rows = [r for r in rows if family is None or r['kernel'] == family]
    require(0 < len(rows) <= 256, 'empty or oversized matrix')
    return {'include': rows}


def build(target):
    row = next((r for r in matrix()['include'] if r['target'] == target), None)
    require(row, f'unsupported target: {target}')
    if os.getenv('UKERN_CONTAINER') == '1':
        run('bash', ROOT / 'src/build.sh', env=dict(os.environ, UKERN_ROOT=str(ROOT), **row))
        return
    engine = os.getenv('UKERN_ENGINE') or shutil.which('podman') or 'docker'
    identity, runtime = f'{os.getuid()}:{os.getgid()}', []
    if Path(engine).name == 'podman' and os.getuid():
        runtime = ['--userns=keep-id']
    elif Path(engine).name == 'docker':
        info = subprocess.check_output([engine, 'info', '--format', '{{json .SecurityOptions}}'], text=True)
        if 'name=rootless' in info:
            identity = '0:0'
    ref = os.getenv('UKERN_BUILD_REF') or os.getenv('GITHUB_SHA')
    if not ref:
        git = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', '--verify', 'HEAD'], capture_output=True, text=True)
        ref = git.stdout.strip() if git.returncode == 0 else 'local'
    args = [engine, 'run', '--rm', '--pull=missing', '--user', identity, *runtime, '-e', 'HOME=/tmp']
    env = dict(UKERN_CONTAINER='1', UKERN_BUILD_REF=ref, SOURCE_DATE_EPOCH=os.getenv('SOURCE_DATE_EPOCH', '0'),
               UKERN_JOBS=os.getenv('UKERN_JOBS', '4'), CCACHE_MAXSIZE=os.getenv('CCACHE_MAXSIZE', '1G'))
    for key, value in env.items():
        args += ['-e', f'{key}={value}']
    mounts = [(ROOT, '/repo:ro,z'), (Path(os.getenv('UKERN_WORKDIR') or ROOT / 'builddir') / row['id'], '/work:z'),
              (ROOT / 'output', '/output:z'), (ROOT / '.cache' / row['id'], '/cache:z')]
    for path, mount in mounts:
        path.mkdir(parents=True, exist_ok=True)
        args += ['-v', f'{path.resolve()}:{mount}']
    run(*args, os.getenv('UKERN_IMAGE') or row['image'], 'bash', '/repo/ukern', 'build', target)


def manifest(directory):
    data = {key: os.environ[key] for key in [*FIELDS, 'id', 'kernel_release', 'artifact']}
    compiler = '/usr/lib/llvm/23/bin/clang' if data['compiler'] == 'llvm' else 'gcc'
    data.update(schema=1, build_ref=os.environ['UKERN_BUILD_REF'], sha256=sha(directory / data['artifact']),
                compiler_version=subprocess.check_output([compiler, '--version'], text=True).splitlines()[0])
    save(directory / (data['id'] + '.json'), data)


def validate(directory, ref=None):
    plan = load(directory / 'plan.json')['include']
    supported = {r['id']: r for r in matrix()['include']}
    require(plan and len({r['id'] for r in plan}) == len(plan), 'invalid release plan')
    require(all(r == supported.get(r['id']) for r in plan), 'release plan differs from current definitions')
    data = [load(p) for p in sorted(directory.glob('*.json')) if p.name != 'plan.json']
    require(len(data) == len(plan) and {m['id'] for m in data} == {r['id'] for r in plan}, 'incomplete release')
    for m in data:
        require(m['schema'] == 1 and all(m[k] == supported[m['id']][k] for k in FIELDS), 'mismatched manifest')
        require(all(re.fullmatch(r'[A-Za-z0-9+_.-]+', m[k]) for k in ('artifact', 'kernel_release', 'version')), 'invalid artifact name')
        require(re.fullmatch(r'local|[0-9a-f]{40}', m['build_ref']) and (ref is None or m['build_ref'] == ref), 'mixed build references')
        require((directory / m['artifact']).is_file() and sha(directory / m['artifact']) == m['sha256'], 'artifact checksum mismatch')
    for key in ('id', 'artifact', 'kernel_release'):
        require(len({m[key] for m in data}) == len(data), f'duplicate {key}')
    require(len({m['build_ref'] for m in data}) == 1, 'mixed build references')
    return data


def release(directory, tag):
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', tag), 'invalid release tag')
    ref = os.getenv('UKERN_BUILD_REF') or os.getenv('GITHUB_SHA', '')
    require(re.fullmatch('[0-9a-f]{40}', ref), 'set UKERN_BUILD_REF to the build commit')
    data = validate(directory, ref)
    sums = directory / 'SHA256SUMS'
    sums.write_text(''.join(f'{m["sha256"]}  {m["artifact"]}\n' for m in data))
    assets = [directory / m['artifact'] for m in data] + sorted(directory.glob('*.json')) + [sums]
    run('gh', 'release', 'create', tag, *assets, '--repo', load(ROOT / 'targets.toml')['repository'],
        '--target', ref, '--title', tag, '--notes', 'Prebuilt kernels, headers and build manifests.')


def main():
    parser = argparse.ArgumentParser(prog='ukern')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('list', 'matrix'):
        commands.add_parser(name).add_argument('--kernel')
    commands.add_parser('images')
    commands.add_parser('build').add_argument('target')
    commands.add_parser('manifest').add_argument('directory', type=Path)
    for name in ('release', 'update-packages'):
        command = commands.add_parser(name)
        command.add_argument('directory', type=Path)
        if name == 'update-packages':
            command.add_argument('packages', type=Path)
        command.add_argument('tag')
    argv = sys.argv[1:]
    args = parser.parse_args(['--help'] if not argv or argv == ['help'] else argv)
    if args.command in ('list', 'matrix'):
        rows = matrix(args.kernel)
        print('\n'.join(r['target'] for r in rows['include']) if args.command == 'list' else json.dumps(rows))
    elif args.command == 'images':
        print(json.dumps({'include': images()}))
    elif args.command == 'update-packages':
        require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', args.tag), 'invalid release tag')
        data = validate(args.directory)
        families = {(m['backend'], m['kernel'], m['libc']) for m in data}
        require({m['id'] for m in data} == {r['id'] for r in matrix()['include']
                if (r['backend'], r['kernel'], r['libc']) in families},
                'packages update requires all variants of each selected kernel family')
        fields = 'backend libc kernel cpu version revision kernel_release sha256 artifact'.split()
        backends = {m['backend'] for m in data}
        for backend in backends:
            require((ROOT / 'backends' / backend / 'packages.sh').is_file(), f'no package updater for {backend}')
        if os.getenv('UKERN_UPDATES_FILE'):
            Path(os.environ['UKERN_UPDATES_FILE']).write_text('')
        for backend in sorted(backends):
            metadata = ''.join('\t'.join(m[k] for k in fields) + '\n' for m in data if m['backend'] == backend)
            run('bash', ROOT / 'backends' / backend / 'packages.sh', args.packages, args.tag, input=metadata, text=True)
    elif args.command == 'build':
        build(args.target)
    elif args.command == 'manifest':
        manifest(args.directory)
    elif args.command == 'release':
        release(args.directory, args.tag)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(f'ukern: {error}')
