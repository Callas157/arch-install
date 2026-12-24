"""Native Plasma frame slices and matching icon theme resources."""
import gzip
import re

EDGES = {
    'top': ('M16 0H18V16H16Z', 'M16 0H18V1H16Z'),
    'bottom': ('M16 18H18V34H16Z', 'M16 33H18V34H16Z'),
    'left': ('M0 16H16V18H0Z', 'M0 16H1V18H0Z'),
    'right': ('M18 16H34V18H18Z', 'M33 16H34V18H33Z'),
}
CORNERS = {
    'topleft': '',
    'topright': 'translate(34 0) scale(-1 1)',
    'bottomleft': 'translate(0 34) scale(1 -1)',
    'bottomright': 'translate(34 34) scale(-1 -1)',
}
CORNER = 'M0 16A16 16 0 0 1 16 0V16Z'
CORNER_EDGE = 'M0 16A16 16 0 0 1 16 0V1A15 15 0 0 0 1 16Z'

FOLDERS = {
    'folder': '',
    'inode-directory': '',
    'folder-desktop': 'M24 42V29h16v13z M32 42v4m-5 0h10',
    'folder-documents': 'M27 27h8l5 5v15H27z M34 28v6h5m-9 4h7m-7 4h7',
    'folder-downloads': 'M32 27v14m-6-6 6 6 6-6m-13 8v3h14v-3',
    'folder-pictures': 'M23 29h18v15H23z M23 43l6-7 4 4 3-3 5 5 M34 33h.01',
    'folder-music': 'M30 43V30l10-3v13m-10-8 10-3 M30 43a3 2 0 1 1-3-2 3 2 0 0 1 3 2m10-3a3 2 0 1 1-3-2 3 2 0 0 1 3 2',
    'folder-videos': 'M23 29h18v15H23z M30 33v7l6-3.5z',
    'folder-publicshare': 'M33 29l-8 8 8 8 M33 29h5m-13 8h13m-5 8h5',
    'folder-templates': 'M23 30h18v15H23z M23 35h18m-12 0v10',
}
# KIO uses singular names for these directories in the file view.
FOLDERS['folder-download'] = FOLDERS['folder-downloads']
FOLDERS['folder-public'] = FOLDERS['folder-publicshare']


def svg(body, size):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" '
            f'width="{size}" height="{size}">{body}</svg>\n').encode()


def frame(surface, accent, opacity, *, horizontal_margin=16, vertical_margin=16):
    # Integer boundaries and filled edge strips avoid repeating antialiased
    # stroke ends. KSVG stretches the four borders and keeps the corner radius.
    parts = [('center', 'M16 16H18V18H16Z', '', ''),
             *((name, area, border, '') for name, (area, border) in EDGES.items()),
             *((name, CORNER, CORNER_EDGE, transform) for name, transform in CORNERS.items())]
    elements = ['<rect id="hint-stretch-borders" width="1" height="1" opacity="0"/>']
    for name, area, border, transform in parts:
        position = f' transform="{transform}"' if transform else ''
        elements.append(f'<g id="{name}"{position}><path d="{area}" fill="{surface}" fill-opacity="{opacity}"/>')
        if border:
            elements.append(f'<path d="{border}" fill="{accent}" fill-opacity=".46"/>')
        elements.append(f'</g><path id="mask-{name}"{position} d="{area}" fill="#000"/>')
    for edge in EDGES:
        elements.append(f'<rect id="hint-{edge}-margin" width="{horizontal_margin}" '
                        f'height="{vertical_margin}" opacity="0"/>')
    return svg(''.join(elements), 34)


def roomier_search_field(stock):
    """Retain Breeze's artwork and give the Plasma search header a larger control."""
    pattern = rb'<rect\b(?=[^>]*\bid="base-hint-(?:top|bottom)-margin")[^>]*>'
    result, count = re.subn(pattern, lambda match: re.sub(rb'\bheight="[^"]*"', b'height="12"', match[0]), stock)
    return result if count == 2 and result != stock else None


