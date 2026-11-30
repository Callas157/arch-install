#!/usr/bin/python3
"""Launch Dolphin with a per-application glass style on a compatible compositor."""
from configparser import ConfigParser, Error as ConfigError
from io import StringIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


DOLPHIN = '/usr/bin/dolphin'
KDELIVE = Path('/usr/share/Kvantum/KvCurves3d1')
CATALOG = Path('/usr/local/share/callas-os/glass/catalog.json')
THEME = 'CallasOSGlassDolphin'


def settings(path):
    config = ConfigParser(interpolation=None, strict=False)
    config.optionxform = str
    config.read(path, encoding='utf-8')
    return config


def write(path, data):
    if path.is_file() and path.read_text(encoding='utf-8') == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        try:
            out.write(data)
            out.flush()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def configure(kvantum, palette, *, template=KDELIVE):
    config_path = kvantum / 'kvantum.kvconfig'
    applications = settings(config_path)
    for key, value in applications.items('Applications') if applications.has_section('Applications') else ():
        if key != THEME and 'dolphin' in {name.strip().lower() for name in value.split(',')}:
            return False

    config = settings(template / 'KvCurves3d1.kvconfig')
    config['%General'].update(composite='true', translucent_windows='true', blurring='true',
                              reduce_window_opacity='0')
    config['Hacks']['transparent_dolphin_view'] = 'true'
    config['GeneralColors'].update({
        'window.color': palette['surface'], 'base.color': palette['background'],
        'alt.base.color': palette['surface'], 'button.color': palette['surface'],
        'highlight.color': palette['accent'], 'highlight.text.color': '#15151a',
        'link.color': palette['highlight'],
    })
    svg = (template / 'KvCurves3d1.svg').read_text(encoding='utf-8')
    svg, changed = re.subn(
        r'(<path\b(?=[^<>]*\bid="window-normal")[^<>]*\bstyle=")[^"]*(")',
        lambda match: f'{match[1]}opacity:.76;fill:{palette["surface"]}{match[2]}', svg,
    )
    if changed != 1:
        return False
    output = StringIO()
    config.write(output, space_around_delimiters=False)
    write(kvantum / THEME / f'{THEME}.kvconfig', output.getvalue())
    write(kvantum / THEME / f'{THEME}.svg', svg)
    subprocess.run(['kwriteconfig6', '--file', str(config_path), '--group', 'Applications',
                    '--key', THEME, 'dolphin'], check=True, timeout=8)
    return True


def blur_available():
    result = subprocess.run([
        'gdbus', 'call', '--session', '--dest', 'org.kde.KWin', '--object-path', '/Effects',
        '--method', 'org.kde.kwin.Effects.isEffectLoaded', 'blur',
    ], text=True, capture_output=True, timeout=3)
    return result.returncode == 0 and 'true' in result.stdout


def style_arguments():
    if not (KDELIVE / 'KvCurves3d1.kvconfig').is_file() or not blur_available():
        return []
    config = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    scheme = settings(config / 'kdeglobals').get('General', 'ColorScheme', fallback='')
    palettes = json.loads(CATALOG.read_text(encoding='utf-8'))
    palette = next((item for item in palettes if f"Callas-{item['id']}" == scheme), None)
    if palette and configure(config / 'Kvantum', palette):
        return ['-style', 'kvantum']
    return []


def main():
    try:
        flags = [] if any(arg in ('-style', '--style') or arg.startswith('-style=')
                          for arg in sys.argv[1:]) else style_arguments()
    except (OSError, ValueError, KeyError, ConfigError, subprocess.SubprocessError) as error:
        print(f'Dolphin: fundo sólido ({error}).', file=sys.stderr)
        flags = []
    os.execv(DOLPHIN, [DOLPHIN, *flags, *sys.argv[1:]])


if __name__ == '__main__':
    main()
