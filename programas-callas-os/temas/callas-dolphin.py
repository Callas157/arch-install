#!/usr/bin/python3
"""Launch Dolphin with a per-application glass style on a compatible compositor."""
from base64 import b64encode
from configparser import ConfigParser, Error as ConfigError
from datetime import datetime
import errno
import fcntl
from hashlib import sha1, sha256
from io import StringIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import quote


DOLPHIN = '/usr/bin/dolphin'
TEMPLATE_NAME = 'KvArcDark'
TEMPLATE = Path('/usr/share/Kvantum') / TEMPLATE_NAME
CATALOG = Path('/usr/local/share/callas-os/glass/catalog.json')
THEME = 'CallasOSGlassDolphin'
PLUGIN_DIR = Path('/usr/local/lib/callas-os/qt6/plugins')
PLUGIN = PLUGIN_DIR / 'styles/libcallas-dolphin-style.so'
PORTABLE = Path(__file__).resolve().with_name('portable.json').is_file()
if PORTABLE:
    CATALOG = Path(__file__).resolve().with_name('glass') / 'catalog.json'
KVANTUM = tuple(Path(folder, 'styles/libkvantum.so') for folder in (
    '/usr/lib/qt6/plugins', '/usr/lib64/qt6/plugins', '/usr/lib/x86_64-linux-gnu/qt6/plugins',
    '/usr/lib/aarch64-linux-gnu/qt6/plugins'))


def glass_style():
    if PLUGIN.is_file():
        return 'callas-glass'
    # Without the compiled plugin, Kvantum gives the same look and follows a
    # new palette the next time Dolphin opens.
    if PORTABLE and any(path.is_file() for path in KVANTUM):
        return 'kvantum'
    return None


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


def blend(base, color, fraction):
    base_rgb = bytes.fromhex(base[1:])
    color_rgb = bytes.fromhex(color[1:])
    return '#' + bytes(round(a + (b - a) * fraction) for a, b in zip(base_rgb, color_rgb)).hex()


def applies_to_dolphin(value):
    for pattern in value.split(','):
        pattern = pattern.strip().strip('"')
        if re.fullmatch(r'[\w-]+', pattern):
            if pattern.lower() == 'dolphin':
                return True
        elif pattern:
            try:
                if re.search(pattern, 'dolphin', re.IGNORECASE):
                    return True
            except re.error:
                continue
    return False


def selection_svg(accent, hover):
    square = 'M0 0H5V5H0Z'
    tiles = {
        '': square, '-top': square, '-right': square, '-bottom': square, '-left': square,
        '-topleft': 'M0 5A5 5 0 0 1 5 0V5Z',
        '-topright': 'M0 0A5 5 0 0 1 5 5H0Z',
        '-bottomright': 'M5 0A5 5 0 0 1 0 5V0Z',
        '-bottomleft': 'M5 5A5 5 0 0 1 0 0H5Z',
    }
    return '\n'.join(
        f'<path id="callas-selection-{state}{side}" d="{path}" fill="{color}"/>'
        for state, color in (('pressed', accent), ('toggled', accent), ('focused', hover))
        for side, path in tiles.items()
    )


def rounded_svg(name, radius, fill, *, opacity='1', border=None, gap=0):
    """The nine pieces that Kvantum stretches into a rounded box, with an empty gap around it."""
    size, inner = radius + gap, radius - 1
    side = f'M0 {gap}H8V{size}H0Z'
    curve = f'M{gap} {size}A{radius} {radius} 0 0 1 {size} {gap}V{size}Z'
    line = f'M0 {gap}H8V{gap + 1}H0Z'
    curve_line = (f'M{gap} {size}A{radius} {radius} 0 0 1 {size} {gap}V{gap + 1}'
                  f'A{inner} {inner} 0 0 0 {gap + 1} {size}Z')
    pieces = [f'<rect id="{name}" width="8" height="8" fill="{fill}" fill-opacity="{opacity}"/>']
    for names, width, shape, rim in ((('top', 'right', 'bottom', 'left'), 8, side, line),
                                     (('topleft', 'topright', 'bottomright', 'bottomleft'), size, curve, curve_line)):
        for turn, piece in enumerate(names):
            # The transparent base keeps the gap inside the piece, which Kvantum measures.
            pieces.append(f'<g id="{name}-{piece}"><g transform="rotate({turn * 90})">'
                          f'<rect width="{width}" height="{size}" fill="{fill}" fill-opacity="0"/>'
                          f'<path d="{shape}" fill="{fill}" fill-opacity="{opacity}"/>'
                          + (f'<path d="{rim}" fill="{border}"/>' if border else '') + '</g></g>')
    return '\n'.join(pieces)


