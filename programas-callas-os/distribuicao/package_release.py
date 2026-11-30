#!/usr/bin/python3
"""Build and promote Callas OS release artifacts."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import stat
import subprocess
import tarfile
import tempfile
import zipfile

from distribution import (BUNDLE, MANIFEST, RUNTIME_PROTOCOL, SIGNATURE, digest, extract,
                          require_runtime, safe_path, verify_file, verify_manifest, version)


VERSION = 'programas-callas-os/atualizador/VERSION'
EXCLUDED = ('programas-callas-os/tests/', 'programas-callas-os/docs/',
            'programas-callas-os/diagnosticos/', 'programas-callas-os/codex/tests/')


def git(*args):
    return subprocess.check_output(['git', *args])


def source_files(commit):
    with tarfile.open(fileobj=io.BytesIO(git('archive', commit, 'instalar-arch.sh', 'assets', 'programas-callas-os'))) as source:
        for entry in source:
            if entry.isdir() or entry.name.startswith(EXCLUDED):
                continue
            safe_path(entry.name)
            if not entry.isfile():
                raise ValueError(f'Tipo de arquivo não suportado: {entry.name}')
            with source.extractfile(entry) as stream:
                yield entry.name, entry.mode & 0o111, stream.read()


def build(commit, number, output):
    sha = git('rev-parse', '--verify', f'{commit}^{{commit}}').decode().strip()
    stable = git('show', f'{sha}:{VERSION}').decode().strip()
    tag = f'v{stable}-test.{number}'
    version(tag, 'teste')
    output.mkdir(parents=True, exist_ok=True)
    bundle = output / BUNDLE
    inventory = {}
    with zipfile.ZipFile(bundle, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, executable, data in sorted(source_files(sha)):
            item = zipfile.ZipInfo(name)
            item.create_system = 3
            item.external_attr = (stat.S_IFREG | (0o755 if executable else 0o644)) << 16
            item.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(item, data, compresslevel=9)
            inventory[name] = {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
    notes = git('log', '-1', '--format=%B', sha).decode().strip()
    manifest = {
        'schema': 1, 'runtime_protocol': RUNTIME_PROTOCOL, 'channel': 'teste', 'tag': tag, 'commit': sha,
        'notes': notes[:32000], 'bundle': {'size': bundle.stat().st_size, 'sha256': digest(bundle)},
        'files': inventory,
    }
    write_manifest(output, manifest)
    return tag


def write_manifest(output, manifest):
    (output / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + '\n')


def sign(directory, key):
    subprocess.run(['openssl', 'pkeyutl', '-sign', '-rawin', '-inkey', key,
                    '-in', directory / MANIFEST, '-out', directory / SIGNATURE], check=True)


def promote(directory, public_key, tag, candidate, commit, evidence):
    version(tag, 'oficial')
    manifest = verify_manifest(directory, public_key)
    require_runtime(manifest)
    if (manifest['channel'] != 'teste' or manifest['tag'] != candidate
            or manifest['commit'] != commit):
        raise ValueError('O candidato assinado não corresponde à versão testada.')
    if tag != candidate.split('-test.', 1)[0]:
        raise ValueError('O número Oficial deve corresponder ao VERSION do candidato.')
    verify_file(directory / BUNDLE, manifest['bundle'])
    manifest.update(channel='oficial', tag=tag, candidate=candidate, approval=evidence)
    write_manifest(directory, manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    pack = commands.add_parser('build')
    pack.add_argument('commit')
    pack.add_argument('number', type=int)
    pack.add_argument('output', type=Path)
    signer = commands.add_parser('sign')
    signer.add_argument('directory', type=Path)
    signer.add_argument('key', type=Path)
    verifier = commands.add_parser('verify')
    verifier.add_argument('directory', type=Path)
    verifier.add_argument('public_key', type=Path)
    promotion = commands.add_parser('promote')
    promotion.add_argument('directory', type=Path)
    promotion.add_argument('public_key', type=Path)
    promotion.add_argument('tag')
    promotion.add_argument('candidate')
    promotion.add_argument('commit')
    promotion.add_argument('evidence')
    args = parser.parse_args()
    if args.command == 'build':
        print(build(args.commit, args.number, args.output))
    elif args.command == 'sign':
        sign(args.directory, args.key)
    elif args.command == 'verify':
        manifest = verify_manifest(args.directory, args.public_key)
        require_runtime(manifest)
        with tempfile.TemporaryDirectory() as stage:
            extract(args.directory, Path(stage), manifest)
    else:
        promote(args.directory, args.public_key, args.tag, args.candidate, args.commit, args.evidence)


if __name__ == '__main__':
    main()
