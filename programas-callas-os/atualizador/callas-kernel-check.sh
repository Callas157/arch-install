#!/usr/bin/bash
set -Eeuo pipefail
export PATH=/usr/bin:/bin
(( EUID == 0 )) || exit 1
umask 077
[[ $# == 0 || ( $# == 1 && $1 == --verify-only ) ]] || exit 1
verify_only=0
[[ ${1:-} != --verify-only ]] || verify_only=1
stage=$(mktemp -d /var/tmp/callas-kernel.XXXXXXXX)
status=0
declare -A installed_releases
nvidia_version=''
managed_grub=0
if [[ -x /etc/grub.d/09_callas && -f /etc/grub.d/10_linux && ! -x /etc/grub.d/10_linux ]]; then
  managed_grub=1
fi
exec 3>&1 4>&2
# Keep diagnostics even when an unexpected command aborts the check. The
# root-only last log also survives a failure of the normal log exporter.
finish() {
  local code=$?
  trap - EXIT ERR
  set +e
  exec 1>&3 2>&4
  (( code == 0 )) || status=$code
  install -d -m 0755 /var/lib/callas-os
  install -m 0600 "$stage/kernel.log" /var/lib/callas-os/kernel-check-last.log || status=1
  cat "$stage/kernel.log"
  /usr/local/libexec/callas-logs --record 'Kernel Linux' < "$stage/kernel.log" || status=1
  if [[ -n $nvidia_version ]]; then
    /usr/local/libexec/callas-logs --record 'Driver NVIDIA' < "$stage/kernel.log" || status=1
  fi
  if (( status )); then
    touch /var/lib/callas-os/kernel-check-failed
    printf 'FALHA: consulte o motivo acima ou /var/lib/callas-os/kernel-check-last.log. Não reinicie antes de corrigir.\n' >&2
  else
    rm -f /var/lib/callas-os/kernel-check-failed
  fi
  if [[ -r /etc/callas-os/log-user ]]; then
    read -r log_user < /etc/callas-os/log-user
    /usr/local/libexec/callas-logs --export "$log_user" || printf 'Não consegui exportar logs para Documentos.\n' >&2
  fi
  rm -rf -- "$stage"
  exit "$status"
}
trap finish EXIT
trap 'code=$?; printf "ERRO: checagem de kernel interrompida na linha %s (código %s).\n" "$LINENO" "$code" >&2; exit "$code"' ERR
falha() {
  status=1
  printf 'ERRO: %s\n' "$*" >&2
}
verificar_grub() {
  local config=$1 esp_uuid
  grub-script-check "$config" || { falha "Sintaxe inválida em $config."; return 1; }
  if (( managed_grub )); then
    if ! esp_uuid=$(findmnt -n -o UUID --mountpoint /boot) || [[ -z $esp_uuid ]]; then
      falha 'Não consegui identificar a ESP usada pelas entradas do GRUB do Callas OS.'
      return 1
    fi
    /usr/local/libexec/callas-boot-theme --verify-config "$config" --boot-uuid "$esp_uuid" --boot-dir /boot ||
      { falha 'As entradas do GRUB do Callas OS não correspondem aos arquivos disponíveis na ESP.'; return 1; }
  else
    grep -Eq "(^|[[:space:]/'\"])vmlinuz-linux-lts([[:space:]'\"]|$)" "$config" ||
      { falha 'Entrada do kernel LTS ausente no GRUB.'; return 1; }
    grep -Eq "(^|[[:space:]/'\"])vmlinuz-linux([[:space:]'\"]|$)" "$config" ||
      { falha 'Entrada do kernel padrão ausente no GRUB.'; return 1; }
  fi
}
{
  printf 'Verificação de kernel/boot: %s\n' "$(date -Is)"
  if ! mountpoint -q /boot; then
    falha '/boot não está montado; nenhuma imagem ou configuração de boot foi alterada.'
    exit 1
  fi
  pacman -Q linux linux-lts linux-headers linux-lts-headers || falha 'Pacote de kernel ou headers obrigatório ausente.'
  if ! nvidia_version=$(/usr/local/libexec/callas-kernel-policy --nvidia-installed-version); then
    falha 'A pilha NVIDIA instalada é incompatível ou incompleta. Consulte a Central > Driver NVIDIA.'
    exit 1
  fi
  if [[ ${CALLAS_KERNEL_UPDATE_CONTEXT:-} == nvidia-selection &&
        ( -z ${CALLAS_NVIDIA_TARGET:-} || $nvidia_version != "$CALLAS_NVIDIA_TARGET" ) ]]; then
    falha 'A versão NVIDIA instalada difere da versão da operação atual.'
    exit 1
  fi
  [[ -z $nvidia_version ]] || printf 'NVIDIA instalada: %s\n' "$nvidia_version"
  for kernel in linux linux-lts; do
    found=0
    for pkgbase in /usr/lib/modules/*/pkgbase; do
      [[ -f $pkgbase && $(< "$pkgbase") == "$kernel" ]] || continue
      found=1
      release=${pkgbase%/pkgbase}; release=${release##*/}
      installed_releases[$kernel]=$release
      printf '%s: %s\n' "$kernel" "$release"
      [[ -s /usr/lib/modules/$release/vmlinuz ]] || falha "Imagem do kernel $kernel ($release) ausente em /usr/lib/modules."
      # uname reports the ISO kernel inside arch-chroot, and the old running
      # kernel after an upgrade. Always target the installed releases explicitly.
      if (( ! verify_only )) && command -v dkms >/dev/null; then
        dkms autoinstall -k "$release" || falha "DKMS não conseguiu preparar os módulos para $kernel ($release)."
      fi
      if [[ -n $nvidia_version ]]; then
        for module in nvidia nvidia-modeset nvidia-uvm nvidia-drm; do
          if ! version=$(modinfo -k "$release" -F version "$module"); then
            falha "Módulo NVIDIA ausente para $kernel ($release): $module."
          elif [[ $version != "$nvidia_version" ]]; then
            falha "Versão incorreta de $module para $kernel ($release): $version; esperada $nvidia_version."
          elif ! vermagic=$(modinfo -k "$release" -F vermagic "$module") ||
               [[ ${vermagic%% *} != "$release" ]]; then
            falha "Módulo $module compilado para outro kernel: $kernel ($release)."
          fi
        done
      fi
      if pacman -Qq xone-dkms >/dev/null 2>&1; then
        modinfo -k "$release" xone-dongle >/dev/null || falha "Módulo xone ausente para $kernel ($release)."
      fi
    done
    (( found )) || falha "Não encontrei o kernel instalado $kernel em /usr/lib/modules."
  done
  if (( ! verify_only )); then
    mkinitcpio -P || falha 'Falha ao gerar initramfs com mkinitcpio.'
  fi
  for kernel in linux linux-lts; do
    [[ -s /boot/initramfs-$kernel.img ]] || falha "Initramfs de $kernel ausente ou vazio em /boot."
    [[ -s /boot/vmlinuz-$kernel ]] || falha "Imagem de $kernel ausente ou vazia em /boot."
    release=${installed_releases[$kernel]:-}
    if [[ -n $release ]]; then
      cmp -s "/usr/lib/modules/$release/vmlinuz" "/boot/vmlinuz-$kernel" ||
        /usr/local/libexec/callas-secure-boot --verify-kernel-copy "$kernel" "$release" ||
        falha "A imagem de boot de $kernel não corresponde ao kernel instalado ($release)."
      if lsinitcpio -l "/boot/initramfs-$kernel.img" > "$stage/$kernel.contents"; then
        grep -Fq "usr/lib/modules/$release/" "$stage/$kernel.contents" ||
          falha "O initramfs de $kernel não contém módulos do kernel instalado ($release)."
      else
        falha "Não consegui ler/verificar o initramfs de $kernel."
      fi
    fi
  done
  if (( ! verify_only && managed_grub && status == 0 )); then
    if [[ -x /usr/local/libexec/callas-grub-custom ]]; then
      /usr/local/libexec/callas-grub-custom || falha 'Falha ao gerar ou validar o GRUB Callas OS.'
    elif [[ -f /boot/grub/grub.cfg ]]; then
      temp_grub=$(mktemp /boot/grub/.callas-check.XXXXXXXX)
      if grub-mkconfig -o "$temp_grub" && grep -q 'menuentry ' "$temp_grub" && verificar_grub "$temp_grub"; then
        chmod 0600 "$temp_grub"
        mv -f -- "$temp_grub" /boot/grub/grub.cfg
      else
        rm -f -- "$temp_grub"
        falha 'GRUB gerado inválido ou sem os dois kernels; configuração anterior preservada.'
      fi
    fi
  fi
  if [[ -f /boot/grub/grub.cfg ]]; then
    verificar_grub /boot/grub/grub.cfg || status=1
  else
    falha '/boot/grub/grub.cfg não existe.'
  fi
  if (( ! verify_only )) && [[ -x /usr/local/libexec/callas-secure-boot ]]; then
    /usr/local/libexec/callas-secure-boot --check-profiles ||
      falha 'Um perfil CachyOS preparado precisa de reparo. Confira as mensagens antes de reiniciar.'
  fi
  if (( status == 0 )); then
    printf 'Kernels padrão e LTS, initramfs e boot verificados.\n'
  fi
} > "$stage/kernel.log" 2>&1
exit "$status"