def titlebar_scheme(scheme, tint, opacity):
    """The colours of the theme with a translucent titlebar, which only Dolphin asks KWin to use."""
    folders = [Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share'),
               *map(Path, (os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share').split(':'))]
    source = next((path for path in (folder / 'color-schemes' / f'{scheme}.colors' for folder in folders)
                   if path.is_file()), None)
    if not source:
        return None
    glass = ','.join(map(str, (*bytes.fromhex(tint[1:]), round(float(opacity) * 255))))
    lines, section = [], ''
    for line in source.read_text(encoding='utf-8').splitlines():
        if line.startswith('['):
            section = line
        key = line.partition('=')[0]
        if (section.startswith('[Colors:Header]') and key == 'BackgroundNormal'
                or section == '[WM]' and key in ('activeBackground', 'inactiveBackground')):
            line = f'{key}={glass}'
        lines.append(line)
    return '\n'.join(lines) + '\n'


def configure(kvantum, palette, *, template=TEMPLATE):
    config_path = kvantum / 'kvantum.kvconfig'
    applications = settings(config_path)
    for key, value in applications.items('Applications') if applications.has_section('Applications') else ():
        if key != THEME and applies_to_dolphin(value):
            return False

    background, accent, highlight = (palette[key] for key in ('background', 'accent', 'highlight'))
    if not all(re.fullmatch(r'#[0-9a-fA-F]{6}', value) for value in (background, accent, highlight)):
        return False
    # The same colour as the dock, which is also the one in the preview.
    tint = palette.get('panel', background)
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', tint):
        return False
    opacity = palette.get('opacity', '.66')
    if not re.fullmatch(r'[01]?\.\d{1,2}', opacity):
        return False
    button = blend(background, '#ffffff', .05)
    hover = blend(background, '#ffffff', .11)
    border = blend(background, '#ffffff', .15)
    shadow = blend(background, '#000000', .20)

    # Derive locally from the flat Arc Dark theme installed by Arch's Kvantum package.
    config = settings(template / f'{TEMPLATE_NAME}.kvconfig')
    # KWin already styles popups; the Arc Dark shadow adds a second dark rim.
    config['%General'].update(composite='true', translucent_windows='true', blurring='true',
                              reduce_window_opacity='0', no_window_pattern='true',
                              shadowless_popup='true', menu_blur_radius='8', tooltip_blur_radius='6')
    # The resize grip stuck out of the round corner of the dialogs, which resize by their edges anyway.
    config['Hacks'].update(transparent_dolphin_view='true', force_size_grip='false')
    for group in ('Window', 'Dialog'):
        config[group] = {'interior': 'false'}
        config[group + 'Translucent'] = {'interior': 'true', 'interior.element': 'callas-window'}
    for section in config.values():
        for key, value in section.items():
            if 'text' in key.split('.') and re.fullmatch(r'#[0-9a-fA-F]{8}', value):
                section[key] = blend(background, value[:7], int(value[7:], 16) / 255)
    config['GeneralColors'].update({
        'window.color': background, 'base.color': shadow,
        'alt.base.color': button, 'button.color': button,
        'text.color': '#f5f5f5', 'window.text.color': '#f5f5f5', 'button.text.color': '#f5f5f5',
        'highlight.color': accent, 'inactive.highlight.color': accent, 'highlight.text.color': '#15151a',
        'link.color': highlight, 'link.visited.color': highlight,
    })
    config['Toolbar'].update({'interior': 'true', 'interior.element': 'callas-toolbar'})
    config['ItemView'].update({
        'frame': 'true', 'frame.element': 'callas-selection', 'interior.element': 'callas-selection',
        'frame.top': '5', 'frame.right': '5', 'frame.bottom': '5', 'frame.left': '5',
        'text.normal.color': '#f5f5f5', 'text.press.color': '#15151a', 'text.toggle.color': '#15151a',
    })

    # Arc Dark draws popups with square corners. Dolphin paints its small status bar as a tooltip.
    for group, element, radius in (('Menu', 'callas-menu', '8'), ('ToolTip', 'callas-tooltip', '6')):
        config[group] = {'inherits': 'PanelButtonCommand', 'frame': 'true', 'frame.element': element,
                         'interior': 'true', 'interior.element': element, 'frame.expansion': '0',
                         **{f'frame.{side}': radius for side in ('top', 'right', 'bottom', 'left')}}
    # A square bar would look out of place inside the round menu, and hid the white icons.
    config['MenuItem'].update({'frame.element': 'callas-menuitem', 'interior.element': 'callas-menuitem',
                               **{f'frame.{side}': '5' for side in ('top', 'right', 'bottom', 'left')}})
    # Its tabs are joined to the page by a dark outline, which crosses the glass as a broken line.
    config['Tab'].update({'frame.element': 'callas-tab', 'interior.element': 'callas-tab',
                          'text.normal.color': blend(background, '#ffffff', .70),
                          'text.focus.color': '#f5f5f5', 'text.toggle.color': '#f5f5f5',
                          **{f'frame.{side}': '8' for side in ('top', 'right', 'bottom', 'left')}})
    for group in ('TabFrame', 'TabBarFrame'):
        config[group] = {'inherits': 'PanelButtonCommand', 'frame': 'false', 'interior': 'false'}

    # Dolphin always keeps one current item; the dashed box made it look selected.
    config['Focus'] = {'frame': 'false', 'interior': 'false'}

    svg = (template / f'{TEMPLATE_NAME}.svg').read_text(encoding='utf-8')
    artwork, close, tail = svg.rpartition('</svg>')
    if not close:
        return False
    # Arc Dark paints its selection and some controls in the SVG, independently of QPalette.
    colors = {
        '#5294e2': accent, '#58acff': highlight, '#4693e6': accent,
        '#383c4a': background, '#343844': background, '#363c48': background,
        '#3c404e': button, '#404552': button, '#444a58': button,
        '#474d5d': hover, '#505666': hover, '#4d5367': border,
        '#2f343f': border, '#22252e': shadow, '#2d303b': shadow,
    }
    artwork = re.sub(r'#[0-9a-fA-F]{6}(?![0-9a-fA-F])',
                     lambda match: colors.get(match[0].lower(), match[0]), artwork)
    # Keep only this SVG surface translucent, leaving Qt's window opacity at 100%.
    glass = f'<rect id="callas-window-normal" width="32" height="32" fill="{tint}" fill-opacity="{opacity}"/>'
    # The toolbar shows the same glass as the rest of the window.
    toolbar_svg = f'<rect id="callas-toolbar-normal" width="32" height="32" fill="{background}" fill-opacity="0"/>'
    selection = selection_svg(accent, blend(background, accent, .20))
    boxes = [rounded_svg('callas-menu-normal', 8, background, border=border),
             rounded_svg('callas-tooltip-normal', 6, background, border=border),
             *(rounded_svg(f'callas-menuitem-{state}', 5, blend(background, accent, .35))
               for state in ('focused', 'pressed', 'toggled')),
             *(rounded_svg(f'callas-tab-{state}', 6, '#ffffff', opacity=strength, gap=2)
               for state, strength in (('normal', '0'), ('focused', '.05'), ('toggled', '.11')))]
    output = StringIO()
    config.write(output, space_around_delimiters=False)
    theme = kvantum / THEME
    kvconfig = output.getvalue()
    svg = '\n'.join((artwork, glass, toolbar_svg, selection, *boxes, close + tail))
    write(theme / f'{THEME}.kvconfig', kvconfig)
    write(theme / f'{THEME}.svg', svg)
    titlebar = titlebar_scheme(f"Callas-{palette.get('id')}", tint, opacity)
    revision = sha256((kvconfig + svg + (titlebar or '')).encode()).hexdigest()
    marker = theme / '.palette'
    previous = marker.read_text(encoding='utf-8') if marker.is_file() else ''
    if titlebar:
        # KWin reads each file only once and ignores what changes in it, so each palette needs a name of its own.
        write(theme / f'titulo-{revision}.colors', titlebar)
    if applications.get('Applications', THEME, fallback='') != 'dolphin':
        subprocess.run(['kwriteconfig6', '--file', str(config_path), '--group', 'Applications',
                        '--key', THEME, 'dolphin'], check=True, timeout=8)
    # Publish only after both files are ready for the running Qt style to read.
    write(marker, revision)
    # An open Dolphin may still be using the previous one.
    keep = {f'titulo-{name}.colors' for name in (revision, previous)}
    for old in theme.glob('titulo-*.colors'):
        if old.name not in keep:
            old.unlink(missing_ok=True)
    return True


def blur_available():
    result = subprocess.run([
        'gdbus', 'call', '--session', '--dest', 'org.kde.KWin', '--object-path', '/Effects',
        '--method', 'org.kde.kwin.Effects.isEffectLoaded', 'blur',
    ], text=True, capture_output=True, timeout=10)
    return result.returncode == 0 and 'true' in result.stdout


def configure_current_palette(*, refresh=False):
    if not glass_style() or not (TEMPLATE / f'{TEMPLATE_NAME}.kvconfig').is_file():
        return False
    config = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    kvantum = config / 'Kvantum'
    theme = kvantum / THEME
    if refresh and not (theme / '.palette').is_file():
        return False
    theme.mkdir(parents=True, exist_ok=True)
    # Serialize a concurrent launch and a change from the Central. Read the
    # selected scheme inside the lock so the last writer uses the latest one.
    with (theme / '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        scheme = settings(config / 'kdeglobals').get('General', 'ColorScheme', fallback='')
        if not scheme.startswith('Callas-'):
            return False
        palettes = json.loads(CATALOG.read_text(encoding='utf-8'))
        palette = next((item for item in palettes if f"Callas-{item['id']}" == scheme), None)
        return bool(palette and configure(kvantum, palette))


def style_arguments():
    style = glass_style()
    if not style or not blur_available() or not configure_current_palette():
        return []
    if style == 'kvantum':
        return ['-style', style]
    plugin_path = os.environ.get('QT_PLUGIN_PATH')
    os.environ['QT_PLUGIN_PATH'] = os.pathsep.join(filter(None, (str(PLUGIN_DIR), plugin_path)))
    return ['-style', 'callas-glass']


# Dolphin separates these places by date on its own, whatever the user picks for the other folders.
# The rest of each style stays as Dolphin has it: the newest first, and the recent files as a list.
VIEW_ATTRIBUTE = 'user.kde.fm.viewproperties#1'
NEWEST_FIRST = {'SortOrder': '1', 'SortFoldersFirst': 'false', 'GroupedSorting': 'false'}
DOWNLOADS_VIEW = {**NEWEST_FIRST, 'SortRole': 'modificationtime'}
RECENT_VIEW = {**NEWEST_FIRST, 'SortRole': 'accesstime', 'ViewMode': '1',
               'VisibleRoles': 'Details_text,Details_path,Details_accesstime,CustomizedDetails'}


def view_config(text=''):
    config = ConfigParser(interpolation=None, strict=False, delimiters=('=',), allow_no_value=True)
    config.optionxform = str
    config.read_string(text)
    return config


def read_view(folder):
    """What Dolphin keeps about a folder, and the file that holds it when it is not in the attribute."""
    file = folder / '.directory'
    if file.is_file():
        config = view_config(file.read_text(encoding='utf-8'))
        if config.has_section('Dolphin') or config.has_section('Settings'):
            return config, file
    try:
        return view_config(os.getxattr(folder, VIEW_ATTRIBUTE).decode()), None
    except OSError as error:
        if error.errno == errno.ENOTSUP:
            return view_config(file.read_text(encoding='utf-8') if file.is_file() else ''), file
        return view_config(), None


def view_time(value):
    """KConfig writes dates as year,month,day,hour,minute,second."""
    try:
        return [float(part) for part in value.split(',')]
    except (AttributeError, ValueError):
        return []


def ungroup_view(folder, style, general, valid_since, *, first):
    config, file = read_view(folder)
    stored = config.has_section('Dolphin') or config.has_section('Settings')
    if stored and view_time(config.get('Dolphin', 'Timestamp', fallback='')) >= valid_since:
        # Later on, whoever turns the groups on in the menu of Dolphin keeps them.
        if not first or config.get('Dolphin', 'GroupedSorting', fallback='false') != 'true':
            return
        config['Dolphin']['GroupedSorting'] = 'false'
    else:
        # Dolphin would use its own style here, over what is chosen for every folder.
        for section in ('Dolphin', 'Settings'):
            config.remove_section(section)
            if general.has_section(section):
                config[section] = dict(general[section])
        if not config.has_section('Dolphin'):
            config.add_section('Dolphin')
        config['Dolphin'].pop('ZoomLevel', None)
        config['Dolphin'].update(style, Version='4')
    now = datetime.now()
    config['Dolphin']['Timestamp'] = (f'{now.year},{now.month},{now.day},{now.hour},{now.minute},'
                                      f'{now.second}.{now.microsecond // 1000:03}')
    output = StringIO()
    config.write(output, space_around_delimiters=False)
    if file:
        write(file, output.getvalue())
    else:
        os.setxattr(folder, VIEW_ATTRIBUTE, output.getvalue().encode())


def downloads_view_folder(config_home, views):
    """The folder where Dolphin keeps the view of Downloads."""
    home = Path.home()
    names = config_home / 'user-dirs.dirs'
    match = re.search(r'(?m)^\s*XDG_DOWNLOAD_DIR="(.*)"', names.read_text(encoding='utf-8')) if names.is_file() else None
    path = Path(match[1].replace('$HOME', str(home), 1) if match else home / 'Downloads')
    if not path.is_dir():
        return None
    path = path.resolve()
    if str(path).startswith(str(home)) and os.access(path, os.W_OK):
        return path
    # Outside the home folder, Dolphin names it after the address.
    address = 'file://' + quote(str(path), safe="/!$&'()*+,;=:@~")
    return views / 'local' / b64encode(sha1(address.encode()).digest()).decode().replace('/', '-')


def remove_date_groups():
    config_home = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    data = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
    views = data / 'dolphin/view_properties'
    marker = data / 'callas-os/dolphin-sem-grupos'
    dolphinrc = config_home / 'dolphinrc'
    options = view_config(dolphinrc.read_text(encoding='utf-8') if dolphinrc.is_file() else '')
    valid_since = view_time(options.get('General', 'ViewPropsTimestamp', fallback=''))
    general = read_view(views / 'global')[0]
    first = not marker.is_file()
    folders = [(downloads_view_folder(config_home, views), DOWNLOADS_VIEW),
               (views / 'recentlyused', RECENT_VIEW), (views / 'timeline', RECENT_VIEW)]
    for folder, style in folders:
        if folder:
            if folder.is_relative_to(views):
                folder.mkdir(parents=True, exist_ok=True)
            ungroup_view(folder, style, general, valid_since, first=first)
    if first:
        write(marker, '')


def main():
    if sys.argv[1:] == ['--refresh-glass']:
        try:
            configure_current_palette(refresh=True)
        except (OSError, ValueError, KeyError, ConfigError, subprocess.SubprocessError) as error:
            sys.exit(f'Dolphin: não foi possível atualizar o estilo Glass ({error}).')
        return

    try:
        remove_date_groups()
    except (OSError, ValueError, ConfigError) as error:
        print(f'Dolphin: não foi possível tirar a separação por data ({error}).', file=sys.stderr)

    try:
        flags = [] if any(arg in ('-style', '--style') or arg.startswith(('-style=', '--style='))
                          for arg in sys.argv[1:]) else style_arguments()
    except (OSError, ValueError, KeyError, ConfigError, subprocess.SubprocessError) as error:
        print(f'Dolphin: fundo sólido ({error}).', file=sys.stderr)
        flags = []
    os.execv(DOLPHIN, [DOLPHIN, *flags, *sys.argv[1:]])


if __name__ == '__main__':
    main()
