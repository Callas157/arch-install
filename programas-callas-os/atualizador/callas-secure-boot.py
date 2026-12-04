#!/usr/bin/python3
"""Prepara e mantém uma rota UEFI assinada com os kernels locais do Callas OS."""
import argparse
import fcntl
import hashlib
import importlib.util
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import re
import ssl
import struct
import subprocess
import sys
import tempfile
import uuid

EFI_GLOBAL = '8be4df61-93ca-11d2-aa0d-00e098032b8c'
EFI_DB = 'd719b2cb-3d3a-4596-a3bc-dad00e67656f'
EFI_X509 = uuid.UUID('a5c059a1-94e4-4aa7-87b5-ab155c2bf072').bytes_le
ESP_TYPE = 'c12a7328-f81f-11d2-ba4b-00a0c93ec93b'
EFIVARS = Path('/sys/firmware/efi/efivars')
TPM_CLASS = Path('/sys/class/tpm')
BOOT = Path('/boot')
OUTPUT = BOOT / 'EFI/CallasOS-UKI'
GRUB_ENTRIES = Path('/etc/grub.d/09_callas')
PREPARED = Path('/var/lib/callas-os/secure-boot-prepared')
CERT = Path('/var/lib/sbctl/keys/db/db.pem')
KEY = CERT.with_suffix('.key')
KERNELS = ('linux', 'linux-lts')
LABELS = ('Callas OS Secure Boot', 'Callas OS Secure Boot LTS')
TOOLS = {'systemd-ukify': '/usr/lib/systemd/ukify', 'sbsigntools': '/usr/bin/sbsign',
         'sbctl': '/usr/bin/sbctl', 'efibootmgr': '/usr/bin/efibootmgr'}


def efi_value(name):
    try:
        return (EFIVARS / (name + '-' + EFI_GLOBAL)).read_bytes()[4:]
    except OSError:
        return b''


def hardware():
    secure, setup = efi_value('SecureBoot'), efi_value('SetupMode')
    if (secure, setup) == (b'\x01', b'\x00'):
        state = 'ativo'
    elif (secure, setup) == (b'\x00', b'\x01'):
        state = 'modo de configuração'
    elif (secure, setup) == (b'\x00', b'\x00'):
        state = 'desativado'
    else:
        state = 'indeterminado' if EFIVARS.is_dir() else 'indisponível'
    tpm = 'indisponível'
    for version in TPM_CLASS.glob('tpm[0-9]*/tpm_version_major'):
        try:
            if version.read_text().strip() == '2':
                tpm = 'ativo'
                break
        except OSError:
            tpm = 'indeterminado'
    return state, tpm


def db_contains(cert, database):
    """Match a DER certificate in a UEFI X.509 signature list."""
    found = False
    while database:
        if len(database) < 28:
            return False
        kind, size, header_size, entry_size = struct.unpack_from('<16sIII', database)
        start = 28 + header_size
        if not start <= size <= len(database) or entry_size <= 16 or (size - start) % entry_size:
            return False
        if kind == EFI_X509:
            found |= any(database[i + 16:i + entry_size] == cert
                         for i in range(start, size, entry_size))
        database = database[size:]
    return found


def trusted_key():
    try:
        cert = ssl.PEM_cert_to_DER_cert(CERT.read_text())
        db = (EFIVARS / ('db-' + EFI_DB)).read_bytes()[4:]
        return db_contains(cert, db)
    except (OSError, ValueError):
        return False


def run(*args, capture=False):
    command = [str(arg) for arg in args]
    return subprocess.run(command, check=True, text=True, stdout=subprocess.PIPE if capture else None,
                          env=dict(os.environ, LC_ALL='C', PATH='/usr/bin:/bin')).stdout


def require_protected(path):
    info = path.lstat()
    if path.is_symlink() or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise ValueError(f'Confira proprietário e permissões de {path} antes de assinar o boot.')


def esp():
    mounts = json.loads(run('/usr/bin/findmnt', '--json', '--mountpoint', BOOT,
                           '--output', 'SOURCE,FSTYPE,UUID,OPTIONS', capture=True))['filesystems']
    if len(mounts) != 1:
        raise ValueError('A partição EFI precisa estar montada em /boot.')
    mount = mounts[0]
    if mount['fstype'] != 'vfat' or not mount['uuid'] or 'rw' not in mount['options'].split(','):
        raise ValueError('Monte a partição EFI FAT em /boot com acesso de escrita.')
    require_protected(BOOT)
    source = mount['source']
    devices = json.loads(run('/usr/bin/lsblk', '--json', '--list', '--paths', '--output',
                             'PATH,PKNAME,PARTN,PARTTYPE,PARTUUID', source, capture=True))['blockdevices']
    matching = [device for device in devices if device['path'] == os.path.realpath(source)
                and (device['parttype'] or '').lower() == ESP_TYPE]
    if len(matching) != 1:
        raise ValueError('/boot não corresponde a uma partição GPT do tipo EFI.')
    part = matching[0]
    if not all(part[field] for field in ('pkname', 'partn', 'partuuid')):
        raise ValueError('Não consegui identificar o disco e o número da partição EFI.')
    return mount['uuid'], part['pkname'], part['partn'], str(uuid.UUID(part['partuuid']))


