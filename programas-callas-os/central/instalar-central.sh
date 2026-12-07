#!/usr/bin/env bash
set -euo pipefail

repo='Callas157/arch-install'
api="https://api.github.com/repos/$repo/git/ref/heads/main"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT

fail() { printf 'Erro: %s\n' "$*" >&2; exit 1; }

command -v curl >/dev/null || fail 'Instale curl e execute o comando do README novamente.'
command -v sudo >/dev/null || fail 'O comando sudo é necessário para instalar o atalho da Central.'
desktop=${XDG_CURRENT_DESKTOP//;/\:}
shopt -s nocasematch
if [[ ":$desktop:" != *:kde:* && ":$desktop:" != *:plasma:* && ${KDE_FULL_SESSION:-} != true ]]; then
    fail 'Execute este comando em uma sessão gráfica KDE Plasma.'
fi
shopt -u nocasematch

if ! command -v python3 >/dev/null; then
    [[ -r /etc/os-release ]] || fail 'Não consegui identificar a distribuição para instalar Python.'
    . /etc/os-release
    atomic_identity="${ID:-} ${VARIANT_ID:-} ${ID_LIKE:-}"
    case "$atomic_identity" in
        *bazzite*|*silverblue*|*kinoite*|*ublue*|*fedora-coreos*)
            sudo rpm-ostree install python3 python3-pip
            fail 'O Python foi adicionado à imagem do sistema. Reinicie e execute o comando do README novamente.' ;;
        *arch*|*cachyos*|*manjaro*|*endeavouros*) sudo pacman -S --needed --noconfirm python python-pip ;;
        *fedora*|*nobara*|*rhel*) sudo dnf install -y python3 python3-pip ;;
        *debian*|*ubuntu*|*linuxmint*|*pop*) sudo apt-get update; sudo apt-get install -y python3 python3-venv python3-pip ;;
        *opensuse*|*suse*) sudo zypper --non-interactive install python3 python3-pip ;;
        *) fail 'Instale Python 3 e execute o comando do README novamente.' ;;
    esac
fi

if ! python3 -m venv "$tmp/check-venv" >/dev/null 2>&1; then
    [[ -r /etc/os-release ]] || fail 'Python não inclui o módulo venv e não consegui identificar a distribuição.'
    . /etc/os-release
    atomic_identity="${ID:-} ${VARIANT_ID:-} ${ID_LIKE:-}"
    case "$atomic_identity" in
        *bazzite*|*silverblue*|*kinoite*|*ublue*|*fedora-coreos*)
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
commit=$(curl -fsSL "$api" | python3 -c 'import json,sys; print(json.load(sys.stdin)["object"]["sha"])')
[[ $commit =~ ^[0-9a-f]{40}$ ]] || fail 'O GitHub retornou uma revisão inválida.'
base="https://raw.githubusercontent.com/$repo/$commit"
fetch() { curl -fsSL "$base/$1" -o "$tmp/$2"; }
fetch programas-callas-os/atualizador/callas-update-gui.py callas-update-gui.py
fetch programas-callas-os/central/callas-central-portable.py callas-central-portable.py

python3 "$tmp/callas-central-portable.py" --check-plasma
platform=$(python3 "$tmp/callas-central-portable.py" --platform) || fail 'Esta distribuição não está na lista de gerenciadores compatíveis.'
distribution=$(printf '%s' "$platform" | python3 -c 'import json,sys; print(json.load(sys.stdin)["name"])')

app='/opt/callas-central'
sudo install -d -m 0755 "$app"
sudo install -m 0755 "$tmp/callas-update-gui.py" "$app/callas-update-gui.py"
sudo install -m 0755 "$tmp/callas-central-portable.py" "$app/callas-central-portable.py"
printf '{"mode":"portable","distribution":%s}\n' "$(printf '%s' "$distribution" | python3 -c 'import json,sys; print(json.dumps(sys.stdin.read()))')" > "$tmp/portable.json"
sudo install -m 0644 "$tmp/portable.json" "$app/portable.json"
sudo python3 -m venv "$app/venv"
sudo "$app/venv/bin/python" -m pip install --disable-pip-version-check --no-input 'PySide6>=6.7,<7'
cat > "$tmp/callas-update-askpass" <<'ASKPASS'
#!/bin/sh
exec /opt/callas-central/venv/bin/python /opt/callas-central/callas-update-gui.py --askpass
ASKPASS
sudo install -m 0755 "$tmp/callas-update-askpass" "$app/callas-update-askpass"

sudo install -d -m 0755 /usr/share/applications /usr/share/icons/hicolor/scalable/apps
cat > "$tmp/io.github.Callas157.AtualizadorDoSistema.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Central Callas OS
Comment=Programas, atualizações e configurações para KDE Plasma
Exec=/opt/callas-central/venv/bin/python /opt/callas-central/callas-update-gui.py
TryExec=/opt/callas-central/venv/bin/python
Icon=callas-update
Terminal=false
Categories=System;
Keywords=Callas;Plasma;Fedora;CachyOS;Bazzite;Flatpak;
StartupNotify=true
StartupWMClass=io.github.Callas157.AtualizadorDoSistema
DESKTOP
cat > "$tmp/callas-update.svg" <<'SVG'
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64"><rect x="3" y="3" width="58" height="58" rx="16" fill="#08090b" stroke="#2b3e4c"/><path d="M46 22a17 17 0 0 0-27-2l-4 5m0-10v10h10m-7 17a17 17 0 0 0 27 2l4-5m0 10V39H39" fill="none" stroke="#57cff4" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/></svg>
SVG
sudo install -m 0644 "$tmp/io.github.Callas157.AtualizadorDoSistema.desktop" /usr/share/applications/io.github.Callas157.AtualizadorDoSistema.desktop
sudo install -m 0644 "$tmp/callas-update.svg" /usr/share/icons/hicolor/scalable/apps/callas-update.svg
if command -v update-desktop-database >/dev/null; then sudo update-desktop-database /usr/share/applications; fi
printf 'Central Callas OS instalada para %s. Abra-a pelo menu do KDE Plasma.\n' "$distribution"
printf 'Revisão instalada: %s\n' "$commit"
