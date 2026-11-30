"""Native Plasma frame slices and matching icon theme resources."""

FRAME = {
    'center': ('M12 12H24V24H12Z', ''),
    'top': ('M12 2H24V12H12Z', 'M12 2.5H24'),
    'bottom': ('M12 24H24V34H12Z', 'M12 33.5H24'),
    'left': ('M2 12H12V24H2Z', 'M2.5 12V24'),
    'right': ('M24 12H34V24H24Z', 'M33.5 12V24'),
    'topleft': ('M2 12A10 10 0 0 1 12 2V12Z', 'M2.5 12A9.5 9.5 0 0 1 12 2.5'),
    'topright': ('M24 2A10 10 0 0 1 34 12H24Z', 'M24 2.5A9.5 9.5 0 0 1 33.5 12'),
    'bottomleft': ('M12 34A10 10 0 0 1 2 24H12Z', 'M12 33.5A9.5 9.5 0 0 1 2.5 24'),
    'bottomright': ('M34 24A10 10 0 0 1 24 34V24Z', 'M33.5 24A9.5 9.5 0 0 1 24 33.5'),
}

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


def svg(body, size):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" '
            f'width="{size}" height="{size}">{body}</svg>\n').encode()


def frame(surface, accent, opacity):
    # KSvg stretches these nine pieces independently. A separate opaque mask
    # keeps the compositor blur inside the same rounded silhouette.
    elements = []
    for name, (area, outline) in FRAME.items():
        elements.append(f'<g id="{name}"><path d="{area}" fill="{surface}" fill-opacity="{opacity}"/>')
        if outline:
            elements.append(f'<path d="{outline}" fill="none" stroke="{accent}" stroke-opacity=".65"/>')
        elements.append(f'</g><path id="mask-{name}" d="{area}" fill="#000"/>')
    for edge in ('left', 'right', 'top', 'bottom'):
        elements.append(f'<rect id="hint-{edge}-margin" x="1" y="1" width="10" height="10" fill="none"/>')
    return svg(''.join(elements), 36)


def folder(accent, highlight, glyph):
    body = (
        f'<defs><linearGradient id="color" x2="0" y2="1" gradientUnits="objectBoundingBox">'
        f'<stop stop-color="{highlight}"/><stop offset="1" stop-color="{accent}"/></linearGradient></defs>'
        f'<path fill="{accent}" d="M6 16a5 5 0 0 1 5-5h14l5 5h22a6 6 0 0 1 6 6v24H6Z"/>'
        f'<path fill="{highlight}" d="M8 19h48v9H8z"/>'
        '<rect x="5" y="23" width="54" height="30" rx="5" fill="url(#color)"/>'
    )
    if glyph:
        body += (
            f'<g fill="none" stroke-linejoin="round" stroke-linecap="round">'
            f'<path d="{glyph}" stroke="#15151a" stroke-opacity=".55" stroke-width="3.8"/>'
            f'<path d="{glyph}" stroke="#fff" stroke-width="1.9"/></g>'
        )
    return svg(body, 64)


def central(accent, highlight, surface):
    return svg(
        f'<rect x="3" y="3" width="58" height="58" rx="16" fill="{surface}" stroke="{accent}"/>'
        f'<path d="M46 22a17 17 0 0 0-27-2l-4 5m0-10v10h10m-7 17a17 17 0 0 0 27 2l4-5m0 10V39H39" '
        f'fill="none" stroke="{highlight}" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>', 64)


def install(stage, share, theme, palette, *, write, blend):
    name, accent, background, highlight = palette
    identifier = f'Callas-{theme}'
    style = share / 'plasma/desktoptheme' / identifier
    surface = blend(background, accent, .18)
    for folder_name, opacity in (('', '0.76'), ('translucent', '0.76'), ('opaque', '1'), ('solid', '1')):
        base = style / folder_name
        write(base / 'dialogs/background.svg', frame(surface, accent, opacity))
        write(base / 'widgets/panel-background.svg', frame(surface, accent, opacity))
    icons = share / 'icons' / identifier
    index = (f'[Icon Theme]\nName={name}\nInherits=breeze-dark,breeze,hicolor\n'
             'Directories=scalable/apps,scalable/places\n\n'
             '[scalable/apps]\nSize=48\nMinSize=16\nMaxSize=256\nType=Scalable\nContext=Applications\n\n'
             '[scalable/places]\nSize=48\nMinSize=16\nMaxSize=256\nType=Scalable\nContext=Places\n')
    write(icons / 'index.theme', index.encode())
    logo = 'callas-plasma-icon.png' if theme == 'blue' else f'logo-{theme}.png'
    write(icons / 'scalable/apps/callas-plasma-icon.png', (stage / logo).read_bytes())
    write(icons / 'scalable/apps/callas-update.svg', central(accent, highlight, surface))
    for icon, glyph in FOLDERS.items():
        write(icons / 'scalable/places' / f'{icon}.svg', folder(accent, highlight, glyph))