def load_grub():
    path = Path(__file__).with_name('callas-boot-theme.py')
    if not path.is_file():
        path = Path(__file__).with_name('callas-boot-theme')
    spec = importlib.util.spec_from_loader('callas_grub', SourceFileLoader('callas_grub', str(path)))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def image_inputs(kernel, source, grub):
    title = grub.TITLES[KERNELS.index(kernel)]
    _, linux, initrd, _ = grub.read_entry(source, title)
    paths = [BOOT / item.removeprefix('($root)').lstrip('/') for item in (linux[1][0], *initrd[1])]
    ramdisk = BOOT / ('initramfs-' + kernel + '.img')
    if paths[0] != BOOT / ('vmlinuz-' + kernel) or paths.count(ramdisk) != 1:
        raise ValueError(f'{title}: caminhos do kernel e initramfs padrão não reconhecidos.')
    args = linux[1][1:]
    if (sum(argument.startswith('root=') for argument in args) != 1
            or not all(re.fullmatch(r'[A-Za-z0-9_.,:=/+@%\[\]-]+', argument) for argument in args)):
        raise ValueError(f'{title}: argumentos personalizados do GRUB exigem preparação manual.')
    return paths[0], paths[1:], ' '.join(args)


def signed_image(kernel, candidate):
    boot_uuid, _, _, _ = esp()
    grub = load_grub()
    require_protected(GRUB_ENTRIES)
    source = GRUB_ENTRIES.read_text()
    grub.verify_paths(source, BOOT, boot_uuid, titles=(grub.TITLES[KERNELS.index(kernel)],))
    linux, initrds, cmdline = image_inputs(kernel, source, grub)
    for path in (linux, *initrds):
        require_protected(path)
        for parent in path.parents:
            if parent == BOOT:
                break
            require_protected(parent)
    unsigned = candidate.with_suffix('.unsigned')
    args = [arg for path in initrds for arg in ('--initrd', path)]
    # Use only explicit inputs and the distribution's stub, including when ukify
    # on this machine has a site-wide configuration for a different boot chain.
    run(TOOLS['systemd-ukify'], 'build', '--config=/dev/null', '--linux', linux,
        '--stub', '/usr/lib/systemd/boot/efi/linuxx64.efi.stub', *args,
        '--cmdline', cmdline, '--os-release=@/usr/lib/os-release', '--output', unsigned)
    run('/usr/bin/sbsign', '--key', KEY, '--cert', CERT, '--output', candidate, unsigned)
    unsigned.unlink()
    run('/usr/bin/sbverify', '--cert', CERT, candidate)


def publish_images(directory, kernels):
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.build-', dir=directory) as temp:
        stage = Path(temp)
        for kernel in kernels:
            candidate = stage / (kernel + '.efi')
            signed_image(kernel, candidate)
            with candidate.open('rb') as image:
                os.fsync(image.fileno())
        for kernel in kernels:
            filename = kernel + '.efi'
            os.replace(stage / filename, directory / filename)
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def efibootmgr(*args):
    return run(TOOLS['efibootmgr'], *args, capture=True)


def loader(kernel):
    return '\\EFI\\CallasOS-UKI\\' + kernel + '.efi'


def boot_entry(output, partuuid, kernel):
    path = re.escape(loader(kernel))
    pattern = (r'^Boot([a-f0-9]{4})\*[^\n]*?HD\(\d+,GPT,' + re.escape(partuuid)
               + r',[^\n)]*\)/(?:File\(' + path + r'\)|' + path + r')(?=$|[ \t])')
    match = re.search(pattern, output, flags=re.I | re.M)
    return match[1].upper() if match else None


def boot_order(output):
    match = re.search(r'^BootOrder: ([a-f0-9]{4}(?:,[a-f0-9]{4})*)$', output, flags=re.I | re.M)
    if not match:
        raise ValueError('Ordem UEFI existente indisponível; use o menu do firmware.')
    return match[1].upper().split(',')


