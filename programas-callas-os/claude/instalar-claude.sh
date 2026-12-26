#!/usr/bin/env bash
# Instala ou atualiza o aplicativo oficial do Claude (Chat e Claude Code) no
# Callas OS, Arch Linux e derivados, Bazzite, Fedora e openSUSE. O pacote é
# baixado da Anthropic, conferido e instalado sem modificações na pasta do
# usuário. No Debian e no Ubuntu, o mesmo pacote é entregue ao APT.
# Remover: instalar-claude.sh --remover
set -euo pipefail

BASE='https://downloads.claude.ai/claude-desktop'
# Impressão digital publicada em https://code.claude.com/docs/en/desktop-linux
CHAVE='31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE'
MARCA='X-Callas-Claude=true'

# Segundos para o aplicativo encerrar sozinho antes de ser forçado.
ESPERA=30

tmp=''
novo=''
reabrir=''

falhar() { printf 'Erro: %s\n' "$*" >&2; exit 1; }
etapa() { printf '==> %s\n' "$*"; }

# Também roda quando algo falha ou é interrompido: devolve a versão anterior e
# reabre o aplicativo que a atualização tinha fechado.
limpar() {
    if [[ -n $novo && -d $novo/anterior && ! -e $app ]]; then mv -- "$novo/anterior" "$app" || true; fi
    if [[ -n $reabrir ]]; then abrir_claude || true; fi
    [[ -z $tmp ]] || rm -rf -- "$tmp"
    [[ -z $novo ]] || rm -rf -- "$novo"
}

# A Central não tem terminal: nela a senha é pedida pela janela do SUDO_ASKPASS.
elevar() { sudo ${SUDO_ASKPASS:+-A} "$@"; }

gerenciador() {
    if command -v pacman >/dev/null; then echo pacman
    elif [[ -e /run/ostree-booted ]]; then echo imagem
    elif command -v dnf >/dev/null; then echo dnf
    elif command -v zypper >/dev/null; then echo zypper
    elif command -v apt-get >/dev/null; then echo apt
    else echo outro; fi
}

versao_apt() { dpkg-query -W -f '${db:Status-Status} ${Version}\n' claude-desktop 2>/dev/null | sed -n 's/^installed //p'; }

versao_instalada() {
    if [[ -n $pelo_apt ]]; then versao_apt
    elif [[ -x $app/claude-desktop ]]; then cat "$raiz/versao" 2>/dev/null || true; fi
}

baixar() { curl -fsSL --retry 3 --connect-timeout 20 "$1" -o "$2"; }

sha256() { sha256sum "$1" | cut -d' ' -f1; }

# Só conta o que roda a partir da pasta do aplicativo. O Claude do terminal, a
# Central e outros programas com nome parecido ficam de fora.
processos_claude() {
    local pasta pid destino
    pasta=$(readlink -f -- "$app") || return 0
    # Processos de outros usuários não podem ser lidos e são ignorados.
    while IFS=$'\t' read -r pid destino; do
        [[ $destino != "$pasta/"* ]] || echo "${pid#/proc/}"
    done < <(find /proc/[0-9]*/exe -maxdepth 0 -printf '%h\t%l\n' 2>/dev/null || true)
}

claude_aberto() { [[ -n $(processos_claude) ]]; }

# Se o comando nasceu dentro do Claude, fechar o aplicativo o encerraria no meio.
exigir_fora_do_claude() {
    local pid=$$ abertos
    abertos=" $(processos_claude | tr '\n' ' ')"
    while [[ $pid =~ ^[0-9]+$ ]] && ((pid > 1)); do
        [[ $abertos != *" $pid "* ]] ||
            falhar 'Esta atualização foi iniciada de dentro do Claude e fecharia junto com ele. Abra a Central pelo menu de aplicativos e tente de novo.'
        pid=$(sed -n 's/^PPid:[[:space:]]*//p' "/proc/$pid/status" 2>/dev/null || true)
    done
}

