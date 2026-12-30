#!/usr/bin/env bash
set -Eeuo pipefail

VERSAO="2026.11.15.03"
export PATH=/usr/bin:/bin
export CALLAS_KERNEL_UPDATE_CONTEXT=config
umask 077
BASE_RAW="https://raw.githubusercontent.com/Callas157/arch-install/${CALLAS_RELEASE_REF:-main}"
ASSET_BASE="$BASE_RAW/assets"
PROGRAMAS_BASE="$BASE_RAW/programas-callas-os"
ESTADO_DIR="/var/lib/callas-os"
VERSAO_ARQ="$ESTADO_DIR/config-version"

erro(){ printf 'Erro: %s\n' "$*" >&2; exit 1; }
aviso(){ printf 'Aviso: %s\n' "$*" >&2; }

[[ ${EUID} -eq 0 ]] || erro "Execute este script com sudo."
usuario=${SUDO_USER:-${1:-}}
[[ -n "$usuario" && "$usuario" != root ]] || erro "Não consegui identificar o usuário da sessão."
home=$(getent passwd "$usuario" | cut -d: -f6)
grupo=$(id -gn "$usuario")
[[ -d "$home" ]] || erro "Pasta pessoal de $usuario não encontrada."
[[ -f /etc/arch-release ]] || erro "Este atualizador foi preparado para Arch Linux."

como_usuario() {
  runuser -u "$usuario" -- env -i PATH=/usr/bin:/bin HOME="$home" USER="$usuario" LOGNAME="$usuario" LANG=C.UTF-8 "$@"
}

# Legacy clients bootstrap once through their existing trusted URL. Subsequent
# launches use the installed root-owned staging runner and one immutable commit.
if [[ -z ${CALLAS_RELEASE_DIR:-} ]]; then
  if [[ -e /etc/callas-os/release-keyring.gpg || -L /etc/callas-os/release-keyring.gpg ]]; then
    exec /usr/local/libexec/callas-release "$@"
  fi
  CALLAS_RELEASE_DIR=$(mktemp -d /var/tmp/callas-bootstrap.XXXXXXXX)
  trap 'rm -rf -- "$CALLAS_RELEASE_DIR"' EXIT
  python - "$CALLAS_RELEASE_DIR" <<'BOOTSTRAP'
import hashlib, importlib.util, json, re, sys, urllib.request
from pathlib import Path

api = 'https://api.github.com/repos/Callas157/arch-install'
raw = 'https://raw.githubusercontent.com/Callas157/arch-install'
name = 'programas-callas-os/atualizador/callas-release.py'
git_id = re.compile(r'[0-9a-f]{40}')
limit = 4 * 1024 * 1024

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('Redirecionamento inesperado no GitHub')

def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'CallasOS-Updater', 'Cache-Control': 'no-cache'})
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=30) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Resposta excedeu o limite')
    return data

stage = Path(sys.argv[1])
ref = json.loads(fetch(api + '/git/ref/heads/main'))['object']['sha']
if not isinstance(ref, str) or not git_id.fullmatch(ref):
    raise ValueError('Commit inválido')
tree = json.loads(fetch(api + '/git/trees/' + ref + '?recursive=1'))
if tree.get('truncated'):
    raise ValueError('Árvore incompleta')
entries = [item for item in tree['tree'] if item['path'] == name]
if len(entries) != 1 or entries[0]['type'] != 'blob' or entries[0]['mode'] not in ('100644', '100755'):
    raise ValueError('Preparador ausente ou tipo de arquivo não permitido na árvore')
data = fetch(raw + '/' + ref + '/' + name)
digest = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
if digest != entries[0]['sha']:
    raise ValueError('Preparador diferente do blob publicado')
helper = stage / 'callas-release.py'
helper.write_bytes(data)
spec = importlib.util.spec_from_file_location('callas_release', helper)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
module.stage_files(stage, ref, tree=tree)
(stage / 'commit').write_text(ref + '\n')
BOOTSTRAP
  CALLAS_RELEASE_REF=$(< "$CALLAS_RELEASE_DIR/commit")
  export CALLAS_RELEASE_REF CALLAS_RELEASE_DIR
  # Restart using the exact staged version, preserving the cleanup trap.
  /usr/bin/bash "$CALLAS_RELEASE_DIR/callas-config-update.sh" "$@"
  exit $?
fi

