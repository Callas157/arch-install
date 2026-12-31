#!/usr/bin/python3
"""Per-user, content-based update checkpoints and verified visual assets."""
import hashlib
import importlib.util
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import pwd
import re
import sys
import tempfile
import urllib.request

STATE=Path('/var/lib/callas-os')
DEPENDENCIES={
    'appearance': ('callas-appearance.py', 'callas-security.sh', 'callas-update-gui.py',
                   'callas-update-gui-install.py',
                   'Main.qml', 'metadata.desktop', 'montserrat.ttc', 'glass-art.py', 'callas-dolphin.py',
                   'callas-dolphin-style.cpp', 'callas-dolphin-corners.cpp', 'callas-plasma-icon.png', 'callas-kde-menu.png',
                   'callas-kde-menu-black.png', 'bazzite-kde-menu.svg'),
    'storage':('callas-automount.py','callas-steam-libraries.py','callas-steam-libraries.desktop','callas-autostart.py'),
    'security':('callas-browser.py','callas-defaults.py','default-app-icons.json','callas-uninstall.py','callas-apps.py','callas-apps.json','callas-update-gui.py','callas-update-gui-install.py','callas-security.sh','callas-game-logs.py','callas-native.py','callas-kernel-policy.py','callas-nvidia-prepare.py','callas-hd500-reparar.sh'),
    'apps':('callas-apps.py','callas-apps.json','callas-spotify-permissions.sh','callas-aur-install.py','callas-native.py','callas-kernel-check.sh'),
    'tools':('callas-monitores.py','callas-janelas.py','callas-inicio-kde.sh','callas-kde-desligamento-login.sh'),
    'boot':('callas.script','callas.plymouth','callas-boot-theme.py','callas-kernel-check.sh'),
    'flatpaks':('callas-apps.py','callas-apps.json'), 'browser':('callas-browser.py',),
    'desktop':('callas-kde-defaults.py','callas-profile.png'),
    'session':('callas-game-logs.py','callas-inicio-kde.sh','callas-janelas.py','callas-nekofetch.sh','callas-version.py'),
}
REQUIRED={
    'appearance': ('/usr/local/libexec/callas-appearance',
                   '/usr/share/callas-os/lockscreen/background.jpg',
                   '/etc/xdg/autostart/callas-appearance.desktop',
                   '/usr/local/share/callas-os/glass/catalog.json',
                   '/usr/share/icons/hicolor/256x256/apps/callas-plasma-icon.png',
                   '/usr/share/icons/hicolor/scalable/apps/callas-kde-menu.png',
                   '/usr/share/icons/hicolor/scalable/apps/callas-kde-menu-black.png',
                   '/usr/share/icons/hicolor/scalable/apps/bazzite-kde-menu.svg',
                   '/usr/share/sddm/themes/callas-glass/Main.qml'),
    'storage':('/usr/local/libexec/callas-steam-libraries','/etc/xdg/autostart/callas-steam-libraries.desktop'),
    'security':('/usr/local/lib/callas-update/callas-update-gui.py','/usr/local/libexec/callas-update-gui-install','/etc/callas-os/security-version','/etc/systemd/system/callas-game-events.service','/etc/sudoers.d/20-callas-security','/etc/udev/rules.d/70-callas-g920.rules',
                '/etc/udev/rules.d/70-callas-mission-center.rules','/etc/systemd/system/callas-sensores.service',
                '/usr/share/glib-2.0/schemas/90_callas-mission-center.gschema.override'),
    'apps':(),
    'tools':('/usr/local/share/applications/io.github.Callas157.Monitores.desktop','/etc/systemd/user/callas-janelas.service'),
    'boot': ('/etc/grub.d/09_callas', '/boot/grub/grub.cfg',
             '/boot/initramfs-linux.img', '/boot/initramfs-linux-lts.img',
             '/usr/local/libexec/callas-boot-theme',
             *('/usr/share/plymouth/themes/callas/' + name for name in (
                 'splash.png', 'callas.plymouth', 'callas.script',
             )),
             *('/boot/grub/themes/callas/' + name for name in (
                 'theme.txt', 'background.png', 'loading.cfg',
                 'midnight-title.pf2', 'midnight-menu.pf2', 'midnight-caption.pf2',
                 'selection_c.png', 'selection_w.png', 'selection_e.png', 'LICENSE-DejaVu.txt',
             ))),
    'flatpaks':(), 'browser':('/etc/brave/policies/managed/callas-bonjourr.json','/etc/brave/policies/recommended/callas-defaults.json'),
    'desktop':('/etc/xdg/kicker-extra-favoritesrc','/usr/share/plasma/avatars/callas-profile.png'),
    'session':('/etc/systemd/user/callas-game-logs.service',),
}
BOOT_PENDING = ('/boot/grub/.callas-theme-pending', '/boot/.callas-initramfs-pending')