def register_entries(disk, number, partuuid):
    output = efibootmgr('-v')
    existing = boot_order(output)
    entries = []
    for kernel, label in zip(KERNELS, LABELS):
        entry = boot_entry(output, partuuid, kernel)
        if entry is None:
            efibootmgr('--create-only', '--disk', disk, '--part', number,
                       '--label', label, '--loader', loader(kernel))
            output = efibootmgr('-v')
            entry = boot_entry(output, partuuid, kernel)
            if entry is None:
                raise ValueError(f'O firmware não registrou a entrada {label}.')
        entries.append(entry)
    if boot_order(output) != existing:
        raise ValueError('A ordem UEFI mudou durante a preparação. Confira as entradas e repita.')
    pending = [entry for entry in entries if entry not in existing]
    if pending:
        efibootmgr('--bootorder', ','.join(existing + pending))


def rebuild(kernels):
    # Validate the actual mount before creating anything under /boot.
    esp()
    for path in (OUTPUT.parent, OUTPUT):
        if path.exists() or path.is_symlink():
            require_protected(path)
    require_protected(KEY)
    require_protected(CERT)
    publish_images(OUTPUT, kernels)


def certificate_digest():
    return hashlib.sha256(CERT.read_bytes()).hexdigest()


def refresh(initramfs):
    if PREPARED.is_file():
        for kernel in KERNELS:
            if initramfs == str(BOOT / ('initramfs-' + kernel + '.img')):
                if PREPARED.read_text().strip() != certificate_digest():
                    raise ValueError('O certificado local mudou. Confira a chave e reaplique --prepare.')
                if efi_value('SecureBoot') == b'\x01' and not trusted_key():
                    raise ValueError('O certificado das imagens não está mais na base db do firmware.')
                rebuild((kernel,))
                break


def prepare():
    if not EFIVARS.is_mount() or efi_value('SecureBoot') not in (b'\x00', b'\x01'):
        raise ValueError('Inicie em UEFI com acesso às variáveis do firmware.')
    if Path('/sys/firmware/efi/fw_platform_size').read_text().strip() != '64':
        raise ValueError('O firmware precisa oferecer UEFI de 64 bits.')
    _, disk, number, partuuid = esp()
    missing = [package for package, path in TOOLS.items() if not Path(path).is_file()]
    if missing:
        raise ValueError('Instale as ferramentas do Arch com sudo pacman -S --needed '
                         + ' '.join(missing) + ' e repita a preparação.')
    if not KEY.exists() and not CERT.exists() and efi_value('SecureBoot') == b'\x00':
        run(TOOLS['sbctl'], 'create-keys')
    if not (KEY.is_file() and CERT.is_file()):
        raise ValueError('Chave de assinatura ausente ou incompleta; confira a configuração do sbctl.')
    if efi_value('SecureBoot') == b'\x01' and not trusted_key():
        raise ValueError('O Secure Boot está ativo e o certificado local ainda não está na base db da UEFI.')
    rebuild(KERNELS)
    register_entries(disk, number, partuuid)
    PREPARED.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=PREPARED.parent, prefix='.secure-boot-',
                                     delete=False) as state:
        temp = Path(state.name)
        try:
            state.write(certificate_digest() + '\n')
            state.flush()
            os.fsync(state.fileno())
            temp.replace(PREPARED)
        finally:
            temp.unlink(missing_ok=True)
    if not trusted_key():
        print('Imagens assinadas. Cadastre o certificado da máquina no firmware antes de ativar o Secure Boot.')
    else:
        print('Imagens assinadas e certificado presente na base db. Use o menu UEFI para testar as entradas Callas OS Secure Boot.')


def report():
    secure, tpm = hardware()
    print(f'Secure Boot: {secure} | TPM 2.0: {tpm}')
    if not PREPARED.is_file():
        print('Rota UEFI Callas OS: em espera. Prepare-a antes de ativar o Secure Boot no GRUB do Callas OS.')
        return
    try:
        prepared = PREPARED.read_text().strip() == certificate_digest()
    except OSError:
        prepared = False
    if all((OUTPUT / (kernel + '.efi')).is_file() for kernel in KERNELS) and prepared:
        print('Rota UEFI Callas OS: preparada. Certificado local na base db: '
              + ('sim' if trusted_key() else 'não detectado') + '.')
    else:
        print('Rota UEFI Callas OS: preparação pendente. Confira as imagens e o certificado da máquina.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--prepare', action='store_true', help='assinar e registrar as entradas UEFI locais')
    action.add_argument('--refresh', metavar='INITRAMFS', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not (args.prepare or args.refresh):
        report()
        return
    if os.geteuid():
        raise ValueError('Execute a preparação como administrador.')
    os.umask(0o077)
    with open('/run/lock/callas-secure-boot.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.prepare:
            prepare()
        else:
            refresh(args.refresh)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f'Secure Boot do Callas OS: {error}') from error