BASE_RAW="https://raw.githubusercontent.com/Callas157/arch-install/$CALLAS_RELEASE_REF"
ASSET_BASE="$BASE_RAW/assets"
PROGRAMAS_BASE="$BASE_RAW/programas-callas-os"
logstage=$(mktemp -d /var/tmp/callas-config-log.XXXXXXXX)
exec 3>&1 4>&2
exec > >(tee "$logstage/update.log") 2>&1
logpid=$!
finalizar() {
  local codigo=$?
  local log_failed=0
  trap - EXIT
  if [[ ${grub_visual_pending:-0} == 1 ]]; then
    if [[ -f "$logstage/grub-anterior/09_callas" ]]; then
      cp -p -- "$logstage/grub-anterior/09_callas" /etc/grub.d/09_callas ||
        { aviso "Não consegui restaurar as entradas do GRUB. Cópia em $logstage/grub-anterior."; log_failed=1; }
    fi
    local recurso
    for recurso in "${grub_theme_assets[@]}"; do
      if [[ -f "$logstage/grub-anterior/$recurso" ]]; then
        cp -p -- "$logstage/grub-anterior/$recurso" "/boot/grub/themes/callas/$recurso" ||
          { aviso "Não consegui restaurar $recurso. Cópia em $logstage/grub-anterior."; log_failed=1; }
      else
        rm -f -- "/boot/grub/themes/callas/$recurso" || log_failed=1
      fi
    done
  fi
  exec 1>&3 2>&4
  if [[ ${migration_active:-0} == 1 && ${migration_closed:-0} != 1 ]]; then
    python "$CALLAS_RELEASE_DIR/callas-version.py" --fail "$CALLAS_RELEASE_DIR/VERSION" "$CALLAS_RELEASE_REF" || :
  fi
  wait "$logpid" || log_failed=1
  if [[ -x /usr/local/libexec/callas-logs ]]; then
    /usr/local/libexec/callas-logs --record 'Callas OS Update' < "$logstage/update.log" || log_failed=1
    /usr/local/libexec/callas-logs --export "$usuario" || log_failed=1
  else
    log_failed=1
  fi
  if (( log_failed )); then
    aviso "Falha ao gravar/exportar o log. Captura preservada em $logstage/update.log (leitura com sudo)."
    (( codigo != 0 )) || codigo=1
  else
    rm -rf -- "$logstage"
  fi
  [[ -z ${monitor_stage:-} ]] || rm -rf -- "$monitor_stage"
  exit "$codigo"
}
trap finalizar EXIT

# Older installed launchers know a shorter file list. The verified launcher
# staged from this same commit can fetch newly introduced helpers on first use.
if python - "$CALLAS_RELEASE_DIR" <<'CHECK_STAGE'
import importlib.util, os, stat, sys
from pathlib import Path
try:
    stage = Path(sys.argv[1])
    owner = os.geteuid()
    if not stage.is_absolute() or '..' in stage.parts:
        raise ValueError('Caminho inseguro da preparação')
    for directory in (stage, *stage.parents):
        info = directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, owner) or
                (info.st_mode & 0o022 and (directory == stage or not info.st_mode & stat.S_ISVTX))):
            raise ValueError('Pasta de preparação insegura: ' + str(directory))
    helper = stage / 'callas-release.py'
    info = helper.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != owner or info.st_mode & 0o022:
        raise ValueError('Preparador inseguro')
    spec=importlib.util.spec_from_file_location('callas_release', helper)
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    complete=module.stage_complete(sys.argv[1])
except Exception as exc:
    print('Falha ao verificar arquivos preparados: '+str(exc), file=sys.stderr)
    sys.exit(2)
sys.exit(0 if complete else 1)
CHECK_STAGE
then
  : # Current release is fully staged; no repeated downloads.
else
  stage_status=$?
  [[ $stage_status == 1 ]] || erro 'Preparação insegura ou inválida; atualização interrompida.'
  printf 'Completando arquivos da atualização para o lançador instalado.\n'
  python - "$CALLAS_RELEASE_DIR" "$CALLAS_RELEASE_REF" <<'EXPAND_STAGE'
import importlib.util, sys
spec=importlib.util.spec_from_file_location('callas_release', sys.argv[1]+'/callas-release.py')
module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
module.stage_files(sys.argv[1], sys.argv[2])
EXPAND_STAGE
fi

exec 8>/run/put-update.lock
if ! flock -n -x 8; then
  printf 'Outra atualização está em andamento; aguardando sua conclusão...\n'
  flock -x 8
fi
if ! python "$CALLAS_RELEASE_DIR/callas-release.py" --check-current "$CALLAS_RELEASE_REF"; then
  erro 'Preparação indisponível ou desatualizada. Execute o Callas OS Update novamente.'
