#!/usr/bin/env bash
# Remove a Central Callas OS instalada por instalar-central.sh neste usuário.
# Os aplicativos instalados por ela e os arquivos pessoais são preservados.
# Se o tema anterior não puder ser restaurado: desinstalar-central.sh --sem-restaurar
set -euo pipefail

fail() { printf 'Erro: %s\n' "$*" >&2; exit 1; }

central_aberta() {
    local processo argumento
    for processo in /proc/[0-9]*; do
        [[ -O $processo ]] || continue
        while IFS= read -r -d '' argumento; do
            [[ $argumento != "$app/callas-update-gui.py" ]] || return 0
        done 2>/dev/null < "$processo/cmdline" || true
    done
    return 1
}

tema_callas() {
    local valor
    for valor in "$(kreadconfig6 --file kdeglobals --group General --key ColorScheme 2>/dev/null || true)" \
        "$(kreadconfig6 --file kdeglobals --group Icons --key Theme 2>/dev/null || true)" \
        "$(kreadconfig6 --file plasmarc --group Theme --key name 2>/dev/null || true)"; do
        [[ $valor != Callas-* ]] || return 0
    done
    return 1
}

restaurar_aparencia() {
    if [[ -f $state_home/callas-appearance/settings.json ]] &&
        python3 -c 'import json,sys; sys.exit(not json.load(open(sys.argv[1], encoding="utf-8")).get("original"))' \
            "$state_home/callas-appearance/settings.json" 2>/dev/null; then
        printf 'Restaurando a aparência anterior...\n'
        python3 "$app/callas-appearance.py" restore ||
            fail 'Não consegui restaurar a aparência anterior. Nada foi removido. Execute em uma sessão KDE Plasma ou use --sem-restaurar.'
    fi
    # Tema escolhido direto nas Configurações do Sistema: volta ao Breeze.
    tema_callas || return 0
    printf 'Voltando ao tema Breeze...\n'
    local trocar
    for trocar in /usr/lib/plasma-changeicons /usr/libexec/plasma-changeicons \
        /usr/lib64/libexec/plasma-changeicons /usr/lib/*/libexec/plasma-changeicons; do
        [[ ! -x $trocar ]] || { "$trocar" breeze-dark || true; break; }
    done
    plasma-apply-colorscheme BreezeDark || true
    plasma-apply-desktoptheme default || true
    ! tema_callas || fail 'Um tema do Callas OS ainda está em uso. Escolha outro nas Configurações do Sistema ou use --sem-restaurar.'
}

main() {
    ((EUID != 0)) || fail 'Execute como usuário comum, sem sudo.'
    local restaurar=1 data_home="${XDG_DATA_HOME:-$HOME/.local/share}" theme
    config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
    state_home="${XDG_STATE_HOME:-$HOME/.local/state}"
    cache_home="${XDG_CACHE_HOME:-$HOME/.cache}"
    [[ $cache_home = /* ]] || cache_home="$HOME/.cache"
    case "${1:-}" in
        '') ;;
        --sem-restaurar) restaurar='' ;;
        *) fail "Opção desconhecida: $1" ;;
    esac
    [[ $data_home = /* && $config_home = /* && $state_home = /* ]] || fail 'As pastas XDG precisam ser caminhos absolutos.'
    app="$data_home/callas-central"
    if [[ ! -d $app ]]; then
        [[ ! -e /etc/callas-os/release.json ]] || fail 'No Callas OS a Central faz parte do sistema e não é removida por este comando.'
        fail 'A Central Callas OS não está instalada neste usuário.'
    fi
    ! central_aberta || fail 'A Central está aberta. Feche-a e execute o comando novamente.'
    [[ -z $restaurar ]] || restaurar_aparencia

    local dolphin="$data_home/applications/org.kde.dolphin.desktop" kvantum="$config_home/Kvantum"
    # Só remove o atalho do Dolphin criado pela Central, nunca um pessoal.
    if [[ -f $dolphin ]] && head -n 1 "$dolphin" | grep -qxF '# Gerenciado pelo Callas OS Glass'; then rm -f -- "$dolphin"; fi
    local pastas="$data_home/dbus-1/services/org.freedesktop.FileManager1.service"
    if [[ -f $pastas ]] && head -n 1 "$pastas" | grep -qxF '# Gerenciado pelo Callas OS Glass'; then rm -f -- "$pastas"; fi
    # A lista única de vídeos depende da Central; os vídeos e o plugin ficam.
    if [[ -f $config_home/systemd/user/callas-video-sync.path ]]; then
        systemctl --user disable --now callas-video-sync.path >/dev/null 2>&1 || true
        rm -f -- "$config_home/systemd/user/callas-video-sync.path" "$config_home/systemd/user/callas-video-sync.service"
        systemctl --user daemon-reload >/dev/null 2>&1 || true
    fi
    if [[ -f $app/callas-lugares.py && -x $app/venv/bin/python ]]; then
        "$app/venv/bin/python" "$app/callas-lugares.py" --remover || printf 'Aviso: os lugares das janelas não foram removidos.\n' >&2
    fi
    # O relógio por cima dos jogos é configurado pela Central.
    if [[ -f $app/callas-extras.py && -d $data_home/kwin/scripts/callas-relogio-jogos ]]; then
        python3 -I "$app/callas-extras.py" --remove relogio-jogos >/dev/null || printf 'Aviso: o Relógio nos Jogos não foi removido.\n' >&2
    fi
    # Os ícones dos jogos ficam; só para de observar os atalhos novos.
    if [[ -f $app/callas-icones-steam.py ]]; then
        python3 -I -S "$app/callas-icones-steam.py" --remover || printf 'Aviso: a correção dos ícones da Steam não foi removida.\n' >&2
    fi
    # A Epic Games volta ao lugar e ao início que ela mesma define.
    if [[ -f $app/callas-epic.py ]]; then
        python3 -I -S "$app/callas-epic.py" --remover || printf 'Aviso: o ajuste da Epic Games não foi removido.\n' >&2
    fi
    # Nenhum celular continua alcançando este computador.
    if [[ -f $app/callas-remoto.py ]]; then
        python3 "$app/callas-remoto.py" --remover >/dev/null || printf 'Aviso: o controle pelo celular não foi removido.\n' >&2
    fi
    # Tira o ícone ao lado do relógio e o início junto com o sistema.
    if [[ -f $app/callas-bandeja.py ]]; then
        python3 -I -S "$app/callas-bandeja.py" --remover || printf 'Aviso: o ícone da bandeja não foi removido.\n' >&2
    fi
    rm -f -- "$config_home/autostart/callas-appearance.desktop" \
        "$data_home/applications/io.github.Callas157.AtualizadorDoSistema.desktop" \
        "$data_home/icons/hicolor/scalable/apps/callas-update.svg" \
        "$data_home/icons/hicolor/scalable/apps/callas-kde-menu.png" \
        "$data_home/icons/hicolor/scalable/apps/callas-kde-menu-black.png" \
        "$data_home/icons/hicolor/scalable/apps/bazzite-kde-menu.svg"
    for theme in blue black crimson emerald sunset violet; do
        rm -rf -- "$data_home/icons/Callas-$theme" "$data_home/plasma/desktoptheme/Callas-$theme" \
            "$data_home/plasma/look-and-feel/org.callasos.glass.$theme"
        rm -f -- "$data_home/color-schemes/Callas-$theme.colors"
    done
    if [[ -d $kvantum/CallasOSGlassDolphin ]]; then
        rm -rf -- "$kvantum/CallasOSGlassDolphin"
        kwriteconfig6 --file "$kvantum/kvantum.kvconfig" --group Applications --key CallasOSGlassDolphin --delete || true
    fi
    # Sem restaurar, a dock ainda usa este widget invisível.
    [[ -z $restaurar ]] || rm -rf -- "$data_home/plasma/plasmoids/org.callasos.dock-livre"
    rm -rf -- "$state_home/callas-appearance" "$state_home/callas-central" "$cache_home/callas-central" "$app"
    if command -v update-desktop-database >/dev/null; then update-desktop-database "$data_home/applications" 2>/dev/null || true; fi
    if command -v kbuildsycoca6 >/dev/null; then kbuildsycoca6 >/dev/null 2>&1 || true; fi
    printf 'Central Callas OS desinstalada. Seus aplicativos e arquivos pessoais foram preservados.\n'
}

main "$@"