# Espera os processos informados (ou todos os do Claude) saírem.
esperar_fim() {
    local limite=$((SECONDS + $1)) pid abertos vivo
    shift
    while :; do
        abertos=" $(processos_claude | tr '\n' ' ')"
        [[ $abertos != ' ' ]] || return 0
        vivo=''
        (($#)) || vivo=1
        for pid in "$@"; do [[ $abertos != *" $pid "* ]] || vivo=1; done
        [[ -n $vivo ]] || return 0
        ((SECONDS < limite)) || return 1
        sleep 0.3
    done
}

# Pede ao processo principal que saia, como em Sair no ícone da bandeja, e só
# força o que continuar aberto.
fechar_claude() {
    local pid pai
    local -a todos principais=()
    mapfile -t todos < <(processos_claude)
    ((${#todos[@]})) || return 0
    etapa 'Fechando o Claude'
    reabrir=1
    for pid in "${todos[@]}"; do
        # Os auxiliares são encerrados pelo próprio aplicativo ao sair.
        pai=$(sed -n 's/^PPid:[[:space:]]*//p' "/proc/$pid/status" 2>/dev/null || true)
        [[ " ${todos[*]} " != *" $pai "* ]] || continue
        tr '\0' '\n' < "/proc/$pid/cmdline" 2>/dev/null | grep -q '^--type=' || principais+=("$pid")
    done
    if ((${#principais[@]})); then
        kill -s TERM "${principais[@]}" 2>/dev/null || true
        esperar_fim "$ESPERA" "${principais[@]}" || true
    fi
    if esperar_fim 5; then return 0; fi
    mapfile -t todos < <(processos_claude)
    kill -s KILL "${todos[@]}" 2>/dev/null || true
    if esperar_fim 5; then return 0; fi
    falhar 'O Claude não fechou. Nada foi alterado; reinicie o computador e tente de novo.'
}

# Abre em um escopo próprio, como o menu do KDE faz, para não fechar com a Central.
abrir_claude() {
    local id i programa="$raiz/abrir"
    local -a comando=()
    reabrir=''
    [[ -z $pelo_apt ]] || programa="$app/claude-desktop"
    if systemd-run --user --scope --quiet --collect -- true >/dev/null 2>&1; then
        id=$(grep -lxF "$MARCA" "$applications"/*.desktop 2>/dev/null | sed -n '1s/.*\/\(.*\)\.desktop$/\1/p' || true)
        id=${id:-com.anthropic.Claude}
        comando=(systemd-run --user --scope --quiet --collect "--unit=app-${id//-/\\x2d}-$$.scope" --)
    fi
    etapa 'Abrindo o Claude novamente'
    # Estas duas variáveis são da Central e não devem chegar ao aplicativo.
    env -u SUDO_ASKPASS -u PYTHONUNBUFFERED setsid "${comando[@]}" "$programa" </dev/null >/dev/null 2>&1 &
    for ((i = 0; i < 30; i++)); do
        if claude_aberto; then
            # Confere se continua aberto, e não só se começou.
            sleep 2
            if claude_aberto; then return 0; fi
            break
        fi
        sleep 0.3
    done
    printf 'O Claude não abriu sozinho. Abra-o pelo menu de aplicativos.\n'
    return 1
}

concluir() {
    if [[ -z $reabrir ]]; then
        printf 'Claude %s instalado. Abra-o pelo menu de aplicativos e entre na sua conta.\n' "$versao"
    elif abrir_claude; then
        printf 'Claude %s instalado e aberto novamente.\n' "$versao"
    else
        printf 'Claude %s instalado, mas ele não abriu sozinho. Abra-o pelo menu de aplicativos.\n' "$versao"
    fi
}

exigir_fechado() {
    ! claude_aberto || falhar 'O Claude está aberto. Feche-o também pelo ícone da bandeja e execute o comando novamente.'
}

atualizar_menu() {
    if command -v update-desktop-database >/dev/null; then update-desktop-database "$applications" 2>/dev/null || true; fi
    if command -v kbuildsycoca6 >/dev/null; then kbuildsycoca6 >/dev/null 2>&1 || true; fi
}

apagar_atalhos() {
    local arquivo
    for arquivo in "$applications"/*.desktop; do
        [[ -f $arquivo ]] || continue
        if grep -qxF "$MARCA" "$arquivo"; then rm -f -- "$arquivo"; fi
    done
}

remover() {
    if [[ -n $pelo_apt ]]; then
        [[ -n $(versao_apt) ]] || falhar 'O Claude não está instalado.'
        elevar apt-get remove -y claude-desktop || falhar 'O APT não removeu o Claude.'
        printf 'Claude removido. Suas conversas e configurações foram preservadas.\n'
        return
    fi
    exigir_fechado
    local autostart="${XDG_CONFIG_HOME:-$HOME/.config}/autostart/claude-desktop.desktop" icone
    if [[ -f $autostart ]] && grep -qF "$app/" "$autostart"; then rm -f -- "$autostart"; fi
    if [[ -d $raiz ]]; then
        for icone in "$icons"/*/apps/claude-desktop.png; do rm -f -- "$icone"; done
    fi
    apagar_atalhos
    rm -rf -- "$raiz"
    atualizar_menu
    printf 'Claude removido. Suas conversas e configurações foram preservadas.\n'
}

preparar_dependencias() {
    local -a faltam=()
    local pacote comando
    if [[ -n $pelo_apt ]]; then
        # As bibliotecas e a permissão da sandbox vêm com o próprio pacote.
        for pacote in curl gnupg; do
            [[ $(dpkg-query -W -f '${db:Status-Status}' "$pacote" 2>/dev/null || true) == installed ]] || faltam+=("$pacote")
        done
        etapa 'Atualizando a lista de pacotes'
        elevar apt-get update || printf 'Aviso: a lista de pacotes não foi atualizada por completo.\n' >&2
        if ((${#faltam[@]})); then
            elevar apt-get install -y "${faltam[@]}" || falhar 'O APT não instalou as dependências.'
        fi
        return
    fi
    if [[ $sistema == pacman ]]; then
        mapfile -t faltam < <(pacman -T curl gnupg tar xz zstd git gtk3 nss alsa-lib libnotify libsecret libxss libxtst at-spi2-core mesa xdg-utils || true)
        if ((${#faltam[@]})); then
            etapa "Instalando dependências: ${faltam[*]}"
            local -a instalar=(pacman -S --needed --noconfirm)
            # No Callas OS, este auxiliar instala sem senha e protege o kernel e a NVIDIA.
            [[ -x /usr/local/libexec/callas-native ]] && instalar=(/usr/local/libexec/callas-native --install)
            elevar "${instalar[@]}" "${faltam[@]}" ||
                falhar 'O Pacman não instalou as dependências. Atualize o sistema e execute o comando novamente.'
        fi
    elif [[ $sistema == dnf ]]; then
        for pacote in curl gnupg2 tar xz zstd git-core gtk3 nss alsa-lib libnotify libsecret libXScrnSaver libXtst at-spi2-core mesa-libgbm xdg-utils; do
            rpm -q --whatprovides "$pacote" >/dev/null 2>&1 || faltam+=("$pacote")
        done
        if ((${#faltam[@]})); then
            etapa "Instalando dependências: ${faltam[*]}"
            elevar dnf install -y "${faltam[@]}" || falhar 'O DNF não instalou as dependências.'
        fi
    elif [[ $sistema == zypper ]]; then
        for pacote in curl gpg2 tar xz zstd git-core libgtk-3-0 mozilla-nss libasound2 libnotify4 libsecret-1-0 libXss1 libXtst6 libatspi0 libgbm1 xdg-utils; do
            rpm -q --whatprovides "$pacote" >/dev/null 2>&1 || faltam+=("$pacote")
        done
        if ((${#faltam[@]})); then
            etapa "Instalando dependências: ${faltam[*]}"
            elevar zypper --non-interactive install "${faltam[@]}" || falhar 'O Zypper não instalou as dependências.'
        fi
    fi
    for comando in curl gpg tar xz zstd sha256sum unshare; do
        command -v "$comando" >/dev/null || falhar "O comando $comando não está disponível no sistema."
    done
    # Sem este recurso do kernel o aplicativo só abriria com a sandbox desligada.
    unshare --user true 2>/dev/null ||
        falhar 'Este kernel bloqueia namespaces de usuário, necessários para a sandbox do Claude. Use o kernel padrão da distribuição.'
}

# Exige uma assinatura válida feita pela chave fixada, não por outra do arquivo.
assinatura_oficial() {
    awk -v chave="$CHAVE" '
        $2 == "GOODSIG" { boa = 1 }
        $2 == "VALIDSIG" && $NF == chave { oficial = 1 }
        END { exit !(boa && oficial) }' "$tmp/status"
}

# A Anthropic publica o índice com assinatura separada (Release.gpg) e embutida
# (InRelease). Em dezembro de 2026 a embutida foi publicada quebrada; basta uma
# das duas ser válida e feita pela chave oficial.
baixar_indice() {
    local origem="$BASE/apt/stable/dists/stable"
    if baixar "$origem/Release" "$tmp/Release" 2>"$tmp/erro" && baixar "$origem/Release.gpg" "$tmp/Release.gpg" 2>>"$tmp/erro" &&
        gpg --homedir "$gnupg" --batch --status-file "$tmp/status" \
            --verify "$tmp/Release.gpg" "$tmp/Release" 2>>"$tmp/erro" && assinatura_oficial; then
        return 0
    fi
    rm -f -- "$tmp/Release" "$tmp/status"
    if baixar "$origem/InRelease" "$tmp/InRelease" 2>>"$tmp/erro" &&
        gpg --homedir "$gnupg" --batch --status-file "$tmp/status" \
            --output "$tmp/Release" --decrypt "$tmp/InRelease" 2>>"$tmp/erro" && assinatura_oficial; then
        return 0
    fi
    cat "$tmp/erro" >&2
    falhar 'Não foi possível confirmar a assinatura oficial da Anthropic no índice.'
}

# Cadeia de confiança: chave fixada -> índice -> Packages -> pacote .deb.
baixar_pacote() {
    local gnupg="$tmp/gnupg" validade esperado indice="main/binary-$arch/Packages" arquivo
    install -d -m 0700 "$gnupg"
    baixar "$BASE/key.asc" "$tmp/key.asc" || falhar 'Não foi possível acessar downloads.claude.ai.'
    gpg --homedir "$gnupg" --batch --quiet --import "$tmp/key.asc" 2>/dev/null || falhar 'A chave de assinatura baixada é inválida.'
    baixar_indice
    validade=$(sed -n 's/^Valid-Until: //p' "$tmp/Release")
    if [[ -n $validade ]] && (( $(date -d "$validade" +%s) < $(date +%s) )); then
        falhar 'O índice da Anthropic está vencido. Confira a data do computador e tente novamente.'
    fi

    esperado=$(awk -v nome="$indice" '/^SHA256:/ { s = 1; next } /^[^ ]/ { s = 0 } s && $3 == nome { print $1; exit }' "$tmp/Release")
    [[ $esperado =~ ^[0-9a-f]{64}$ ]] || falhar "Não há pacote do Claude para $arch."
    baixar "$BASE/apt/stable/dists/stable/$indice" "$tmp/Packages" || falhar 'Não foi possível baixar a lista de versões.'
    [[ $(sha256 "$tmp/Packages") == "$esperado" ]] || falhar 'A lista de versões não corresponde ao índice assinado.'

    awk -v RS='' -v OFS='\t' '{
        p = v = f = s = ""
        n = split($0, linhas, "\n")
        for (i = 1; i <= n; i++) {
            if (linhas[i] ~ /^Package: /) p = substr(linhas[i], 10)
            else if (linhas[i] ~ /^Version: /) v = substr(linhas[i], 10)
            else if (linhas[i] ~ /^Filename: /) f = substr(linhas[i], 11)
            else if (linhas[i] ~ /^SHA256: /) s = substr(linhas[i], 9)
        }
        if (p == "claude-desktop" && v != "" && f != "" && s != "") print v, f, s
    }' "$tmp/Packages" | sort -t $'\t' -k1,1V > "$tmp/versoes"
    IFS=$'\t' read -r versao arquivo esperado < <(tail -n 1 "$tmp/versoes") || falhar 'Nenhuma versão do Claude foi encontrada.'

    [[ $(versao_instalada) != "$versao" ]] || return 0
    exigir_fora_do_claude
    etapa "Baixando o Claude $versao"
    local progresso=--progress-bar
    [[ -t 2 ]] || progresso=-sS
    curl -fL "$progresso" --retry 3 --connect-timeout 20 "$BASE/apt/stable/$arquivo" -o "$novo/claude.deb" ||
        falhar 'O download do Claude falhou.'
    [[ $(sha256 "$novo/claude.deb") == "$esperado" ]] || falhar 'O pacote baixado não corresponde à soma SHA-256 oficial.'
}

# Lê o formato ar do .deb diretamente: o Bazzite pode não ter ar nem dpkg.
extrair_deb() {
    local deb="$1" destino="$2" posicao=8 total cabecalho nome tamanho filtro
    total=$(stat -c %s "$deb")
    while ((posicao + 60 <= total)); do
        cabecalho=$(dd if="$deb" iflag=skip_bytes,count_bytes skip="$posicao" count=60 status=none | tr -d '\n')
        nome=${cabecalho:0:16}; nome=${nome%% *}; nome=${nome%/}
        tamanho=${cabecalho:48:10}; tamanho=${tamanho%% *}
        [[ $tamanho =~ ^[0-9]+$ ]] || falhar 'O pacote tem um formato desconhecido.'
        posicao=$((posicao + 60))
        case "$nome" in
            data.tar.zst) filtro=--zstd ;;
            data.tar.xz) filtro=--xz ;;
            data.tar.gz) filtro=--gzip ;;
            *) posicao=$((posicao + tamanho + tamanho % 2)); continue ;;
        esac
        dd if="$deb" iflag=skip_bytes,count_bytes skip="$posicao" count="$tamanho" bs=1M status=none |
            tar "$filtro" -x --no-same-owner -C "$destino" || falhar 'Não foi possível extrair o pacote.'
        return 0
    done
    falhar 'O pacote não contém os arquivos do aplicativo.'
}

conferir_bibliotecas() {
    local ausentes
    ausentes=$(ldd "$1/claude-desktop" 2>/dev/null | awk '/not found/ { print $1 }' | sort -u | tr '\n' ' ' || true)
    [[ -z $ausentes ]] || falhar "Faltam bibliotecas no sistema: $ausentes"
}

criar_atalhos() {
    local id origem tamanho largura maior=0 icone=claude-desktop
    # O KDE e o login pelo navegador localizam o aplicativo por este nome.
    id=$(grep -aoE '"desktopName"[[:space:]]*:[[:space:]]*"[A-Za-z0-9._-]+\.desktop"' "$app/resources/app.asar" |
        sed -n '1s/.*"\([^"]*\)\.desktop"$/\1/p' || true)
    id=${id:-com.anthropic.Claude}
    for origem in "$raiz"/icones/*/apps/claude-desktop.png; do
        [[ -f $origem ]] || continue
        tamanho=${origem%/apps/*}; tamanho=${tamanho##*/}
        install -Dm 0644 "$origem" "$icons/$tamanho/apps/claude-desktop.png"
        # O menu do KDE pode manter em cache que o nome não existe; o caminho
        # completo do maior ícone oficial não depende desse cache.
        largura=${tamanho%%x*}
        if [[ $largura =~ ^[0-9]+$ ]] && ((largura > maior)); then maior=$largura; icone=$origem; fi
    done
    # Se o pacote mudar o nome do ícone, usa o maior PNG que ele trouxer.
    if ((maior == 0)); then
        origem=$(find "$raiz/icones" "$app/resources" -type f -name '*.png' \( -path "$raiz/icones/*" -o -iname '*icon*' \) \
            -printf '%s\t%p\n' 2>/dev/null | sort -rn | sed -n '1s/^[0-9]*\t//p' || true)
        [[ -n $origem ]] || falhar 'O pacote oficial não trouxe o ícone do Claude.'
        icone=$origem
    fi
    install -d "$applications"
    apagar_atalhos
    # O navegador aberto pelo Claude herdaria CHROME_DESKTOP, pensaria ser o
    # próprio Claude e não devolveria o login. Este xdg-open remove a variável.
    install -d "$raiz/bin"
    cat > "$raiz/bin/xdg-open" <<'XDG'
#!/bin/sh
unset CHROME_DESKTOP
PATH=${PATH#"${0%/*}:"}
exec xdg-open "$@"
XDG
    cat > "$raiz/abrir" <<'ABRIR'
#!/bin/sh
raiz=${0%/*}
PATH="$raiz/bin:$PATH"
export PATH
exec "$raiz/app/claude-desktop" "$@"
ABRIR
    chmod 0755 "$raiz/bin/xdg-open" "$raiz/abrir"
    cat > "$applications/$id.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Claude
Comment=Chat e Claude Code
Exec="$raiz/abrir" %u
TryExec=$raiz/abrir
Icon=$icone
Terminal=false
Categories=Development;Utility;Network;
Keywords=Claude;Code;Chat;IA;
MimeType=x-scheme-handler/claude;
StartupNotify=true
StartupWMClass=$id
$MARCA
DESKTOP
    atualizar_menu
    if command -v xdg-mime >/dev/null; then xdg-mime default "$id.desktop" x-scheme-handler/claude 2>/dev/null || true; fi
}

main() {
    ((EUID != 0)) || falhar 'Execute como usuário comum, sem sudo.'
    local data_home="${XDG_DATA_HOME:-$HOME/.local/share}" versao='' sistema pelo_apt=''
    [[ $data_home = /* ]] || falhar 'XDG_DATA_HOME precisa ser um caminho absoluto.'
    raiz="$data_home/callas-claude"
    app="$raiz/app"
    applications="$data_home/applications"
    icons="$data_home/icons/hicolor"
    sistema=$(gerenciador)
    # Uma instalação anterior na pasta do usuário continua sendo atualizada nela.
    if [[ $sistema == apt && ! -d $app ]]; then pelo_apt=1; app=/usr/lib/claude-desktop; fi

    case "${1:-}" in
        '') ;;
        --remover) remover; return ;;
        *) falhar "Opção desconhecida: $1" ;;
    esac

    case "$(uname -m)" in
        x86_64) arch=amd64 ;;
        aarch64) arch=arm64 ;;
        *) falhar 'O Claude só está disponível para x86_64 e ARM de 64 bits.' ;;
    esac
    [[ -n $pelo_apt || ! -e /usr/lib/claude-desktop/claude-desktop ]] ||
        falhar 'O Claude já está instalado pelo gerenciador de pacotes. Remova esse pacote antes de usar este instalador.'

    preparar_dependencias
    trap limpar EXIT
    tmp=$(mktemp -d)
    if [[ -n $pelo_apt ]]; then
        novo="$tmp/pacote"
        mkdir "$novo"
    else
        install -d "$raiz"
        novo=$(mktemp -d "$raiz/.novo.XXXXXX")
    fi

    etapa 'Conferindo a versão oficial'
    baixar_pacote
    if [[ -n $pelo_apt ]]; then
        if [[ -f $novo/claude.deb ]]; then
            fechar_claude
            etapa 'Instalando'
            elevar env DEBIAN_FRONTEND=noninteractive apt-get install -y "$novo/claude.deb" || falhar 'O APT não instalou o Claude.'
        fi
        concluir
        return
    fi
    if [[ -f $novo/claude.deb ]]; then
        etapa 'Instalando'
        mkdir "$novo/pacote"
        extrair_deb "$novo/claude.deb" "$novo/pacote"
        local origem="$novo/pacote/usr/lib/claude-desktop"
        [[ -x $origem/claude-desktop && -f $origem/resources/app.asar ]] || falhar 'O pacote oficial mudou de estrutura.'
        conferir_bibliotecas "$origem"
        fechar_claude
        [[ ! -d $app ]] || mv -- "$app" "$novo/anterior"
        if ! mv -- "$origem" "$app"; then
            [[ ! -d $novo/anterior ]] || mv -- "$novo/anterior" "$app"
            falhar 'Não foi possível gravar o aplicativo.'
        fi
        printf '%s\n' "$versao" > "$raiz/versao"
        rm -rf -- "$raiz/icones"
        [[ ! -d $novo/pacote/usr/share/icons/hicolor ]] || mv -- "$novo/pacote/usr/share/icons/hicolor" "$raiz/icones"
    fi
    criar_atalhos
    printf 'Ícone: %s\n' "$(sed -n 's/^Icon=//p' "$applications"/*.desktop | grep -F "$raiz/" | sed -n 1p)"
    concluir
}

main "$@"
