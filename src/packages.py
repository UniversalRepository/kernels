# SPDX-License-Identifier: MIT
from pathlib import Path
import shutil
from string import Template

TEMPLATE = Template((Path(__file__).resolve().parents[1] / 'backends/void/template').read_text())

MODULE_FILES = 'builtin.bin builtin.alias.bin softdep dep dep.bin symbols symbols.bin alias alias.bin devname'.split()


def render(manifest, tag, repository):
    name = 'linux-' + manifest['kernel'] + ('' if manifest['cpu'] == 'generic' else '-' + manifest['cpu'])
    mutable = '\n'.join(f' /usr/lib/modules/{manifest["kernel_release"]}/modules.{part}' for part in MODULE_FILES)
    return name, TEMPLATE.substitute(
        manifest, name=name, tag=tag, mutable=mutable, repository=repository,
        tools='clang23 lld23 llvm23' if manifest['compiler'] == 'llvm' else '')


def update(manifests, checkout, tag, repository):
    parent = checkout / 'void/srcpkgs'
    if not parent.is_dir():
        raise ValueError('expected packages checkout with void/srcpkgs')
    recipes = [render(m, tag, repository) for m in manifests]
    for manifest, (name, _) in zip(manifests, recipes):
        base = Path('linux-' + manifest['kernel'])
        for path in (parent / name, parent / (name + '-headers')):
            if path.is_symlink() and path.readlink() not in (Path(name), base):
                raise ValueError(f'conflicting package: {path}')
        headers = parent / (name + '-headers')
        if headers.exists() and not headers.is_symlink():
            raise ValueError(f'conflicting headers package: {headers}')
    for name, text in recipes:
        package, headers = parent / name, parent / (name + '-headers')
        if package.is_symlink():
            package.unlink()
        elif package.exists():
            shutil.rmtree(package)
        package.mkdir()
        (package / 'template').write_text(text)
        headers.unlink(missing_ok=True)
        headers.symlink_to(name)
    wanted = {p for name, _ in recipes for p in (name, name + '-headers')}
    bases = {Path('linux-' + m['kernel']) for m in manifests}
    for path in parent.iterdir():
        if path.is_symlink() and path.readlink() in bases and path.name not in wanted:
            path.unlink()
    print('Prepared ' + ', '.join(name for name, _ in recipes))