# Check the deployed helpers too, so a missing/changed helper cannot be hidden
# by an unchanged release SHA or by otherwise intact desktop anchors.
REQUIRED['security'] += tuple('/usr/local/libexec/' + name for name in (
    'callas-browser', 'callas-defaults', 'callas-uninstall', 'callas-apps', 'callas-apps.json', 'callas-update-state', 'callas-native',
    'callas-aur', 'callas-aur-install', 'callas-autostart', 'callas-kernel-policy', 'callas-automount',
    'callas-nvidia-prepare', 'callas-game-logs', 'callas-spotify-permissions', 'callas-version',
    'callas-nekofetch', 'callas-release', 'callas-logs', 'callas-kernel-check',
    'callas-hd500-reparar',
    'put-update', 'callas-storage', 'callas-maintenance'))
REQUIRED['security'] += ('/usr/local/share/callas-os/default-app-icons.json', '/etc/pacman.d/hooks/95-callas-browser-defaults.hook')
DEPENDENCIES['security'] += ('callas-widget.py', 'relogio-moderno.plasmoid', 'relogio-japones.plasmoid', 'instalar-claude.sh', 'callas-extras.py', 'callas-lugares.py', 'callas-bandeja.py', 'callas-icones-steam.py', 'callas-epic.py', 'callas-remoto.py', 'smart-video-pt_BR.po', 'callas-perifericos.tar.gz', 'callas-cursor-rgb.tar.gz', 'callas-ultron.tar.gz', 'callas-canto.tar.gz')
DEPENDENCIES['security'] += ('callas-cachyos-packages.py', 'callas-secure-boot.py', 'callas-secure-boot.service', 'callas-secure-boot.initcpio')
REQUIRED['security'] += (
    '/usr/local/libexec/callas-cachyos-packages.py', '/usr/local/libexec/callas-secure-boot',
    '/etc/initcpio/post/90-callas-secure-boot',
    '/etc/systemd/system/callas-secure-boot.service',
    '/etc/systemd/system/multi-user.target.wants/callas-secure-boot.service',
)
REQUIRED['security'] += ('/usr/local/lib/callas-update/instalar-claude.sh', '/usr/local/lib/callas-update/callas-extras.py', '/usr/local/lib/callas-update/callas-lugares.py', '/usr/local/lib/callas-update/callas-bandeja.py', '/usr/local/lib/callas-update/callas-icones-steam.py', '/usr/local/lib/callas-update/callas-epic.py', '/usr/local/lib/callas-update/callas-remoto.py', '/etc/xdg/autostart/callas-icones-steam.desktop', '/usr/local/lib/callas-update/smart-video-pt_BR.po', '/usr/local/lib/callas-update/callas-perifericos.tar.gz', '/usr/local/lib/callas-update/callas-cursor-rgb.tar.gz', '/usr/local/lib/callas-update/callas-ultron.tar.gz', '/usr/local/lib/callas-update/callas-canto.tar.gz', '/usr/local/share/callas-os/relogio-japones.plasmoid', '/usr/local/libexec/callas-widget', '/usr/local/share/callas-os/relogio-moderno.plasmoid')
REQUIRED['tools'] += tuple('/usr/local/libexec/' + name for name in (
    'callas-monitores', 'callas-janelas', 'callas-inicio-kde', 'callas-kde-desligamento-login'))
