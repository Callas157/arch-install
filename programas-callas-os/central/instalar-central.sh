#!/usr/bin/env bash
set -euo pipefail

repo='Callas157/arch-install'
# A lista que o próprio git consulta; a API do GitHub só aceita 60 consultas por hora.
refs="https://github.com/$repo.git/info/refs?service=git-upload-pack"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT

fail() { printf 'Erro: %s\n' "$*" >&2; exit 1; }

command -v curl >/dev/null || fail 'Instale curl e execute o comando do README novamente.'
command -v python3 >/dev/null || {
    [[ -r /etc/os-release ]] || fail 'Não consegui identificar a distribuição para instalar Python.'
    . /etc/os-release
    atomic_identity="${ID:-} ${VARIANT_ID:-} ${ID_LIKE:-}"
    case "$atomic_identity" in
        *bazzite*|*silverblue*|*kinoite*|*ublue*|*fedora-coreos*)
            command -v rpm-ostree >/dev/null || fail 'Não encontrei rpm-ostree para preparar Python.'
            sudo rpm-ostree install python3 python3-pip
            fail 'O Python foi adicionado à imagem do sistema. Reinicie e execute o comando do README novamente.' ;;
        *arch*|*cachyos*|*manjaro*|*endeavouros*) sudo pacman -S --needed --noconfirm python python-pip ;;
        *fedora*|*nobara*|*rhel*) sudo dnf install -y python3 python3-pip ;;
        *debian*|*ubuntu*|*linuxmint*|*pop*) sudo apt-get update; sudo apt-get install -y python3 python3-venv python3-pip ;;
        *opensuse*|*suse*) sudo zypper --non-interactive install python3 python3-pip ;;
        *) fail 'Instale Python 3 e execute o comando do README novamente.' ;;
    esac
    command -v python3 >/dev/null || fail 'Python 3 não ficou disponível após a instalação.'
}

desktop="${XDG_CURRENT_DESKTOP//;/\:}"
shopt -s nocasematch
if [[ ":$desktop:" != *:kde:* && ":$desktop:" != *:plasma:* && ${KDE_FULL_SESSION:-} != true ]]; then
    fail 'Execute este comando em uma sessão gráfica KDE Plasma.'
fi
shopt -u nocasematch

if ! python3 -m venv "$tmp/check-venv" >/dev/null 2>&1; then
    [[ -r /etc/os-release ]] || fail 'Python não inclui o módulo venv e não consegui identificar a distribuição.'
    . /etc/os-release
    atomic_identity="${ID:-} ${VARIANT_ID:-} ${ID_LIKE:-}"
    case "$atomic_identity" in
        *bazzite*|*silverblue*|*kinoite*|*ublue*|*fedora-coreos*)
            command -v rpm-ostree >/dev/null || fail 'Não encontrei rpm-ostree para preparar o Python.'
            sudo rpm-ostree install python3-pip
            fail 'O suporte a venv foi adicionado à imagem do sistema. Reinicie e execute o comando do README novamente.' ;;
        *arch*|*cachyos*|*manjaro*|*endeavouros*) sudo pacman -S --needed --noconfirm python-pip ;;
        *fedora*|*nobara*|*rhel*) sudo dnf install -y python3-pip ;;
        *debian*|*ubuntu*|*linuxmint*|*pop*) sudo apt-get update; sudo apt-get install -y python3-venv python3-pip ;;
        *opensuse*|*suse*) sudo zypper --non-interactive install python3-pip ;;
        *) fail 'Instale o módulo venv do Python 3 e execute o comando do README novamente.' ;;
    esac
    python3 -m venv "$tmp/check-venv" >/dev/null 2>&1 || fail 'Não foi possível preparar um ambiente Python isolado.'
fi

# CALLAS_CENTRAL_SOURCE instala a partir de uma cópia local do repositório, para testes.
source_dir="${CALLAS_CENTRAL_SOURCE:-}"
if [[ -n $source_dir ]]; then
    commit=local
    fetch() { cp -- "$source_dir/$1" "$tmp/$2"; }