fi
export CALLAS_UPDATE_LOCK_HELD=1
python "$CALLAS_RELEASE_DIR/callas-version.py" --begin "$CALLAS_RELEASE_DIR/VERSION" "$CALLAS_RELEASE_REF"
migration_active=1
forcar=0
[[ ${1:-} != --force ]] || forcar=1
state_helper=(python "$CALLAS_RELEASE_DIR/callas-update-state.py")
force_args=()
(( ! forcar )) || force_args=(--force)
declare -A execute
has_work=0
backup_created=0
printf 'Verificando etapas alteradas e pendências; etapas concluídas serão preservadas.\n'
plan_phase() {
  local phase=$1 code
  if "${state_helper[@]}" --needed "$phase" "$CALLAS_RELEASE_DIR" "$usuario" "${force_args[@]}"; then
    execute[$phase]=1; has_work=1
  else
    code=$?; [[ $code == 1 ]] || erro "Não consegui planejar a etapa $phase."
    execute[$phase]=0
  fi
}
backup_config() {
  if (( ! backup_created )); then
    python "$CALLAS_RELEASE_DIR/callas-storage.py" --config "$usuario"
    backup_created=1
  fi
}
phase_needed() {
  if [[ ${execute[$1]} == 1 ]]; then
    printf '\n==> Aplicando etapa alterada: %s\n' "$1"
    return 0
  fi
  printf 'Etapa %s já aplicada; preservada.\n' "$1"
  return 1
}
phase_done() { "${state_helper[@]}" --complete "$1" "$CALLAS_RELEASE_DIR" "$usuario"; }

plan_phase appearance
# CALLAS_PHASE_BEGIN appearance
if phase_needed appearance; then
  /usr/bin/bash "$CALLAS_RELEASE_DIR/callas-security.sh" "$usuario" --appearance-only
  runtime_aparencia="/run/user/$(id -u "$usuario")"
  if [[ -S "$runtime_aparencia/bus" ]]; then
    como_usuario env XDG_RUNTIME_DIR="$runtime_aparencia" DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime_aparencia/bus" \
      systemd-run --user --wait --collect --quiet /usr/local/libexec/callas-appearance migrate-lock-wallpaper
    como_usuario env XDG_RUNTIME_DIR="$runtime_aparencia" DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime_aparencia/bus" \
      systemd-run --user --wait --collect --quiet /usr/local/libexec/callas-appearance migrate-menu-icon ||
      aviso 'O ícone do menu do KDE será migrado no próximo login.'
  else
    como_usuario /usr/local/libexec/callas-appearance migrate-lock-wallpaper
  fi
  phase_done appearance
  printf '%s\n' 'Coleção Glass instalada. Reabra a Central Callas OS → Aparência.'
fi
# CALLAS_PHASE_END appearance

# Deploy the remaining verified helpers before storage and package work.
/usr/bin/bash "$CALLAS_RELEASE_DIR/callas-security.sh" "$usuario" --helpers-only

plan_phase storage
# CALLAS_PHASE_BEGIN storage
if phase_needed storage; then
  backup_config
  python "$CALLAS_RELEASE_DIR/callas-automount.py" "$usuario" --live
  como_usuario /usr/bin/timeout 12s /usr/local/libexec/callas-steam-libraries ||
    aviso 'A Steam poderá verificar as bibliotecas no próximo login.'
  phase_done storage
fi
# CALLAS_PHASE_END storage

python "$CALLAS_RELEASE_DIR/callas-apps.py" --scan
for phase in security apps tools boot flatpaks browser desktop session; do
  plan_phase "$phase"
done
if (( has_work )); then
  backup_config
fi
asset() {
  local result
  result=$("${state_helper[@]}" --asset "$CALLAS_RELEASE_DIR" "$1" "$2") || erro "Não consegui verificar/baixar o asset $1."
  asset_changed=0
  [[ $result != changed ]] || asset_changed=1
}
copy_changed() {
  if ! cmp -s "$1" "$2"; then
    install -m 0644 "$1" "$2"
    initramfs_changed=1
  fi
}
# CALLAS_PHASE_BEGIN security
if phase_needed security; then
  /usr/bin/bash "$CALLAS_RELEASE_DIR/callas-security.sh" "$usuario" --config-update
  phase_done security
fi
# CALLAS_PHASE_END security

# CALLAS_PHASE_BEGIN apps
if phase_needed apps; then
python "$CALLAS_RELEASE_DIR/callas-apps.py" --apply apps "$usuario"
if python "$CALLAS_RELEASE_DIR/callas-apps.py" --wants spotify; then
# Complete the native application set on existing installations as well.
# The AUR helper keeps checksum/PGP verification enabled and builds under
# the isolated callas-aur account. Existing Spotify is preserved.
printf '\n==> Verificando Spotify nativo\n'
if pacman -Q spotify >/dev/null 2>&1; then
  printf 'Spotify nativo já instalado.\n'
