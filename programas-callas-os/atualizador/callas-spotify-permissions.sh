#!/usr/bin/bash
# Prepare native Spotify for user-run Spicetify. Never run Spicetify as root.
set -Eeuo pipefail
export PATH=/usr/bin:/bin
(( EUID == 0 )) || { printf 'Este ajuste de permissões requer root.\n' >&2; exit 1; }
(( $# <= 1 )) || exit 1
usuario=${1:-}
if [[ -z $usuario ]]; then
  [[ -r /etc/callas-os/log-user ]] || { echo 'Usuário do Callas OS não configurado.' >&2; exit 1; }
  read -r usuario < /etc/callas-os/log-user
fi
uid=$(id -u -- "$usuario")
[[ $uid =~ ^[0-9]+$ && $uid != 0 ]] || { echo 'É necessário um usuário normal.' >&2; exit 1; }
if pacman -Q spotify >/dev/null 2>&1; then
  :
else
  codigo=$?
  [[ $codigo == 1 ]] || { echo 'Não consegui consultar o banco de pacotes do Spotify.' >&2; exit 1; }
  # No Spotify is normal before the migration installs the missing package.
  printf 'Spotify nativo ainda não instalado; permissões serão aplicadas após instalar.\n'
  exit 0
fi
spotify=/opt/spotify
apps="$spotify/Apps"
verificar_pasta() {
  [[ -d $1 && ! -L $1 ]] || { printf 'Pasta Spotify ausente ou simbólica: %s\n' "$1" >&2; exit 1; }
}
revogar_acl_legada() {
  local acl
  acl=$(getfacl -c -p -n -E -- "$1")
  if grep -Fxq "user:$uid:rwx" <<< "$acl"; then
    setfacl -n -x "u:$uid" -- "$1"
  fi
}

verificar_pasta "$spotify"
# Remove the old grant before inspecting children. Keep other entries and masks.
revogar_acl_legada "$spotify"
verificar_pasta "$apps"

if [[ -d $apps/xpui && ! -L $apps/xpui ]]; then
  # Existing extracted resources can still be edited. Replacing Apps itself
  # (upstream initial apply/restore) requires a separate user-owned installation.
  acl_apps=$(getfacl -c -p -n -E -- "$apps")
  if grep -q '^mask::' <<< "$acl_apps"; then
    if grep -Fxq 'mask::rwx' <<< "$acl_apps"; then
      setfacl -n -m "u:$uid:rwx" -- "$apps"
    else
      printf 'Spotify: a máscara de permissões aplicada a Apps foi preservada.\n'
    fi
  else
    setfacl -m "u:$uid:rwx" -- "$apps"
  fi
  printf 'Spotify: personalização existente em Apps preservada para %s.\n' "$usuario"
else
  revogar_acl_legada "$apps"
  printf 'Spotify: recursos originais preservados com a instalação de sistema protegida.\n'
fi
printf 'A primeira aplicação e a restauração do Spicetify exigem uma cópia do Spotify no perfil do usuário.\n'
