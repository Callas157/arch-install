#!/usr/bin/python3
"""Install Callas OS defaults for Kickoff, the KDE avatar picker and notifications."""
import argparse
import os
from pathlib import Path
import re
import tempfile


FAVORITES = (
    ('io.github.Callas157.AtualizadorDoSistema.desktop',),
    ('org.kde.konsole.desktop',),
    ('systemsettings.desktop', 'org.kde.systemsettings.desktop'),
    ('io.missioncenter.MissionCenter.desktop', 'org.kde.plasma-systemmonitor.desktop'),
    ('discord.desktop', 'com.discordapp.Discord.desktop'),
    ('steam.desktop',),
    ('spotify.desktop', 'com.spotify.Client.desktop'),
    ('com.vysp3r.ProtonPlus.desktop',),
    ('com.dec05eba.gpu_screen_recorder.desktop', 'gpu-screen-recorder-ui.desktop',
     'gpu-screen-recorder.desktop'),
    ('io.github.kolunmi.Bazaar.desktop',),
)
APPLICATION_DIRS = ('usr/local/share/applications', 'usr/share/applications',
                    'var/lib/flatpak/exports/share/applications')
ACCOUNTS = Path('var/lib/AccountsService')
# callas-security.sh turns the automatic Do Not Disturb off in clean installs, so sounds keep
# playing in games. Plasma then marks every popup as critical and KWin draws it over the game.
# This keeps popups in the ordinary notification layer, below full screen. KWin loads this
# group next to the rules in the user's own kwinrulesrc.
NOTIFICATION_RULE = '''[callas-notificacoes-atras-do-jogo]
Description=Callas OS: notificações atrás do jogo em tela cheia
wmclass=plasmashell
wmclassmatch=2
types=131072
layer=notification
layerrule=2
'''


def write_file(path, content, mode=0o644, *, preserve=False):
    if (not preserve and not path.is_symlink() and path.is_file()
            and path.stat().st_mode & 0o777 == mode and path.read_bytes() == content):
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.callas-kde-', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())
            if preserve:
                try:
                    os.link(temporary, path)
                except FileExistsError:
                    pass
            else:
                temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def seed_initial_avatar(root, user, image):
    directory = root / ACCOUNTS
    icons, users = directory / 'icons', directory / 'users'
    icon, record = icons / user, users / user
    if record.exists() or record.is_symlink() or icon.is_symlink():
        return

    icons.mkdir(parents=True, exist_ok=True)
    users.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_file(icon, image, preserve=True)
    # Finish an interrupted copy of our avatar while preserving any other icon.
    if icon.is_file() and not icon.is_symlink() and icon.read_bytes() == image:
        icon_path = Path('/') / ACCOUNTS / 'icons' / user
        write_file(record, f'[User]\nIcon={icon_path}\n'.encode(), 0o600, preserve=True)


def installed_favorites(root):
    def installed(identifier):
        for directory in APPLICATION_DIRS:
            path = root / directory / identifier
            if path.is_file():
                text = path.read_text(encoding='utf-8', errors='replace')
                return '[Desktop Entry]' in text and 'Hidden=true' not in text.splitlines()
        return False

    selected = []
    for alternatives in FAVORITES:
        match = next((identifier for identifier in alternatives if installed(identifier)), None)
        if match is not None:
            selected.append(match)
    return selected


def provision(avatar, *, root=Path('/'), initial_user=None):
    if initial_user is not None and (initial_user == 'root' or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}', initial_user)):
        raise ValueError('Nome inválido para a foto da conta inicial.')
    image = avatar.read_bytes()
    if not image.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('A imagem de perfil do Callas OS precisa estar em PNG.')

    config = root / 'etc/xdg/kicker-extra-favoritesrc'
    config.parent.mkdir(parents=True, exist_ok=True)
    write_file(config, ('[General]\nIgnoreDefaults=true\nPrepend=' + ''.join(identifier + ';' for identifier in installed_favorites(root)) + '\n').encode())

    gallery = root / 'usr/share/plasma/avatars/callas-profile.png'
    gallery.parent.mkdir(parents=True, exist_ok=True)
    write_file(gallery, image)

    if initial_user is not None:
        seed_initial_avatar(root, initial_user, image)
        write_file(root / 'etc/xdg/kwinrulesrc', NOTIFICATION_RULE.encode(), preserve=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('avatar', type=Path)
    parser.add_argument('--initial-user')
    args = parser.parse_args()
    # The verified install stage uses 077. KDE and SDDM must read public images.
    os.umask(0o022)
    provision(args.avatar, initial_user=args.initial_user)