else
  consulta_spotify=$?
  [[ $consulta_spotify == 1 ]] || erro 'Não consegui consultar o Spotify no banco de pacotes.'
  /usr/local/libexec/callas-aur-install "$usuario" spotify ||
    erro 'Não consegui instalar o Spotify nativo. Consulte o log do Callas OS Update.'
  pacman -Q spotify >/dev/null 2>&1 ||
    erro 'O Spotify não foi encontrado após a instalação; atualização não concluída.'
fi

/usr/local/libexec/callas-spotify-permissions "$usuario"
# End native Spotify preparation.
fi

if python "$CALLAS_RELEASE_DIR/callas-apps.py" --wants haruna; then
# BEGIN native Haruna preparation
printf '\n==> Verificando Haruna nativo (reprodutor de vídeo)\n'
if pacman -Q haruna >/dev/null 2>&1; then
  printf 'Haruna nativo já instalado.\n'
else
  consulta_haruna=$?
  [[ $consulta_haruna == 1 ]] || erro 'Não consegui consultar o Haruna no banco de pacotes.'
  /usr/local/libexec/callas-native --install haruna ||
    erro 'Não consegui instalar o Haruna nativo. Consulte o log do Callas OS Update.'
fi
pacman -Q haruna >/dev/null 2>&1 ||
  erro 'Haruna nativo não encontrado após a instalação; atualização não concluída.'
# END native Haruna preparation
fi

if python "$CALLAS_RELEASE_DIR/callas-apps.py" --wants gnome-boxes; then
# BEGIN native Boxes migration
printf '\n==> Verificando GNOME Boxes nativo (redirecionamento USB)\n'
if pacman -Q gnome-boxes >/dev/null 2>&1; then
  printf 'GNOME Boxes nativo já instalado.\n'
else
  consulta_boxes=$?
  [[ $consulta_boxes == 1 ]] || erro 'Não consegui consultar o GNOME Boxes no banco de pacotes.'
  /usr/local/libexec/callas-native --install gnome-boxes ||
    erro 'Não consegui instalar o GNOME Boxes nativo; o Flatpak foi preservado.'
fi
pacman -Q gnome-boxes >/dev/null 2>&1 ||
  erro 'GNOME Boxes nativo não encontrado após a instalação; o Flatpak foi preservado.'
/usr/local/libexec/callas-kernel-check --verify-only ||
  erro 'A verificação de kernel/boot falhou. A remoção do Flatpak não será executada nesta tentativa; não reinicie antes de corrigir.'

# Remove only the application, never --delete-data or VM disks/configurations.
# Per-user Flatpaks must be queried/removed as the desktop user, not as root.
if command -v flatpak >/dev/null; then
  for boxes_scope in system user; do
    boxes_flatpak=(flatpak)
    [[ $boxes_scope != user ]] || boxes_flatpak=(como_usuario flatpak)
    boxes_apps=$("${boxes_flatpak[@]}" list "--$boxes_scope" --app --columns=application) ||
      erro "Não consegui consultar os Flatpaks ($boxes_scope); atualização não concluída."
    if grep -Fxq org.gnome.Boxes <<< "$boxes_apps"; then
      "${boxes_flatpak[@]}" uninstall "--$boxes_scope" --noninteractive --assumeyes org.gnome.Boxes ||
        erro "Não consegui remover o GNOME Boxes Flatpak ($boxes_scope); dados preservados."
      boxes_apps=$("${boxes_flatpak[@]}" list "--$boxes_scope" --app --columns=application) ||
        erro "Não consegui verificar a remoção do GNOME Boxes Flatpak ($boxes_scope)."
      if grep -Fxq org.gnome.Boxes <<< "$boxes_apps"; then
        erro "O GNOME Boxes Flatpak ($boxes_scope) ainda está instalado; atualização não concluída."
      fi
    fi
  done
fi
printf 'GNOME Boxes nativo preparado. Dados das VMs preservados; VMs do Flatpak podem precisar de importação manual.\n'
# END native Boxes migration
fi

phase_done apps
fi
# CALLAS_PHASE_END apps

# Os padrões do KDE também podem ser instalados em sistemas com GRUB legado.
if phase_needed desktop; then
  python "$CALLAS_RELEASE_DIR/callas-kde-defaults.py" "$CALLAS_RELEASE_DIR/callas-profile.png"
fi