DEPENDENCIES['security'] += ('callas-discord.py', 'callas-kde-defaults.py')
GLASS_BACKGROUNDS = (
    'login/background.png', 'login/callas-login-black.jpg', 'wallpapers/lockscreen/background.jpg',
    'wallpapers/desktop/callas-wallpaper-mountains-moon-dark.png',
    'wallpapers/desktop/callas-wallpaper-14-mountains-moon.jpg',
    *(f'wallpapers/desktop/callas-wallpaper-{theme}.jpg'
      for theme in ('black', 'crimson', 'emerald', 'sunset', 'violet')),
)
DEPENDENCIES['appearance'] += tuple(
    Path(path).name for path in GLASS_BACKGROUNDS
)
REQUIRED['appearance'] += tuple('/usr/local/share/callas-os/glass/' + path for path in GLASS_BACKGROUNDS)
REQUIRED['appearance'] += tuple(
    f'/usr/local/share/plasma/look-and-feel/org.callasos.glass.{theme}/metadata.json'
    for theme in ('blue', 'black', 'crimson', 'emerald', 'sunset', 'violet')
)
REQUIRED['appearance'] += tuple(
    f'/usr/local/share/{relative.format(theme=theme)}'
    for theme in ('blue', 'black', 'crimson', 'emerald', 'sunset', 'violet')
    for relative in (
        'plasma/desktoptheme/Callas-{theme}/dialogs/background.svg',
        'plasma/desktoptheme/Callas-{theme}/widgets/panel-background.svg',
        'plasma/desktoptheme/Callas-{theme}/widgets/translucentbackground.svg',
        'icons/Callas-{theme}/index.theme',
        'icons/Callas-{theme}/scalable/apps/callas-plasma-icon.png',
    )
)
DEPENDENCIES['tools'] += ('callas-discord.py',)
REQUIRED['security'] += (
    '/usr/local/libexec/callas-discord',
    '/etc/systemd/system/callas-ntfs-readonly.service',
    '/etc/systemd/system/multi-user.target.wants/callas-ntfs-readonly.service',
)
REQUIRED['tools'] += ('/etc/systemd/user/callas-discord-memory.service',)
for application_phase in ('security', 'apps', 'flatpaks'):
    REQUIRED[application_phase] += ('/var/lib/callas-os/apps-managed-' + application_phase + '.json',)