else
    # A Central aberta informa o commit que já conferiu; o comando do README consulta o atual.
    commit="${CALLAS_CENTRAL_COMMIT:-}"
    [[ -n $commit ]] || commit=$(curl -fsSL --retry 3 "$refs" | python3 -c 'import re,sys; found = re.search(rb"(?m)^[0-9a-f]{4}([0-9a-f]{40}) refs/heads/main$", sys.stdin.buffer.read()); print(found[1].decode() if found else "")')
    [[ $commit =~ ^[0-9a-f]{40}$ ]] || fail 'O GitHub retornou uma revisão inválida.'
    base="https://raw.githubusercontent.com/$repo/$commit"
    fetch() { curl -fsSL --retry 3 "$base/$1" -o "$tmp/$2" || fail "Não consegui baixar $1. Nada foi instalado."; }
fi

programs=(
    atualizador/callas-update-gui.py
    atualizador/callas-appearance.py
    atualizador/callas-widget.py
    atualizador/callas-uninstall.py
    atualizador/callas-logs.py
    temas/callas-dolphin.py
    central/callas-central-portable.py
    central/callas-portable-apps.py
    central/callas-extras.py
    janelas/callas-lugares.py
    central/callas-bandeja.py
    central/callas-icones-steam.py
    central/callas-epic.py
    remoto/callas-remoto.py
    claude/instalar-claude.sh
)
resources=(
    programas-callas-os/atualizador/CHANGELOG.md
    programas-callas-os/atualizador/callas-apps.json
    programas-callas-os/central/callas-portable-apps.json
    programas-callas-os/relogio/relogio-moderno.plasmoid
    programas-callas-os/relogio/relogio-japones.plasmoid
    programas-callas-os/central/smart-video-pt_BR.po
    programas-callas-os/perifericos/callas-perifericos.tar.gz
    programas-callas-os/cursor/callas-cursor-rgb.tar.gz
    programas-callas-os/ultron/callas-ultron.tar.gz
    programas-callas-os/canto/callas-canto.tar.gz
    assets/central-callas-os/default-app-icons.json
    assets/logo/callas-plasma-icon.png
)
# Usados só para gerar os temas; a Central guarda as cópias finais no perfil.
theme_files=(
    programas-callas-os/temas/glass-art.py
    assets/logo/callas-plasma-icon.png
    assets/logo/callas-kde-menu.png
    assets/logo/callas-kde-menu-black.png
    assets/logo/bazzite-kde-menu.svg
    assets/wallpapers/lockscreen/background.jpg
    assets/wallpapers/desktop/callas-wallpaper-mountains-moon-dark.png
    assets/wallpapers/desktop/callas-wallpaper-14-mountains-moon.jpg
    assets/wallpapers/desktop/callas-wallpaper-black.jpg
    assets/wallpapers/desktop/callas-wallpaper-crimson.jpg
    assets/wallpapers/desktop/callas-wallpaper-emerald.jpg
    assets/wallpapers/desktop/callas-wallpaper-sunset.jpg
    assets/wallpapers/desktop/callas-wallpaper-violet.jpg
)
printf 'Baixando a Central, os temas e os wallpapers do Callas OS...\n'
mkdir "$tmp/stage"
fetch programas-callas-os/atualizador/VERSION VERSION
for file in "${programs[@]}"; do fetch "programas-callas-os/$file" "${file##*/}"; done
for file in "${resources[@]}"; do fetch "$file" "${file##*/}"; done
for file in "${theme_files[@]}"; do fetch "$file" "stage/${file##*/}"; done
version=$(tr -d '[:space:]' < "$tmp/VERSION")
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail 'A versão publicada da Central é inválida.'

python3 "$tmp/callas-central-portable.py" --check-plasma
platform=$(python3 "$tmp/callas-central-portable.py" --platform) || fail 'Esta distribuição não está na lista de gerenciadores compatíveis.'
distribution=$(printf '%s' "$platform" | python3 -c 'import json,sys; print(json.load(sys.stdin)["name"])')