grub_compativel=0
if [[ -x /etc/grub.d/09_callas && -f /etc/grub.d/10_linux && ! -x /etc/grub.d/10_linux ]] &&
   pacman -Q linux linux-lts linux-headers linux-lts-headers >/dev/null 2>&1 &&
   python "$CALLAS_RELEASE_DIR/callas-boot-theme.py" --entries /etc/grub.d/09_callas --preserve-order --check >/dev/null; then
  grub_compativel=1
fi
if (( ! grub_compativel )); then
  aviso 'O layout de boot não é gerenciado pelo Callas OS. As demais etapas serão aplicadas e o boot ficará pendente.'
fi

install -d -m 0755 "$ESTADO_DIR"

# CALLAS_PHASE_BEGIN tools
if phase_needed tools; then
# Instala o utilitário sem modificar monitores nem posições de janelas via root.
# Todos os downloads são validados antes de substituir os auxiliares instalados.
monitor_stage=$(mktemp -d)
for nome in callas-monitores.py callas-janelas.py callas-inicio-kde.sh callas-kde-desligamento-login.sh; do
  case $nome in
    callas-monitores.py|callas-kde-desligamento-login.sh) subpasta=monitores ;;
    callas-janelas.py) subpasta=janelas ;;
    callas-inicio-kde.sh) subpasta=sessao ;;
  esac
  install -m 0600 "$CALLAS_RELEASE_DIR/$nome" "$monitor_stage/$nome" ||
    erro "Auxiliar verificado ausente: $nome."
done
python - "$monitor_stage/callas-monitores.py" "$monitor_stage/callas-janelas.py" <<'CALLAS_MONITOR_CHECK'
import ast, sys
for path in sys.argv[1:]:
    ast.parse(open(path, encoding="utf-8").read())
CALLAS_MONITOR_CHECK
bash -n "$monitor_stage/callas-inicio-kde.sh"
bash -n "$monitor_stage/callas-kde-desligamento-login.sh"
install -d /usr/local/libexec
for nome in callas-inicio-kde callas-kde-desligamento-login; do
  install -m 0755 "$monitor_stage/$nome.sh" "/usr/local/libexec/$nome"
done
install -m 0755 "$monitor_stage/callas-monitores.py" /usr/local/libexec/callas-monitores
/usr/local/libexec/callas-monitores --install-system
install -m 0755 "$monitor_stage/callas-janelas.py" /usr/local/libexec/callas-janelas
/usr/local/libexec/callas-janelas --install-system
# Organiza os acessos do usuário sem alterar o caminho do menu e do agendador.
como_usuario /usr/local/libexec/put-update --instalar-atalhos
como_usuario /usr/local/libexec/callas-update-gui-install --configure-user
# O atualizador já usa System; garante a categoria também em instalações existentes.
updater_desktop=/usr/local/share/applications/io.github.Callas157.AtualizadorDoSistema.desktop
if [[ -f $updater_desktop ]]; then
  sed -i 's/^Categories=.*/Categories=System;/' "$updater_desktop"
fi
rm -rf -- "$monitor_stage"
# A versão NVIDIA instalada é preservada por esta atualização de configurações.

phase_done tools
fi
# CALLAS_PHASE_END tools

# CALLAS_PHASE_BEGIN boot
boot_nvidia_pending=0
if (( grub_compativel )) && ! /usr/local/libexec/callas-kernel-policy --nvidia-check-installed; then
  boot_nvidia_pending=1
  aviso 'A NVIDIA instalada precisa de atenção. Consulte a Central > Driver NVIDIA e repita o Update após resolver a inconsistência.'
fi
if (( grub_compativel && ! boot_nvidia_pending )) && phase_needed boot; then
mountpoint -q /boot || erro '/boot não está montado. Monte a partição EFI e repita o Callas OS Update.'
[[ $(findmnt -n -o FSTYPE --mountpoint /boot) == vfat ]] ||
  erro '/boot não é a partição EFI FAT esperada. Confira a montagem antes de atualizar o boot.'
boot_uuid=$(findmnt -n -o UUID --mountpoint /boot) && [[ -n $boot_uuid ]] ||
  erro 'Não consegui identificar o UUID da partição EFI montada em /boot.'
# O tema configura o menu. A entrada mantém o modo de vídeo até iniciar o kernel.
# Validate legacy entries before changing any boot assets. The helper supports
# microcode, old indentation/paths and EFI command variants without rewriting them.
boot_theme=(python "$CALLAS_RELEASE_DIR/callas-boot-theme.py")
boot_location=(--boot-dir /boot --boot-uuid "$boot_uuid")
"${boot_theme[@]}" --entries /etc/grub.d/09_callas --preserve-order --check "${boot_location[@]}" >/dev/null ||
  erro "Não consegui validar as entradas de boot existentes; arquivos de boot preservados."