def atomic(path,data,mode=0o600):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,temp=tempfile.mkstemp(prefix='.callas-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(data);stream.flush();os.fsync(stream.fileno());os.fchmod(stream.fileno(),mode)
        os.replace(temp,path)
    finally:Path(temp).unlink(missing_ok=True)

def assets(stage):
    data=json.loads((stage/'update-assets.json').read_text())
    if not re.fullmatch('[0-9a-f]{40}',data['commit']):raise ValueError('Commit de assets inválido')
    return data

def fingerprint(phase,stage):
    if phase not in DEPENDENCIES:raise ValueError('Etapa desconhecida')
    source=(stage/'callas-config-update.sh').read_text()
    begin='# CALLAS_PHASE_BEGIN '+phase+'\n';end='# CALLAS_PHASE_END '+phase+'\n'
    if source.count(begin)!=1 or source.count(end)!=1:raise ValueError('Delimitadores de etapa inválidos')
    content=source.split(begin,1)[1].split(end,1)[0].encode()
    h=hashlib.sha256(b'callas-checkpoint-1\0'+content)
    for name in DEPENDENCIES[phase]:h.update(name.encode()+b'\0'+(stage/name).read_bytes())
    if phase in ('boot','browser','desktop'):
        for path,sha in sorted(assets(stage)['assets'].items()):
            if (phase=='boot' and path.startswith(('grub/','plymouth/'))) or (phase=='desktop' and path.startswith('wallpapers/')) or (phase=='browser' and path.startswith('bonjourr/')):
                h.update((path+'\0'+sha).encode())
    return h.hexdigest()

def state_file(user):
    account=pwd.getpwnam(user)
    if account.pw_uid==0:raise ValueError('Usuário normal necessário')
    return STATE/('update-state-'+str(account.pw_uid)+'.json')

def state(user):
    try:return json.loads(state_file(user).read_text())
    except FileNotFoundError:return {}

def application_status(phase):
    if phase not in ('security', 'apps', 'flatpaks'):
        return {}
    path = Path(__file__).with_name('callas-apps.py')
    if not path.exists(): path = path.with_suffix('')
    loader = SourceFileLoader('state_apps', str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    helper = importlib.util.module_from_spec(spec); loader.exec_module(helper)
    entries = [entry for entry in helper.catalog() if entry['phase'] == phase]
    managed = helper.previous(phase)
    installed = helper.inventory()
    names = {(helper.family(entry), entry['name']) for entry in [*entries, *managed]}
    return {'installed': {source + ':' + name: installed[source].get(name) for source, name in sorted(names)},
            'pending': helper.plan(entries, installed, managed)}


def installed_files(phase):
    """Observe managed anchors without hashing user data or volatile directories."""
    result = {'_applications': application_status(phase)}
    for name in REQUIRED[phase]:
        path = Path(name)
        if path.is_symlink():
            result[name] = {'link': os.readlink(path)}
        elif path.is_file():
            result[name] = {'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                            'mode': path.stat().st_mode & 0o777}
        elif path.is_dir():
            result[name] = {'directory': True}
        else:
            result[name] = None
    if phase == 'security':
        # Observed, not required: whoever removes Callas Periféricos keeps it removed.
        rule = Path('/etc/udev/rules.d/71-callas-perifericos.rules')
        result[str(rule)] = hashlib.sha256(rule.read_bytes()).hexdigest() if rule.is_file() else None
    return result

def intact(user):
    data = state(user)
    observed = data.get('_installed', {})
    return not any(Path(path).exists() for path in BOOT_PENDING) and all(phase in data and phase in observed
               and observed[phase] == installed_files(phase)
               and not application_status(phase).get('pending')
               and all(Path(p).exists() for p in REQUIRED[phase])
               for phase in DEPENDENCIES)


def needed(phase,stage,user,force=False):
    data = state(user)
    recorded = data.get('_installed', {})
    return (force or (phase == 'boot' and any(Path(path).exists() for path in BOOT_PENDING))
            or data.get(phase) != fingerprint(phase,stage)
            or phase not in recorded or recorded[phase] != installed_files(phase)
            or bool(application_status(phase).get('pending'))
            or any(not Path(p).exists() for p in REQUIRED[phase]))

def complete(phase,stage,user):
    data=state(user);data[phase]=fingerprint(phase,stage)
    data.setdefault('_installed', {})[phase]=installed_files(phase)
    atomic(state_file(user),(json.dumps(data,sort_keys=True)+'\n').encode())

def blob(data):return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()

def asset(stage,relative,destination):
    if relative.startswith('/') or '..' in Path(relative).parts:raise ValueError('Caminho de asset inválido')
    manifest=assets(stage);expected=manifest['assets'][relative]
    if not re.fullmatch('[0-9a-f]{40}',expected):raise ValueError('Blob de asset inválido')
    destination=Path(destination)
    if not destination.is_absolute() or destination.is_symlink():raise ValueError('Destino de asset inválido')
    signed = manifest.get('sha256')
    def matches(data):
        return blob(data) == expected and (signed is None or
                                          hashlib.sha256(data).hexdigest() == signed[relative])
    if destination.is_file() and matches(destination.read_bytes()):return False
    url='https://raw.githubusercontent.com/Callas157/arch-install/'+manifest['commit']+'/assets/'+relative
    request=urllib.request.Request(url,headers={'User-Agent':'CallasOS-Updater'})
    with urllib.request.urlopen(request,timeout=120) as response:
        if not response.url.startswith('https://'):raise ValueError('Redirecionamento de asset inválido')
        data=response.read(32*1024**2+1)
    if len(data)>32*1024**2 or not matches(data):raise ValueError('Asset diferente do blob verificado: '+relative)
    atomic(destination,data,0o644)
    return True

def main():
    if os.geteuid()!=0:raise ValueError('Uso administrativo interno')
    args=sys.argv[1:]
    if len(args)==2 and args[0]=='--intact':
        return 0 if intact(args[1]) else 1
    if len(args)==4 and args[0]=='--asset':
        print('changed' if asset(Path(args[1]),args[2],args[3]) else 'unchanged');return 0
    if len(args) not in (4,5) or args[0] not in ('--needed','--complete'):raise ValueError('Argumentos inválidos')
    action,phase,stage,user=args[:4]
    if len(args)==5 and args[4]!='--force':raise ValueError('Argumento inválido')
    if action=='--needed':return 0 if needed(phase,Path(stage),user,len(args)==5) else 1
    complete(phase,Path(stage),user);return 0

if __name__=='__main__':
    try:sys.exit(main())
    except Exception as exc:print('Erro no controle de atualização: '+str(exc),file=sys.stderr);sys.exit(2)
