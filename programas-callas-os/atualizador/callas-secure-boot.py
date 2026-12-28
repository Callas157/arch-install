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
import shutil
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
IOMMU_GROUPS = Path('/sys/kernel/iommu_groups')
ACPI_TABLES = Path('/sys/firmware/acpi/tables')
BOARD_VENDOR = Path('/sys/class/dmi/id/board_vendor')
BOOT = Path('/boot')
OUTPUT = BOOT / 'EFI/CallasOS-UKI'
GRUB_ENTRIES = Path('/etc/grub.d/09_callas')
PREPARED = Path('/var/lib/callas-os/secure-boot-prepared')
FALLBACK_STATE = PREPARED.with_name('secure-boot-fallback')
CERT = Path('/var/lib/sbctl/keys/db/db.pem')
KEY = CERT.with_suffix('.key')
KERNELS = ('linux', 'linux-lts')
LABELS = ('Callas OS Secure Boot', 'Callas OS Secure Boot LTS')
EAC_LOADER = r'\EFI\cachyos-eac\systemd-bootx64.efi'
ARCH_GRUB = r'\EFI\CallasOS\grubx64.efi'
EAC_STATUS = Path('/usr/bin/eac-status')
CACHYOS = 'linux-cachyos'
EAC_KERNEL = 'linux-cachyos-eac'
PROFILE_STATE = PREPARED.parent
CACHYOS_STATE = PROFILE_STATE / 'cachyos-uki'
EAC_STATE = PROFILE_STATE / 'cachyos-eac'
EAC_SETUP = PROFILE_STATE / 'eac-setup'
EAC_SETUP_MESSAGE = PROFILE_STATE / 'eac-setup-message'
EAC_SETUP_UNIT = Path('/etc/systemd/system/callas-eac-setup.service')
EAC_CERT = Path('/usr/share/cachyos-eac/cachyos-eac-ca.crt')
EAC_FINGERPRINT = '2decb6430e3ad1221a4e6fd32000297f13be51dc76ab76f41f26fe44c5e836ad'
EAC_SIGNED_LOADER = Path('/usr/lib/systemd/boot/efi/systemd-bootx64.efi.signed')
EAC_ARGS = ('lockdown=integrity', 'lsm=landlock,lockdown,yama,integrity,bpf', 'iommu.passthrough=0',
            'intel_iommu=on', 'module.sig_enforce=1', 'sysctl.kernel.kexec_load_disabled=1')
EAC_LOADER_CONFIG = b'default cachyos-eac.conf\ntimeout 0\n'
# systemd-boot lists these names in reverse order, below cachyos-eac.conf.
EAC_MENU = (('linux-lts', 'arch-callas-lts.conf', 'Arch Linux LTS'),
            ('linux', 'arch-callas-current.conf', 'Arch Linux'))
SYSTEMD_EFI_GUID = '4a67b082-0a4c-41cf-b6c7-440b29bb8c4f'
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


def trusted_key(certificate=None):
    try:
        cert = ssl.PEM_cert_to_DER_cert((certificate or CERT).read_text())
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
    build_uki(kernel, candidate)


def build_uki(kernel, candidate, *, signing=True):
    boot_uuid, _, _, _ = esp()
    grub = load_grub()
    require_protected(GRUB_ENTRIES)
    source = GRUB_ENTRIES.read_text()
    template = 'linux' if kernel == CACHYOS else kernel
    grub.verify_paths(source, BOOT, boot_uuid, titles=(grub.TITLES[KERNELS.index(template)],))
    linux, initrds, cmdline = image_inputs(template, source, grub)
    if kernel == CACHYOS:
        linux = package_kernel(CACHYOS)
        initrds = [BOOT / ('initramfs-' + CACHYOS + '.img') if path == BOOT / 'initramfs-linux.img'
                   else path for path in initrds]
    for path in (linux, *initrds):
        require_protected(path)
        for parent in path.parents:
            if parent == BOOT:
                break
            require_protected(parent)
    unsigned = candidate.with_suffix('.unsigned') if signing else candidate
    args = [arg for path in initrds for arg in ('--initrd', path)]
    # Use only explicit inputs and the distribution's stub, including when ukify
    # on this machine has a site-wide configuration for a different boot chain.
    run(TOOLS['systemd-ukify'], 'build', '--config=/dev/null', '--linux', linux,
        '--stub', '/usr/lib/systemd/boot/efi/linuxx64.efi.stub', *args,
        '--cmdline', cmdline, '--os-release=@/usr/lib/os-release', '--output', unsigned)
    if signing:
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


def check_destination(destination):
    for parent in destination.parents:
        if parent == BOOT:
            break
        if parent.exists() or parent.is_symlink():
            require_protected(parent)
    if destination.exists() or destination.is_symlink():
        require_protected(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)