install -d /boot/grub/themes/callas

grub_changed=0
initramfs_changed=0
[[ ! -e /boot/grub/.callas-theme-pending ]] || grub_changed=1
[[ ! -e /boot/.callas-initramfs-pending ]] || initramfs_changed=1
mkdir -p "$logstage/grub-anterior"
cp -p -- /etc/grub.d/09_callas "$logstage/grub-anterior/09_callas"
grub_theme_assets=(theme.txt background.png loading.cfg
  midnight-title.pf2 midnight-menu.pf2 midnight-caption.pf2
  selection_c.png selection_w.png selection_e.png LICENSE-DejaVu.txt)
for recurso in "${grub_theme_assets[@]}"; do
  if [[ -f /boot/grub/themes/callas/$recurso ]]; then
    cp -p -- "/boot/grub/themes/callas/$recurso" "$logstage/grub-anterior/$recurso"
  fi
done
touch /boot/grub/.callas-theme-pending
grub_visual_pending=1
for recurso in "${grub_theme_assets[@]}"; do
  asset "grub/$recurso" "/boot/grub/themes/callas/$recurso"
  (( asset_changed == 0 )) || grub_changed=1
done
boot_entries_result=$("${boot_theme[@]}" --entries /etc/grub.d/09_callas --preserve-order "${boot_location[@]}") ||
  erro "Entradas GRUB incompatíveis; configuração de boot não foi regenerada."
[[ $boot_entries_result != changed ]] || grub_changed=1
[[ -s /boot/grub/grub.cfg ]] || grub_changed=1

if (( grub_changed )); then
  grub_tmp=$(mktemp /boot/grub/.grub.cfg.callas.XXXXXX)
  if grub-mkconfig -o "$grub_tmp" && [[ -s "$grub_tmp" ]] && grub-script-check "$grub_tmp" &&
     "${boot_theme[@]}" --verify-config "$grub_tmp" "${boot_location[@]}"; then
    chmod 0600 "$grub_tmp"
    mv -f "$grub_tmp" /boot/grub/grub.cfg
  else
    rm -f "$grub_tmp"
    erro "Falha ao validar a configuração do GRUB; o grub.cfg anterior foi preservado."
  fi
fi
grub_visual_pending=0
rm -f /boot/grub/.callas-theme-pending
rm -f /usr/local/libexec/callas-grub-silencioso
rm -f /etc/pacman.d/hooks/99-callas-grub-silencioso.hook

# Plymouth do Callas OS. A escolha do tema ativo fica em plymouthd.conf.
plymouth_dir=/usr/share/plymouth/themes/callas
install -d "$plymouth_dir"

# Registre a retomada antes de publicar arquivos usados no próximo initramfs.
touch /boot/.callas-initramfs-pending
asset plymouth/callas/splash.png "$plymouth_dir/splash.png"
(( asset_changed == 0 )) || initramfs_changed=1
copy_changed "$CALLAS_RELEASE_DIR/callas.plymouth" "$plymouth_dir/callas.plymouth"
copy_changed "$CALLAS_RELEASE_DIR/callas.script" "$plymouth_dir/callas.script"
transition_result=$("${boot_theme[@]}" --transition /etc/) ||
  erro 'Não consegui instalar a passagem da inicialização até o login.'
[[ $transition_result != changed ]] || initramfs_changed=1
# Já o próximo desligamento usa os serviços novos.
systemctl daemon-reload || true

for kernel in linux linux-lts; do
  [[ -s /boot/initramfs-$kernel.img ]] || initramfs_changed=1
done
if (( initramfs_changed )); then
  mkinitcpio -P || erro "Falha ao reconstruir o initramfs com o novo Plymouth."
  [[ -s /boot/initramfs-linux.img ]] ||
    erro "O initramfs do kernel principal ficou ausente após atualizar o Plymouth."
  [[ -s /boot/initramfs-linux-lts.img ]] ||
    erro "O initramfs do kernel LTS ficou ausente após atualizar o Plymouth."
fi
/usr/local/libexec/callas-kernel-check --verify-only
rm -f /boot/.callas-initramfs-pending
printf '%s\n' 'grub-custom-v2' > /etc/callas-os/grub-layout
phase_done boot
fi
# CALLAS_PHASE_END boot

# CALLAS_PHASE_BEGIN flatpaks
if phase_needed flatpaks; then
# Catálogo compartilhado com a instalação limpa; dados pessoais preservados.
python "$CALLAS_RELEASE_DIR/callas-apps.py" --apply flatpaks "$usuario"
python "$CALLAS_RELEASE_DIR/callas-kde-defaults.py" "$CALLAS_RELEASE_DIR/callas-profile.png"