def stock_search_field(root):
    path = root / 'usr/share/plasma/desktoptheme/default/widgets/lineedit.svg'
    if path.is_file():
        return roomier_search_field(path.read_bytes())
    compressed = path.with_suffix('.svgz')
    if compressed.is_file():
        return roomier_search_field(gzip.decompress(compressed.read_bytes()))
    return None


def folder(accent, highlight, glyph, rim=None):
    body = (
        f'<defs><linearGradient id="color" x2="0" y2="1" gradientUnits="objectBoundingBox">'
        f'<stop stop-color="{highlight}"/><stop offset="1" stop-color="{accent}"/></linearGradient></defs>'
        f'<path fill="{accent}" d="M6 16a5 5 0 0 1 5-5h14l5 5h22a6 6 0 0 1 6 6v24H6Z"/>'
        f'<path fill="{highlight}" d="M8 19h48v9H8z"/>'
        '<rect x="5" y="23" width="54" height="30" rx="5" fill="url(#color)"/>'
    )
    if rim:
        # Dark folders need a light edge to stand out from a black window.
        body += (f'<path fill="none" stroke="{rim}" stroke-opacity=".55" stroke-width="1.5" stroke-linejoin="round" '
                 'd="M6.2 24V16a5 5 0 0 1 5-4.8h13.6l5 5H52a5.5 5.5 0 0 1 5.5 5.5V24"/>'
                 f'<rect x="5.75" y="23.75" width="52.5" height="28.5" rx="4.5" fill="none" stroke="{rim}" '
                 'stroke-width="1.5"/>')
    if glyph:
        body += (
            f'<g fill="none" stroke-linejoin="round" stroke-linecap="round">'
            f'<path d="{glyph}" stroke="#15151a" stroke-opacity=".55" stroke-width="3.8"/>'
            f'<path d="{glyph}" stroke="#fff" stroke-width="1.9"/></g>'
        )
    return svg(body, 64)


def central():
    return svg(
        '<rect x="3" y="3" width="58" height="58" rx="16" fill="#08090b" stroke="#2b3e4c"/>'
        '<path d="M46 22a17 17 0 0 0-27-2l-4 5m0-10v10h10m-7 17a17 17 0 0 0 27 2l4-5m0 10V39H39" '
        'fill="none" stroke="#57cff4" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>', 64)


def install(stage, share, theme, palette, *, panel, menu, write, search=None,
            opacity=('0.76', '0.88'), folders=None):
    name, accent, _, highlight = palette
    folders = folders or (accent, highlight, None)
    identifier = f'Callas-{theme}'
    style = share / 'plasma/desktoptheme' / identifier
    for variant in ('', 'translucent', 'opaque', 'solid'):
        base = style / variant
        panel_opacity, menu_opacity = ('1', '1') if variant in ('opaque', 'solid') else opacity
        write(base / 'dialogs/background.svg', frame(menu, accent, menu_opacity))
        write(base / 'widgets/panel-background.svg',
              frame(panel, accent, panel_opacity, horizontal_margin=12, vertical_margin=6))
    if search is not None:
        write(style / 'widgets/lineedit.svg', search)
    icons = share / 'icons' / identifier
    index = (f'[Icon Theme]\nName={name}\nInherits=breeze-dark,breeze,hicolor\n'
             'Directories=scalable/apps,scalable/places\n\n'
             '[scalable/apps]\nSize=48\nMinSize=16\nMaxSize=256\nType=Scalable\nContext=Applications\n\n'
             '[scalable/places]\nSize=48\nMinSize=16\nMaxSize=256\nType=Scalable\nContext=Places\n')
    write(icons / 'index.theme', index.encode())
    write(icons / 'scalable/apps/callas-plasma-icon.png', (stage / 'callas-plasma-icon.png').read_bytes())
    write(icons / 'scalable/apps/callas-update.svg', central())
    # The dock and the menu use the first name; Dolphin's own titlebar asks for the second.
    for icon in ('org.kde.dolphin', 'system-file-manager'):
        write(icons / 'scalable/apps' / f'{icon}.svg', folder(*folders[:2], FOLDERS['folder'], folders[2]))
    for icon, glyph in FOLDERS.items():
        write(icons / 'scalable/places' / f'{icon}.svg', folder(*folders[:2], glyph, folders[2]))