def sync_directory(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def managed_file(destination, *, source=None, content=None):
    check_destination(destination)
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
        path = Path(stream.name)
        try:
            if source is None:
                stream.write(content)
            else:
                require_protected(source)
                with source.open('rb') as input_file:
                    shutil.copyfileobj(input_file, stream)
            stream.flush()
            os.fsync(stream.fileno())
            path.replace(destination)
        finally:
            path.unlink(missing_ok=True)
    sync_directory(destination.parent)


def eac_cmdline(original):
    keys = {opt.partition('=')[0] for opt in EAC_ARGS} | {'iommu', 'amd_iommu'}
    return ' '.join([*(opt for opt in original.split() if opt.partition('=')[0] not in keys), *EAC_ARGS])


def eac_paths():
    return (BOOT / 'EFI/cachyos-eac/systemd-bootx64.efi',
            BOOT / 'loader/entries/cachyos-eac.conf', BOOT / 'loader/loader.conf')


def eac_certificate(path=None):
    path = path or EAC_CERT
    require_protected(path)
    cert = ssl.PEM_cert_to_DER_cert(path.read_text())
    if hashlib.sha256(cert).hexdigest() != EAC_FINGERPRINT:
        raise ValueError('Certificado CachyOS EAC diferente do certificado oficial esperado.')
    return cert


def verify_vendor_signature(image, certificate=None):
    require_protected(image)
    run('/usr/bin/sbverify', '--cert', certificate or EAC_CERT, image)
    signatures = run('/usr/bin/sbverify', '--list', image, capture=True)
    if len(re.findall(r'^signature \d+', signatures, flags=re.M)) != 1:
        raise ValueError('A imagem precisa conservar apenas a assinatura original do CachyOS.')


def eac_definition():
    boot_uuid, _, _, _ = esp()
    require_protected(GRUB_ENTRIES)
    grub = load_grub()
    source = GRUB_ENTRIES.read_text()
    grub.verify_paths(source, BOOT, boot_uuid, titles=(grub.TITLES[0],))
    _, ramdisks, cmdline = image_inputs('linux', source, grub)
    ramdisks = [BOOT / ('initramfs-' + EAC_KERNEL + '.img') if path == BOOT / 'initramfs-linux.img'
                else path for path in ramdisks]
    for path in ramdisks:
        require_protected(path)
        if not path.is_file() or not path.stat().st_size:
            raise ValueError('Initramfs do CachyOS EAC ausente ou vazio.')
    lines = ['title CachyOS (EAC)', 'linux /vmlinuz-' + EAC_KERNEL,
             *('initrd /' + str(path.relative_to(BOOT)) for path in ramdisks),
             'options ' + eac_cmdline(cmdline)]
    return ('\n'.join(lines) + '\n').encode()


def eac_menu():
    """The loader configuration and the signed Arch entries offered below the EAC kernel."""
    entries = {}
    if PREPARED.is_file():
        for kernel, name, title in EAC_MENU:
            image = OUTPUT / (kernel + '.efi')
            if image.is_file():
                entries[name] = f'title {title}\nefi /{image.relative_to(BOOT)}\n'.encode()
    if not entries:
        return EAC_LOADER_CONFIG, entries
    config = b'default cachyos-eac.conf\ntimeout 5\n'
    if not (BOOT / 'EFI/Microsoft').exists():
        # The automatic entry is the unsigned GRUB, which Secure Boot refuses.
        config += b'auto-entries no\n'
    return config, entries


def own_loader_config(content):
    return re.fullmatch(rb'default cachyos-eac\.conf\ntimeout [05]\n(auto-entries no\n)?', content) is not None


def refresh_eac_menu():
    """Keep the boot menu of a prepared EAC profile. Another owner's configuration stays intact."""
    _, eac, path = eac_paths()
    if not EAC_STATE.is_file() or not eac.is_file() or not path.is_file() or not own_loader_config(path.read_bytes()):
        return
    config, entries = eac_menu()
    for _, name, _ in EAC_MENU:
        entry = eac.with_name(name)
        if name not in entries:
            entry.unlink(missing_ok=True)
        elif not entry.is_file() or entry.read_bytes() != entries[name]:
            managed_file(entry, content=entries[name])
    if path.read_bytes() != config:
        managed_file(path, content=config)


def installed_release(kernel):
    releases = [path.parent.name for path in Path('/usr/lib/modules').glob('*/pkgbase')
                if path.read_text().strip() == kernel]
    if len(releases) != 1:
        raise ValueError(f'Não consegui identificar o kernel instalado de {kernel}.')
    return releases[0]


def kernel_inputs(kernel):
    return BOOT / ('vmlinuz-' + kernel), BOOT / ('initramfs-' + kernel + '.img')


def check_kernel_pair(kernel):
    release = installed_release(kernel)
    image, initramfs = kernel_inputs(kernel)
    require_protected(image)
    require_protected(initramfs)
    details = run('/usr/bin/file', '--brief', image, capture=True)
    version = re.search(r'\bversion (\S+)', details)
    modules = run('/usr/bin/lsinitcpio', '--cpio', '--list', initramfs, capture=True)
    versions = set(re.findall(r'(?:^|\s)(?:\./)?usr/lib/modules/([^/\s]+)/', modules, flags=re.M))
    if not version or version[1] != release or versions != {release}:
        raise ValueError(f'Kernel e initramfs de {kernel} precisam corresponder a {release}.')
    return release


def package_kernel(kernel):
    """The packaged image. sbctl signs the copy in /boot after every initramfs build."""
    return Path('/usr/lib/modules') / installed_release(kernel) / 'vmlinuz'


def kernel_stamp(kernel, image=None):
    def digest(path):
        with path.open('rb') as stream:
            return hashlib.file_digest(stream, 'sha256').hexdigest()

    _, initramfs = kernel_inputs(kernel)
    return ('\n'.join((installed_release(kernel), digest(image or package_kernel(kernel)), digest(initramfs)))
            + '\n').encode()


def cachyos_current():
    """Releases up to 3.71.0 recorded the copy in /boot, signed or not."""
    recorded = CACHYOS_STATE.read_bytes()
    return recorded in (kernel_stamp(CACHYOS), kernel_stamp(CACHYOS, kernel_inputs(CACHYOS)[0]))


def verify_cachyos_modules(kernel):
    packages = package_module()
    if not packages.has_nvidia():
        return
    installed = packages.installed_packages()
    branch = packages.nvidia_branch(installed)
    driver = installed['nvidia-utils' if branch == 'open' else 'nvidia-580xx-utils']
    version = driver.split(':', 1)[-1].rsplit('-', 1)[0]
    release = installed_release(kernel)
    for module in ('nvidia', 'nvidia-modeset', 'nvidia-uvm', 'nvidia-drm'):
        args = ('/usr/bin/modinfo', '-k', release)
        magic = run(*args, '-F', 'vermagic', module, capture=True).split()
        if not magic or magic[0] != release:
            raise ValueError(f'Módulo {module} compilado para outro kernel.')
        if run(*args, '-F', 'version', module, capture=True).strip() != version:
            raise ValueError(f'Módulo {module} incompatível com a versão NVIDIA instalada.')
        if kernel == EAC_KERNEL and not run(*args, '-F', 'signer', module, capture=True).strip():
            raise ValueError(f'O módulo {module} do kernel EAC precisa da assinatura do fornecedor.')


def restore_eac_kernel():
    """Local signing tools may append a second signature that EAC refuses."""
    source = Path('/usr/lib/modules') / installed_release(EAC_KERNEL) / 'vmlinuz'
    image = BOOT / ('vmlinuz-' + EAC_KERNEL)
    if image.exists() and image.read_bytes() == source.read_bytes():
        return
    verify_vendor_signature(source)
    managed_file(image, source=source)


def prepare_eac():
    firmware = esp()
    image, entry, config = eac_paths()
    expected = eac_definition()
    # The loader configuration is shared on an ESP. Leave any other owner's
    # default intact, including an independently configured EAC entry.
    if entry.exists() and not EAC_STATE.is_file() and entry.read_bytes() != expected:
        if EAC_STATUS.is_file():
            return
        raise ValueError('Já existe uma entrada EAC personalizada nesta partição EFI.')
    foreign_loader = (BOOT / 'EFI/systemd/systemd-bootx64.efi').exists()
    foreign_entry = any(path != entry for path in entry.parent.glob('*.conf'))
    if ((config.exists() and not own_loader_config(config.read_bytes()))
            or (not config.exists() and (foreign_loader or foreign_entry))):
        raise ValueError('A ESP já tem outra configuração de boot. O padrão existente foi preservado.')
    eac_certificate()
    restore_eac_kernel()
    check_kernel_pair(EAC_KERNEL)
    verify_vendor_signature(BOOT / ('vmlinuz-' + EAC_KERNEL))
    verify_vendor_signature(EAC_SIGNED_LOADER)
    verify_cachyos_modules(EAC_KERNEL)
    managed_file(image, source=EAC_SIGNED_LOADER)
    managed_file(entry, content=expected)
    if not config.exists():
        managed_file(config, content=EAC_LOADER_CONFIG)
    register_profile(firmware, EAC_LOADER, 'CachyOS EAC')
    managed_file(EAC_STATE, content=b'1\n')
    refresh_eac_menu()


def validate_eac(*, running, require_trust=True):
    if not EAC_STATE.is_file():
        require_protected(EAC_STATUS)
        run(EAC_STATUS)
        return
    cert = eac_certificate()
    release = check_kernel_pair(EAC_KERNEL)
    if require_trust and not trusted_key(EAC_CERT):
        raise ValueError('Cadastre a CA pública CachyOS EAC na base db da UEFI para iniciar esse perfil.')
    image, entry, config = eac_paths()
    verify_vendor_signature(image)
    verify_vendor_signature(BOOT / ('vmlinuz-' + EAC_KERNEL))
    if (entry.read_bytes() != eac_definition()
            or not own_loader_config(config.read_bytes())):
        raise ValueError('A configuração EAC mudou. Reaplique os componentes antes de iniciar.')
    verify_cachyos_modules(EAC_KERNEL)
    if not running:
        return
    if os.uname().release != release:
        raise ValueError('Inicie pela versão EAC instalada para validar a imagem atual.')
    selected = (EFIVARS / ('LoaderEntrySelected-' + SYSTEMD_EFI_GUID)).read_bytes()[4:]
    if selected.decode('utf-16-le').rstrip('\x00') != 'cachyos-eac.conf':
        raise ValueError('A entrada EAC precisa ser a que iniciou o kernel.')
    kernel_settings = (
        ('/sys/kernel/security/lockdown', '[integrity]'),
        ('/sys/kernel/security/lsm', 'bpf'),
        ('/sys/module/module/parameters/sig_enforce', 'Y'),
        ('/proc/sys/kernel/kexec_load_disabled', '1'),
    )
    if any(expected not in Path(path).read_text().strip() for path, expected in kernel_settings):
        raise ValueError('O kernel em execução não está com os controles de integridade do EAC ativos.')
    validate_iommu()
    measurements = next(Path('/sys/kernel/security').glob('tpm*/binary_bios_measurements'), None)
    if measurements is None:
        raise ValueError('O log de medições do TPM não está disponível.')
    events = run('/usr/bin/tpm2_eventlog', measurements, capture=True)
    authorities = re.findall(r'EV_EFI_VARIABLE_AUTHORITY(?:(?!EventNum:)[\s\S])*?VariableData:\s*"?([0-9a-f]+)',
                             events, re.I)
    if not any(authority[32:].lower() == cert.hex() for authority in authorities):
        raise ValueError('O TPM não registrou o certificado CachyOS EAC no boot atual.')
    if EAC_STATUS.is_file():
        require_protected(EAC_STATUS)
        run(EAC_STATUS)


def validate_iommu():
    groups = {path.parent: path.read_text().strip() for path in IOMMU_GROUPS.glob('*/type')}
    if not any(mode in ('DMA', 'DMA-FQ') for mode in groups.values()):
        raise ValueError('Ative a IOMMU no firmware e faça um novo teste de boot do CachyOS EAC.')
    for group, mode in groups.items():
        if mode != 'identity':
            continue
        for device in (group / 'devices').iterdir():
            vendor = (device / 'vendor').read_text().strip()
            device_class = (device / 'class').read_text().strip()
            # The upstream check allows the AMD GPU's firmware-defined identity mapping.
            if vendor != '0x1002' or not device_class.startswith('0x03'):
                raise ValueError(f'IOMMU em passagem direta para {device.name} (grupo {group.name}).')


def regular_signature():
    present = KEY.is_file() and CERT.is_file()
    if present:
        require_protected(KEY)
        require_protected(CERT)
    if efi_value('SecureBoot') == b'\x01' and (not present or not trusted_key()):
        raise ValueError('Prepare a chave local de Secure Boot do Callas OS antes de ativar o CachyOS padrão.')
    return present


def rebuild_cachyos():
    esp()
    signing = regular_signature()
    check_kernel_pair(CACHYOS)
    verify_cachyos_modules(CACHYOS)
    stamp = kernel_stamp(CACHYOS)
    destination = OUTPUT / (CACHYOS + '.efi')
    check_destination(destination)
    with tempfile.TemporaryDirectory(prefix='.build-', dir=OUTPUT) as stage:
        image = Path(stage) / destination.name
        build_uki(CACHYOS, image, signing=signing)
        if kernel_stamp(CACHYOS) != stamp:
            raise ValueError('O kernel CachyOS mudou durante a preparação. Tente novamente.')
        with image.open('rb') as stream:
            os.fsync(stream.fileno())
        image.replace(destination)
        sync_directory(OUTPUT)
    if CACHYOS_STATE.is_file():
        managed_file(CACHYOS_STATE, content=stamp)
    return stamp


def prepare_cachyos():
    firmware = esp()
    stamp = rebuild_cachyos()
    register_profile(firmware, loader(CACHYOS), 'Callas OS CachyOS')
    managed_file(CACHYOS_STATE, content=stamp)


def package_module():
    path = Path(__file__).with_name('callas-cachyos-packages.py')
    require_protected(path)
    spec = importlib.util.spec_from_file_location('callas_cachyos_packages', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def install_cachyos(profile):
    with open('/run/put-update.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        esp()
        if profile not in ('eac', 'eac-setup'):
            regular_signature()
        with open('/run/lock/callas-nvidia-selection.lock', 'a') as driver_lock:
            fcntl.flock(driver_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            packages = package_module()
            packages.enable_repository()
            packages.install(profile)
        if profile != 'standard':
            prepare_eac()
        if profile not in ('eac', 'eac-setup'):
            prepare_cachyos()
    if profile == 'standard':
        select_boot_profile('cachyos-once')
    elif profile == 'eac-setup':
        return
    elif profile == 'eac':
        print('Componentes EAC instalados. Use a aba Kernel Linux para testar a entrada.')
        return
    elif hardware() != ('ativo', 'ativo') or not trusted_key(EAC_CERT):
        print('Componentes instalados. Cadastre a CA CachyOS EAC na UEFI, ative Secure Boot e TPM 2.0 e teste a entrada.')
        return
    else:
        select_boot_profile('eac-once')
    print('CALLAS_CACHYOS_BOOTNEXT')


EAC_SETUP_SERVICE = """[Unit]
Description=Conclui a preparacao do Callas OS para Easy Anti-Cheat
After=local-fs.target systemd-modules-load.service
Before=display-manager.service

[Service]
Type=oneshot
ExecStart=/usr/local/libexec/callas-secure-boot --continue-eac-setup
TimeoutStartSec=180

[Install]
WantedBy=multi-user.target
"""


def asus_board():
    try:
        return 'asus' in BOARD_VENDOR.read_text().lower()
    except OSError:
        return False


def secure_boot_step():
    if asus_board():
        # https://www.asus.com/support/faq/1050047/
        return 'Em Boot → Secure Boot, mude OS Type para Windows UEFI Mode, que ativa o Secure Boot.'
    return 'Deixe o Secure Boot ativado.'


def firmware_steps():
    # Some ASUS boards, such as the TUF Gaming B550M-Plus, have no Secure Boot Mode option.
    clear = ('Em Boot → Secure Boot, abra Key Management e escolha Clear Secure Boot Keys. Se aparecer a opção '
             'Secure Boot Mode, mude-a antes para Custom. Não reinstale as chaves padrão.' if asus_board() else
             'Em Secure Boot, limpe as chaves (Clear Secure Boot Keys). Não restaure as chaves de fábrica.')
    return ['Ative TPM 2.0 (fTPM ou PTT) e IOMMU (AMD-Vi ou VT-d).', clear, secure_boot_step(), 'Salve e saia.']


def firmware_message():
    return 'Na BIOS: ' + ' '.join(firmware_steps())


def iommu_available():
    """The firmware publishes these tables only while its IOMMU option is enabled."""
    return (any((ACPI_TABLES / table).exists() for table in ('IVRS', 'DMAR', 'VIOT'))
            or any(IOMMU_GROUPS.glob('*')))


def eac_keys_trusted():
    return trusted_key() and trusted_key(EAC_CERT)


def enroll_eac_keys():
    """Enroll the local keys, Microsoft's and the CachyOS EAC CA. False needs a firmware visit."""
    if eac_keys_trusted():
        return True
    eac_certificate()
    secure, _ = hardware()
    if secure == 'modo de configuração':
        # Without --firmware-builtin: ASUS and Gigabyte boards may refuse to boot with it.
        run(TOOLS['sbctl'], 'enroll-keys', '--microsoft', '--custom', '--ignore-immutable')
    elif trusted_key():
        try:
            run(TOOLS['sbctl'], 'enroll-keys', '--append', '--partial', 'db', '--custom', '--ignore-immutable')
        except subprocess.CalledProcessError:
            # A certificate added by hand to db leaves another owner's KEK, which refuses the change.
            return False
    else:
        return False
    if not eac_keys_trusted():
        raise ValueError('O firmware não confirmou o cadastro das chaves do Secure Boot.')
    return True


def eac_setup_state(step, message):
    for path, value in ((EAC_SETUP, step), (EAC_SETUP_MESSAGE, message)):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name('.' + path.name)
        temporary.write_text(value + '\n')
        temporary.chmod(0o644)
        temporary.replace(path)
    print(message)


def finish_eac_setup(message=None):
    run('/usr/bin/systemctl', 'disable', EAC_SETUP_UNIT.name)
    EAC_SETUP_UNIT.unlink(missing_ok=True)
    EAC_SETUP.unlink(missing_ok=True)
    if message is None:
        EAC_SETUP_MESSAGE.unlink(missing_ok=True)
    else:
        eac_setup_state('', message)
        EAC_SETUP.unlink(missing_ok=True)


def setup_eac():
    """Prepare everything after one click. The boot service finishes after the firmware visit."""
    if os.uname().release.endswith('-cachyos-eac') and hardware() == ('ativo', 'ativo'):
        select_boot_profile('eac-default')
        return
    install_cachyos('eac-setup')
    with open('/run/lock/callas-secure-boot.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        # Signed entries come first: active Secure Boot refuses the unsigned GRUB.
        prepare(prefer=True)
        ready = enroll_eac_keys()
    if ready and hardware() == ('ativo', 'ativo') and iommu_available():
        select_boot_profile('eac-once')
        step, message = 'scheduled', 'Reinicie para entrar no kernel do Fortnite.'
    else:
        step = 'enrolled' if ready else 'firmware'
        message = ('Na BIOS: ative TPM 2.0 e IOMMU. ' + secure_boot_step() + ' Salve e saia.' if ready
                   else firmware_message())
        try:
            # bootctl refuses this when GRUB started the system; logind does not depend on the boot loader.
            run('/usr/bin/busctl', 'call', 'org.freedesktop.login1', '/org/freedesktop/login1',
                'org.freedesktop.login1.Manager', 'SetRebootToFirmwareSetup', 'b', 'true')
        except (OSError, subprocess.CalledProcessError):
            message = 'Reinicie e entre na BIOS (tecla Del ou F2). ' + message
    managed_file_text(EAC_SETUP_UNIT, EAC_SETUP_SERVICE)
    run('/usr/bin/systemctl', 'daemon-reload')
    run('/usr/bin/systemctl', 'enable', EAC_SETUP_UNIT.name)
    eac_setup_state(step, message)
    print('CALLAS_EAC_REBOOT')


def managed_file_text(path, content):
    with tempfile.NamedTemporaryFile('w', dir=path.parent, prefix='.callas-', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fchmod(stream.fileno(), 0o644)
            os.fsync(stream.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def continue_eac_setup():
    """Each step advances once, so a refused step can never cause a reboot loop."""
    step = EAC_SETUP.read_text().strip()
    try:
        secure, tpm = hardware()
        if os.uname().release.endswith('-cachyos-eac') and secure == 'ativo':
            select_boot_profile('eac-default')
            finish_eac_setup()
            return
        if step == 'scheduled':
            raise ValueError('O computador não iniciou pelo kernel do Fortnite.')
        if tpm != 'ativo':
            eac_setup_state(step, 'TPM 2.0 desativado. Ative fTPM ou PTT na BIOS, salve e saia.')
            return
        if not eac_keys_trusted():
            if step == 'enrolled':
                raise ValueError('O firmware descartou as chaves cadastradas.')
            if not enroll_eac_keys():
                eac_setup_state(step, 'As chaves do Secure Boot não foram limpas. ' + firmware_message())
                return
            eac_setup_state('enrolled', 'Chaves cadastradas. Ative o Secure Boot na BIOS se ele estiver desativado.')
        elif secure != 'ativo':
            eac_setup_state('enrolled', 'Falta ativar o Secure Boot na BIOS. ' + secure_boot_step())
            return
        elif not iommu_available():
            # Checked after the keys, so a missing option never leaves the firmware in Setup Mode.
            eac_setup_state('enrolled', 'IOMMU desativada. Ative IOMMU (AMD-Vi ou VT-d) na BIOS, salve e saia.')
            return
        else:
            # Clearing the keys or the CMOS can also erase the boot entry.
            register_profile(esp(), EAC_LOADER, 'CachyOS EAC')
            select_boot_profile('eac-once')
            eac_setup_state('scheduled', 'Entrando no kernel do Fortnite.')
        os.sync()
        run('/usr/bin/systemctl', 'reboot', '--no-block')
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        finish_eac_setup(f'Preparação para Fortnite interrompida: {error}')
        raise


def efibootmgr(*args):
    return run(TOOLS['efibootmgr'], *args, capture=True)


def loader(kernel):
    return '\\EFI\\CallasOS-UKI\\' + kernel + '.efi'


def firmware_entry(output, partuuid, loader_path):
    path = re.escape(loader_path)
    pattern = (r'^Boot([a-f0-9]{4})\*[^\n]*?HD\(\d+,GPT,' + re.escape(partuuid)
               + r',[^\n)]*\)/(?:File\(' + path + r'\)|' + path + r')(?=$|[ \t])')
    match = re.search(pattern, output, flags=re.I | re.M)
    return match[1].upper() if match else None


def boot_entry(output, partuuid, kernel):
    return firmware_entry(output, partuuid, loader(kernel))


def efi_number(name):
    data = efi_value(name)
    return f'{int.from_bytes(data, "little"):04X}' if len(data) == 2 else None


def profile_status():
    secure, tpm = hardware()
    status = {'secure_boot': secure, 'tpm2': tpm, 'eac_default': False, 'eac_next': False,
              'eac_diagnostic': EAC_STATUS.is_file() or EAC_STATE.is_file(),
              'eac_setup': EAC_SETUP_MESSAGE.read_text().strip() if EAC_SETUP_MESSAGE.is_file() else '',
              'firmware_steps': firmware_steps(),
              'cachyos_ready': CACHYOS_STATE.is_file(), 'cachyos_default': False, 'cachyos_next': False}
    # No mount or package-manager query is needed while rendering the selector.
    try:
        var = (EFIVARS / ('BootOrder-' + EFI_GLOBAL)).read_bytes()[4:6]
        first = f'{int.from_bytes(var, "little"):04X}' if len(var) == 2 else None
        for option, field in ((first, 'default'), (efi_number('BootNext'), 'next')):
            if option is not None:
                data = (EFIVARS / ('Boot' + option + '-' + EFI_GLOBAL)).read_bytes().lower()
                status['eac_' + field] = EAC_LOADER.lower().encode('utf-16-le') in data
                status['cachyos_' + field] = loader(CACHYOS).lower().encode('utf-16-le') in data
    except OSError:
        pass
    return status


def schedule_once(entry, order):
    pending = efi_number('BootNext')
    if pending and pending != entry:
        raise ValueError('Já existe outra entrada selecionada para o próximo boot.')
    if entry not in order:
        if efi_number('BootCurrent') not in order:
            raise ValueError('A UEFI não tem uma entrada de boot atual na ordem configurada.')
        efibootmgr('--bootorder', ','.join([*order, entry]))
    efibootmgr('--bootnext', entry)
    if efi_number('BootNext') != entry:
        raise ValueError('O firmware não confirmou a seleção para o próximo boot.')


def validate_recovery(output, partition, order):
    secure = efi_value('SecureBoot') == b'\x01'
    if not secure:
        if firmware_entry(output, partition, ARCH_GRUB) in order:
            return
    elif not trusted_key():
        raise ValueError('Prepare as entradas Arch assinadas para manter a recuperação.')
    for kernel in KERNELS:
        if boot_entry(output, partition, kernel) not in order:
            raise ValueError('As entradas Arch e Arch LTS precisam estar disponíveis para recuperação.')
        if secure:
            run('/usr/bin/sbverify', '--cert', CERT, OUTPUT / (kernel + '.efi'))


def select_boot_profile(profile):
    with open('/run/put-update.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        _, _, _, partition = esp()
        output = efibootmgr('-v')
        order = boot_order(output)
        eac = firmware_entry(output, partition, EAC_LOADER)
        cachyos = boot_entry(output, partition, CACHYOS)
        if profile == 'arch':
            entry = boot_entry(output, partition, 'linux')
            if efi_value('SecureBoot') == b'\x01':
                if not entry or not trusted_key():
                    raise ValueError('Prepare a entrada assinada Arch antes de torná-la principal.')
                run('/usr/bin/sbverify', '--cert', CERT, OUTPUT / 'linux.efi')
            elif not entry:
                entry = firmware_entry(output, partition, ARCH_GRUB)
            if not entry:
                raise ValueError('Entrada Arch do Callas OS ausente nesta partição EFI.')
        elif profile.startswith('cachyos-'):
            entry = cachyos
            image = OUTPUT / (CACHYOS + '.efi')
            if not entry or not CACHYOS_STATE.is_file():
                raise ValueError('Prepare o CachyOS padrão antes de selecioná-lo.')
            require_protected(image)
            if not cachyos_current():
                raise ValueError('A imagem CachyOS precisa ser atualizada. Use Reparar ou atualizar CachyOS.')
            if efi_value('SecureBoot') == b'\x01':
                regular_signature()
                run('/usr/bin/sbverify', '--cert', CERT, image)
            if profile == 'cachyos-once':
                schedule_once(entry, order)
                print('CachyOS selecionado para o próximo boot.')
                return
            if efi_number('BootCurrent') != entry or os.uname().release != installed_release(CACHYOS):
                raise ValueError('Inicie uma vez pelo CachyOS e volte à Central para torná-lo principal.')
            validate_recovery(output, partition, order)
        else:
            if hardware() != ('ativo', 'ativo'):
                raise ValueError('Ative Secure Boot e TPM 2.0 para testar a entrada EAC.')
            if not eac or not eac_paths()[1].is_file():
                raise ValueError('A entrada oficial CachyOS EAC precisa estar provisionada.')
            entry = eac
            validate_eac(running=False)
            if profile == 'eac-once':
                schedule_once(entry, order)
                print('CachyOS EAC selecionado para o próximo boot.')
                return
            if efi_number('BootCurrent') != entry or not os.uname().release.endswith('-cachyos-eac'):
                raise ValueError('Inicie uma vez pela entrada EAC e volte à Central para torná-la principal.')
            if not trusted_key():
                raise ValueError('Prepare as entradas Arch assinadas para manter a recuperação.')
            validate_recovery(output, partition, order)
            if EAC_STATE.is_file():
                validate_eac(running=True)
        requested = [entry, *(number for number in order if number != entry)]
        if requested != order:
            efibootmgr('--bootorder', ','.join(requested))
            if boot_order(efibootmgr('-v')) != requested:
                raise ValueError('O firmware não confirmou a nova ordem de boot.')
        if profile == 'arch':
            pending = efi_number('BootNext')
            if pending is not None and pending in (eac, cachyos):
                efibootmgr('--delete-bootnext')
        print('Kernel principal alterado para o próximo boot.')


def boot_order(output, *, allow_missing=False):
    match = re.search(r'^BootOrder:[ \t]*([a-f0-9]{4}(?:,[a-f0-9]{4})*)$', output, flags=re.I | re.M)
    if not match:
        if allow_missing and not re.search(r'^BootOrder:[ \t]*\S', output, re.M):
            return []
        raise ValueError('Ordem UEFI existente indisponível; use o menu do firmware.')
    return match[1].upper().split(',')


def register_profile(firmware, path, label):
    _, disk, number, partuuid = firmware
    output = efibootmgr('-v')
    entry = firmware_entry(output, partuuid, path)
    if entry is None:
        efibootmgr('--create-only', '--disk', disk, '--part', number, '--label', label, '--loader', path)
        output = efibootmgr('-v')
        entry = firmware_entry(output, partuuid, path)
        if entry is None:
            raise ValueError(f'O firmware não registrou a entrada {label}.')
    # Some firmware deletes the entries that are missing from the boot order.
    order = boot_order(output, allow_missing=True)
    if entry not in order:
        efibootmgr('--bootorder', ','.join([*order, entry]))


def register_entries(disk, number, partuuid, *, prefer=False):
    output = efibootmgr('-v')
    existing = boot_order(output, allow_missing=prefer)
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
    if boot_order(output, allow_missing=prefer) != existing:
        raise ValueError('A ordem UEFI mudou durante a preparação. Confira as entradas e repita.')
    requested = ([*entries, *(entry for entry in existing if entry not in entries)] if prefer
                 else [*existing, *(entry for entry in entries if entry not in existing)])
    if requested != existing:
        efibootmgr('--bootorder', ','.join(requested))
        if boot_order(efibootmgr('-v')) != requested:
            raise ValueError('A UEFI não confirmou a ordem solicitada para os kernels assinados.')


def rebuild(kernels):
    # Validate the actual mount before creating anything under /boot.
    esp()
    for path in (OUTPUT.parent, OUTPUT):
        if path.exists() or path.is_symlink():
            require_protected(path)
    require_protected(KEY)
    require_protected(CERT)
    publish_images(OUTPUT, kernels)


def refresh_fallback(*, installation=False):
    if not installation and not FALLBACK_STATE.is_file():
        return
    fallback = BOOT / 'EFI/BOOT/BOOTX64.EFI'
    image = OUTPUT / 'linux-lts.efi'

    def digest(path):
        with path.open('rb') as file:
            return hashlib.file_digest(file, 'sha256').hexdigest()

    check_destination(fallback)
    desired = digest(image)
    previous = digest(fallback) if fallback.exists() else None
    if previous and previous != desired:
        if FALLBACK_STATE.is_file():
            require_protected(FALLBACK_STATE)
            owned = FALLBACK_STATE.read_text().splitlines()
        else:
            owned = []
        if previous not in owned:
            raise ValueError('O executável de recuperação EFI pertence a outra configuração.')
    run('/usr/bin/sbverify', '--cert', CERT, image)
    # Keep the old digest valid if writing the EFI file is interrupted.
    digests = [previous, desired] if previous and previous != desired else [desired]
    managed_file(FALLBACK_STATE, content=('\n'.join(digests) + '\n').encode())
    if previous != desired:
        managed_file(fallback, source=image)


def certificate_digest():
    return hashlib.sha256(CERT.read_bytes()).hexdigest()


def refresh(initramfs):
    if CACHYOS_STATE.is_file() and initramfs == str(BOOT / ('initramfs-' + CACHYOS + '.img')):
        rebuild_cachyos()
    if PREPARED.is_file():
        for kernel in KERNELS:
            if initramfs == str(BOOT / ('initramfs-' + kernel + '.img')):
                if PREPARED.read_text().strip() != certificate_digest():
                    raise ValueError('O certificado local mudou. Confira a chave e reaplique --prepare.')
                if efi_value('SecureBoot') == b'\x01' and not trusted_key():
                    raise ValueError('O certificado das imagens não está mais na base db do firmware.')
                rebuild((kernel,))
                if kernel == 'linux-lts':
                    refresh_fallback()
                break


def installation_check(destination, *, with_tpm=False):
    if not EFIVARS.is_mount():
        raise ValueError('Monte as variáveis UEFI antes de instalar. Nenhum disco foi alterado.')
    secure_variable = EFIVARS / ('SecureBoot-' + EFI_GLOBAL)
    if secure_variable.exists() and efi_value('SecureBoot') not in (b'\x00', b'\x01'):
        raise ValueError('O estado de Secure Boot está ilegível. Nenhum disco foi alterado.')
    secure, tpm = hardware()
    print(f'Secure Boot: {secure} | TPM 2.0: {tpm}', file=sys.stderr)
    tpm_status = (' tpm2' if tpm == 'ativo' else ' sem-tpm2') if with_tpm else ''
    if secure in ('desativado', 'modo de configuração'):
        return 'normal' + tpm_status
    if secure != 'ativo':
        raise ValueError('O estado UEFI não pôde ser confirmado. Nenhum disco foi alterado.')
    if os.statvfs(EFIVARS).f_flag & os.ST_RDONLY:
        raise ValueError('As variáveis UEFI estão inacessíveis para gravar as entradas de boot.')
    if not trusted_key():
        raise ValueError('Nenhum disco foi alterado. A instalação com Secure Boot ativo requer uma mídia '
                         'assinada e o par db.pem/db.key em /var/lib/sbctl/keys/db. '
                         'O certificado público precisa constar na base db da UEFI.')
    require_protected(KEY)
    require_protected(CERT)
    if KEY.stat().st_mode & 0o077:
        raise ValueError('A chave privada do Secure Boot deve ser de acesso exclusivo do root.')
    if Path('/sys/firmware/efi/fw_platform_size').read_text().strip() != '64':
        raise ValueError('O firmware precisa oferecer UEFI de 64 bits.')
    key_public = run('/usr/bin/openssl', 'pkey', '-in', KEY, '-passin', 'pass:', '-pubout', capture=True)
    cert_public = run('/usr/bin/openssl', 'x509', '-in', CERT, '-pubkey', '-noout', capture=True)
    if key_public != cert_public:
        raise ValueError('A chave privada e o certificado do Secure Boot não correspondem.')
    order_path = EFIVARS / ('BootOrder-' + EFI_GLOBAL)
    try:
        order = order_path.read_bytes()
    except FileNotFoundError:
        order = None
    if order is not None and (len(order) < 4 or len(order) % 2):
        raise ValueError('A ordem UEFI atual está inválida. Nenhum disco foi alterado.')
    destination.mkdir(mode=0o700)
    for source in (KEY, CERT):
        copy = destination / source.name
        shutil.copyfile(source, copy)
        copy.chmod(0o600)
    return 'signed' + tpm_status


def prepare(*, installation=False, prefer=False):
    secure = efi_value('SecureBoot')
    if not EFIVARS.is_mount() or secure not in (b'\x00', b'\x01'):
        raise ValueError('Inicie em UEFI com acesso às variáveis do firmware.')
    if Path('/sys/firmware/efi/fw_platform_size').read_text().strip() != '64':
        raise ValueError('O firmware precisa oferecer UEFI de 64 bits.')
    if installation and (secure, efi_value('SetupMode')) != (b'\x01', b'\x00'):
        raise ValueError('O firmware deixou de aplicar Secure Boot durante a instalação.')
    _, disk, number, partuuid = esp()
    create_keys = not KEY.exists() and not CERT.exists() and secure == b'\x00'
    missing = [package for package, path in TOOLS.items()
               if (package != 'sbctl' or create_keys) and not Path(path).is_file()]
    if missing:
        raise ValueError('Instale as ferramentas do Arch com sudo pacman -S --needed '
                         + ' '.join(missing) + ' e repita a preparação.')
    if create_keys:
        run(TOOLS['sbctl'], 'create-keys')
    if not (KEY.is_file() and CERT.is_file()):
        raise ValueError('Chave de assinatura ausente ou incompleta; confira a configuração do sbctl.')
    if efi_value('SecureBoot') == b'\x01' and not trusted_key():
        raise ValueError('O Secure Boot está ativo e o certificado local ainda não está na base db da UEFI.')
    rebuild(KERNELS)
    if CACHYOS_STATE.is_file():
        rebuild_cachyos()
    public_certificate = OUTPUT / 'callas-db.cer'
    der = ssl.PEM_cert_to_DER_cert(CERT.read_text())
    managed_file(public_certificate, content=der)
    refresh_fallback(installation=installation)
    register_entries(disk, number, partuuid, prefer=installation or prefer)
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
        print(f'Cadastre o certificado público {public_certificate.relative_to(BOOT)} na base db da UEFI.')
        owner = uuid.uuid5(uuid.NAMESPACE_OID, hashlib.sha256(der).hexdigest())
        print(f'Se a UEFI solicitar Signature GUID, informe {owner}.')
        print('Só ative o Secure Boot após cadastrar o certificado.')
    else:
        print('Certificado presente na base db da UEFI.')
    refresh_eac_menu()
    print('Teste as entradas Callas OS Secure Boot e Callas OS Secure Boot LTS no menu UEFI.')


def verify_kernel_copy(kernel, release):
    if kernel not in KERNELS or not re.fullmatch(r'[a-zA-Z0-9_.+-]+', release):
        raise ValueError('Identificação do kernel inválida.')
    source = Path('/usr/lib/modules') / release / 'vmlinuz'
    image = BOOT / ('vmlinuz-' + kernel)
    require_protected(image)
    require_protected(CERT)
    run('/usr/bin/sbverify', '--cert', CERT, image)
    with tempfile.TemporaryDirectory(prefix='callas-verify-kernel-') as temp:
        unsigned = Path(temp) / 'vmlinuz'
        shutil.copyfile(image, unsigned)
        run('/usr/bin/sbattach', '--remove', unsigned)
        if pe_payload(source) != pe_payload(unsigned):
            raise ValueError(f'A imagem assinada de {kernel} difere do kernel instalado ({release}).')


def pe_payload(path):
    # sbattach clears the certificate table, but retains the signed PE checksum.
    data = path.read_bytes()
    header = int.from_bytes(data[60:64], 'little')
    checksum = header + 24 + 64
    if data[:2] != b'MZ' or data[header:header + 4] != b'PE\0\0' or checksum + 4 > len(data):
        raise ValueError(f'Imagem PE inválida: {path}.')
    return data[:checksum] + data[checksum + 4:]


def check_profiles():
    if CACHYOS_STATE.is_file():
        image = OUTPUT / (CACHYOS + '.efi')
        require_protected(image)
        check_kernel_pair(CACHYOS)
        verify_cachyos_modules(CACHYOS)
        if not cachyos_current():
            raise ValueError('A imagem de boot do CachyOS padrão está desatualizada.')
        if regular_signature():
            run('/usr/bin/sbverify', '--cert', CERT, image)
    if EAC_STATE.is_file():
        restore_eac_kernel()
        image, _, _ = eac_paths()
        if not image.is_file() or image.read_bytes() != EAC_SIGNED_LOADER.read_bytes():
            esp()
            eac_certificate()
            verify_vendor_signature(EAC_SIGNED_LOADER)
            managed_file(image, source=EAC_SIGNED_LOADER)
        # The entry follows the options of the Arch entry, which an update may change.
        entry, expected = eac_paths()[1], eac_definition()
        if entry.is_file() and entry.read_bytes() != expected:
            managed_file(entry, content=expected)
        refresh_eac_menu()
        validate_eac(running=False, require_trust=False)


def report():
    secure, tpm = hardware()
    print(f'Secure Boot: {secure} | TPM 2.0: {tpm}')
    if not PREPARED.is_file():
        print('Antes de ativar o Secure Boot, use Central Callas OS → Kernel Linux → Preparar Secure Boot '
              'e cadastre o certificado público na base db da UEFI.')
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
    action.add_argument('--installation-check', type=Path, help=argparse.SUPPRESS)
    action.add_argument('--prepare-installation', action='store_true', help=argparse.SUPPRESS)
    action.add_argument('--profile-status', action='store_true', help=argparse.SUPPRESS)
    action.add_argument('--hardware-status', choices=('tpm2', 'secure-boot'), help=argparse.SUPPRESS)
    action.add_argument('--boot-profile', choices=('arch', 'cachyos-once', 'cachyos-default', 'eac-once', 'eac-default'))
    action.add_argument('--install-cachyos', choices=('standard', 'with-eac', 'eac'))
    action.add_argument('--setup-eac', action='store_true', help=argparse.SUPPRESS)
    action.add_argument('--continue-eac-setup', action='store_true', help=argparse.SUPPRESS)
    action.add_argument('--verify-eac-certificate', type=Path, help=argparse.SUPPRESS)
    action.add_argument('--verify-eac-image', nargs=2, type=Path, help=argparse.SUPPRESS)
    action.add_argument('--check-profiles', action='store_true', help=argparse.SUPPRESS)
    action.add_argument('--refresh-menu', action='store_true', help=argparse.SUPPRESS)
    action.add_argument('--verify-kernel-copy', nargs=2, metavar=('KERNEL', 'RELEASE'), help=argparse.SUPPRESS)
    action.add_argument('--prepare', action='store_true', help='assinar e registrar as entradas UEFI locais')
    action.add_argument('--refresh', metavar='INITRAMFS', help=argparse.SUPPRESS)
    parser.add_argument('--with-tpm-status', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.with_tpm_status and not args.installation_check:
        parser.error('--with-tpm-status requer --installation-check')
    if args.verify_eac_certificate:
        eac_certificate(args.verify_eac_certificate)
        return
    if args.verify_eac_image:
        certificate, image = args.verify_eac_image
        eac_certificate(certificate)
        verify_vendor_signature(image, certificate)
        return
    if args.check_profiles:
        check_profiles()
        return
    if args.refresh_menu:
        if EAC_STATE.is_file():
            esp()
            refresh_eac_menu()
        return
    if args.verify_kernel_copy:
        verify_kernel_copy(*args.verify_kernel_copy)
        return
    if args.profile_status:
        print(json.dumps(profile_status()))
        return
    if args.hardware_status:
        secure, tpm = hardware()
        print(tpm if args.hardware_status == 'tpm2' else secure)
        return
    if args.setup_eac or args.continue_eac_setup:
        if os.geteuid():
            raise ValueError('A preparação para Fortnite requer acesso administrativo.')
        os.umask(0o077)
        setup_eac() if args.setup_eac else continue_eac_setup()
        return
    if args.install_cachyos:
        if os.geteuid():
            raise ValueError('A instalação de kernel requer acesso administrativo.')
        os.umask(0o077)
        install_cachyos(args.install_cachyos)
        return
    if args.boot_profile:
        if os.geteuid():
            raise ValueError('A seleção de boot requer acesso administrativo.')
        select_boot_profile(args.boot_profile)
        return
    if not (args.prepare or args.refresh or args.installation_check or args.prepare_installation):
        report()
        return
    if os.geteuid():
        raise ValueError('Execute a preparação como administrador.')
    os.umask(0o077)
    if args.installation_check:
        print(installation_check(args.installation_check, with_tpm=args.with_tpm_status))
        return
    lock_path = Path('/run/lock/callas-secure-boot.lock')
    lock_path.parent.mkdir(mode=0o755, exist_ok=True)
    fd = os.open(lock_path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.prepare or args.prepare_installation:
            prepare(installation=args.prepare_installation)
        else:
            refresh(args.refresh)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f'Secure Boot do Callas OS: {error}') from error