phase_done flatpaks
fi
# CALLAS_PHASE_END flatpaks

# CALLAS_PHASE_BEGIN browser
if phase_needed browser; then
# Browser extensions also apply to installations with the older boot layout.
# Use the same extension IDs; existing profiles and extension settings stay intact.
# Stable Brave and Origin share policies; profile/flags remain separate.
asset bonjourr/callas-profile.json /usr/share/callas-os/bonjourr-profile.json
python "$CALLAS_RELEASE_DIR/callas-browser.py" --system
if como_usuario /usr/local/libexec/callas-browser --user; then
  :
else
  browser_status=$?
  if [[ $browser_status == 2 ]]; then
    # The Central waits for the browser to close and then finishes (callas-browser --user --when-closed).
    aviso 'Um navegador Brave está aberto: os ajustes dele entram quando for fechado. Não precisa atualizar de novo.'
  else
    erro 'Não consegui configurar os navegadores Brave; preferências inválidas ou alteradas foram preservadas.'
  fi
fi

phase_done browser
fi
# CALLAS_PHASE_END browser

# CALLAS_PHASE_BEGIN desktop
if phase_needed desktop; then
# Coleção atual de wallpapers do Callas OS.
wallpapers=(
  callas-wallpaper-02-city-neon.jpg
  callas-wallpaper-03-cosmic.jpg
  callas-wallpaper-04-cyber-shield.jpg
  callas-wallpaper-05-dark-minimal.jpg
  callas-wallpaper-06-futuristic.jpg
  callas-wallpaper-07-gamer-corridor.jpg
  callas-wallpaper-09-hardware-tech.jpg
  callas-wallpaper-12-moon-lake.jpg
  callas-wallpaper-13-mountains-crest.jpg
  callas-wallpaper-14-mountains-moon.jpg
  callas-wallpaper-15-neon-city.jpg
  callas-wallpaper-16-neon-default.jpg
  callas-wallpaper-17-neon-horizon.jpg
  callas-wallpaper-18-sanctuary.jpg
  callas-wallpaper-19-waves.jpg
  callas-wallpaper-mountains-moon-dark.png
)
for wallpaper in "${wallpapers[@]}"; do
  stem=${wallpaper%.*}
  id="CallasOS-$stem"
  titulo=$stem
  resolucao=1920x1080
  if [[ $stem == callas-wallpaper-mountains-moon-dark ]]; then
    titulo="Montanhas e Lua (Escuro)"
    resolucao=1671x941
  fi
  destino="/usr/share/wallpapers/$id"
  install -d "$destino/contents/images"
  asset "wallpapers/desktop/$wallpaper" "$destino/contents/images/$resolucao.${wallpaper##*.}"
  cat > "$destino/metadata.json" <<EOF
{
  "KPackageStructure": "Plasma/Wallpaper",
  "KPlugin": {
    "Id": "$id",
    "Name": "Callas OS - $titulo",
    "Description": "Wallpaper oficial do Callas OS",
    "License": "CC0-1.0"
  }
}
EOF
done

phase_done desktop
fi
# CALLAS_PHASE_END desktop

# CALLAS_PHASE_BEGIN session
if phase_needed session; then
# Em atualizações de aplicativos/periféricos, não reconfigurar janelas nem
# preferências de autostart: o Discord, Steam, KWin e seus estados permanecem
# intocados. O instalador e o login KDE cuidam do primeiro provisionamento.
# Não iniciar callas-janelas: esse serviço reinicia a memória do Discord.
# Os auxiliares e arquivos systemd já são preparados na etapa tools.
if [[ -x /usr/local/libexec/callas-nekofetch ]]; then
  if [[ -f $home/.config/nekofetch/layout.jsonc ]]; then
    como_usuario /usr/local/libexec/callas-version --configure-neko
  else
    como_usuario /usr/local/libexec/callas-nekofetch
  fi
fi