# A Central é um aplicativo do usuário: não grava em /usr nem precisa de root
# para instalar a interface, o ambiente Python ou o atalho do KDE.
data_home="${XDG_DATA_HOME:-$HOME/.local/share}"
[[ $data_home = /* ]] || fail 'XDG_DATA_HOME precisa ser um caminho absoluto.'
app="$data_home/callas-central"
applications="$data_home/applications"
icons="$data_home/icons/hicolor/scalable/apps"
install -d -m 0755 "$app" "$applications" "$icons"
for file in "${programs[@]}"; do install -m 0755 "$tmp/${file##*/}" "$app/${file##*/}"; done
for file in "${resources[@]}"; do install -m 0644 "$tmp/${file##*/}" "$app/${file##*/}"; done
# A versão nova só é registrada no fim: se algo falhar, a Central oferece a atualização de novo.
register_version() {
    python3 - "$app/portable.json" "$1" "$distribution" <<'PYTHON'
import json, os, sys
path, version, distribution = sys.argv[1:]
if not version:
    try:
        with open(path, encoding='utf-8') as current: version = json.load(current)['version']
    except (OSError, ValueError, KeyError, TypeError): version = '0.0.0'
with open(path + '.new', 'w', encoding='utf-8') as out:
    json.dump({'mode': 'portable', 'version': version, 'distribution': distribution}, out, ensure_ascii=False)
os.replace(path + '.new', path)
PYTHON
}
register_version ''
python3 -m venv "$app/venv"
"$app/venv/bin/python" -m pip install --disable-pip-version-check --no-input 'PySide6>=6.7,<7'

# Os temas ficam disponíveis no perfil, mas nenhum é aplicado durante a instalação.
python3 "$app/callas-appearance.py" provision "$tmp/stage"

cat > "$tmp/callas-update-askpass" <<ASKPASS
#!/bin/sh
exec "$app/venv/bin/python" "$app/callas-update-gui.py" --askpass
ASKPASS
install -m 0755 "$tmp/callas-update-askpass" "$app/callas-update-askpass"

cat > "$tmp/io.github.Callas157.AtualizadorDoSistema.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Central Callas OS
Comment=Programas, atualizações e configurações para KDE Plasma
Exec="$app/venv/bin/python" "$app/callas-update-gui.py"
TryExec=$app/venv/bin/python
Icon=$icons/callas-update.svg
Terminal=false
Categories=System;
Keywords=Callas;Plasma;Fedora;CachyOS;Bazzite;Flatpak;
StartupNotify=true
StartupWMClass=io.github.Callas157.AtualizadorDoSistema
DESKTOP
python3 - "$tmp/stage" > "$tmp/callas-update.svg" <<'PYTHON'
import importlib.util, sys
spec = importlib.util.spec_from_file_location('art', sys.argv[1] + '/glass-art.py')
art = importlib.util.module_from_spec(spec); spec.loader.exec_module(art)
sys.stdout.buffer.write(art.central())
PYTHON
install -m 0644 "$tmp/io.github.Callas157.AtualizadorDoSistema.desktop" "$applications/io.github.Callas157.AtualizadorDoSistema.desktop"
install -m 0644 "$tmp/callas-update.svg" "$icons/callas-update.svg"
if command -v update-desktop-database >/dev/null; then update-desktop-database "$applications" || true; fi
if command -v kbuildsycoca6 >/dev/null; then kbuildsycoca6 >/dev/null 2>&1 || true; fi
# O Plasma guarda os ícones na memória; este aviso faz a barra e o menu lerem o novo.
if command -v gdbus >/dev/null; then
    gdbus emit --session --object-path /KIconLoader --signal org.kde.KIconLoader.iconChanged 0 >/dev/null 2>&1 || true
fi
register_version "$version"
# Os programas próprios já instalados recebem a versão nova e reiniciam sozinhos, sem a Central.
"$app/venv/bin/python" "$app/callas-extras.py" --programas || true
printf 'Central Callas OS %s instalada para %s. Abra-a pelo menu do KDE Plasma.\n' "$version" "$distribution"
printf 'Instalação por usuário: %s\n' "$app"
printf 'Revisão instalada: %s\n' "$commit"