# Atualiza apenas definições do systemd do usuário, SEM restart de serviços.
# Se não há sessão ativa, as definições valem no próximo login KDE.
uid_sessao=$(id -u "$usuario")
runtime_sessao="/run/user/$uid_sessao"
if [[ -S "$runtime_sessao/bus" ]]; then
  sessao_systemctl=(runuser -u "$usuario" -- env -i PATH=/usr/bin:/bin HOME="$home"
    USER="$usuario" LOGNAME="$usuario" LANG=C.UTF-8 XDG_RUNTIME_DIR="$runtime_sessao"
    DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime_sessao/bus" systemctl --user)
  "${sessao_systemctl[@]}" daemon-reload ||
    aviso 'Não consegui recarregar definições do usuário; o próximo login KDE fará isso.'
fi
printf 'Discord e memória de janelas preservados. Nenhum serviço de sessão reiniciado.\n'
printf 'Configurações de serviços serão usadas normalmente no próximo login KDE.\n'
como_usuario kbuildsycoca6 --noincremental || aviso 'O menu será atualizado no próximo login.'
phase_done session
fi
# CALLAS_PHASE_END session

pending_file="$ESTADO_DIR/update-pending-$(id -u "$usuario")"
pending_phases=()
for phase in appearance storage security apps tools boot flatpaks browser desktop session; do
  if [[ $phase == boot && ( $grub_compativel == 0 || $boot_nvidia_pending == 1 ) ]] ||
     "${state_helper[@]}" --needed "$phase" "$CALLAS_RELEASE_DIR" "$usuario"; then
    pending_phases+=("$phase")
  else
    code=$?; [[ $code == 1 ]] || erro "Não consegui confirmar a etapa $phase."
  fi
done
if (( ${#pending_phases[@]} )); then
  pending_tmp=$(mktemp "$ESTADO_DIR/.update-pending-XXXXXXXX")
  printf '%s\n' "${pending_phases[@]}" > "$pending_tmp"
  mv -f -- "$pending_tmp" "$pending_file"
else
  rm -f -- "$pending_file"
fi

if (( ! grub_compativel )); then
  /usr/local/libexec/callas-version --blocked "$CALLAS_RELEASE_DIR/VERSION" "$CALLAS_RELEASE_REF"
  migration_closed=1
  printf 'Callas OS Update pendente: o layout de boot existente precisa de revisão. A versão instalada foi preservada.\n'
  exit 2
fi
if (( boot_nvidia_pending )); then
  printf 'Callas OS Update pendente: resolva a inconsistência da NVIDIA na Central. A versão instalada foi preservada.\n'
  exit 2
fi

# BEGIN completion boot gate
# Pacman can return success after a failed PostTransaction hook. Always verify
# installed modules/images read-only before advancing the project identity.
/usr/local/libexec/callas-kernel-check --verify-only ||
  erro 'Kernel/boot com falha; atualização não concluída. Não reinicie antes de corrigir.'
# END completion boot gate

if [[ -s $pending_file ]]; then
  printf 'Callas OS Update pendente. Etapas a retomar:\n'
  cat -- "$pending_file"
  exit 2
fi

# CALLAS OPTIONAL CODEX UPDATE
# Nunca instalar o chat durante uma instalação limpa ou em usuário sem Codex.
# Verificação rápida no perfil comum, sem sudo para arquivos de usuário.
# Se estiver aberto, nenhuma janela ou processo é interrompido; a próxima
# execução do Callas OS Update verificará novamente, mesmo com release igual.
codex_updater=/usr/local/lib/callas-update/callas-update-gui.py
if [[ -f "$codex_updater" && ! -L "$codex_updater" ]]; then
  if ! como_usuario /usr/bin/python3 "$codex_updater" --update-installed-codex; then
    aviso 'Codex opcional não atualizado nesta execução; será verificado novamente no próximo Callas OS Update.'
  fi
fi

# O Histórico da Central mostra o que mudou em cada versão a partir deste arquivo.
install -o root -g root -m 0644 "$CALLAS_RELEASE_DIR/CHANGELOG.md" /usr/local/lib/callas-update/CHANGELOG.md ||
  aviso 'A lista de mudanças do Histórico não foi atualizada.'

printf '%s\n' "$VERSAO" > "$VERSAO_ARQ"
/usr/local/libexec/callas-version --complete "$CALLAS_RELEASE_DIR/VERSION" "$CALLAS_RELEASE_REF"
migration_closed=1
rm -f /var/lib/callas-os/installation-failed

/usr/local/libexec/callas-secure-boot
# Quem já preparou o kernel do Fortnite recebe o Arch LTS no menu de boot.
/usr/local/libexec/callas-secure-boot --refresh-menu ||
  aviso 'O menu de boot não foi atualizado. O kernel principal continua o mesmo.'

printf '\nConfigurações atualizadas: '
/usr/local/libexec/callas-version --label
printf 'Backups em Documentos/Callas OS/Callas OS Backups (leitura administrativa).\n'
printf 'Abra Callas OS — Monitores no menu Sistema para escolher sua tela principal.\n'
printf 'Algumas mudanças do KDE podem aparecer por completo após encerrar e iniciar a sessão.\n'

printf 'Consulte os logs em Documentos/Callas OS/Callas OS Logs.\n'
