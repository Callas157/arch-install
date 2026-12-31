#!/usr/bin/bash
# Shared by clean installation and the existing-system migration.
set -Eeuo pipefail
export PATH=/usr/bin:/bin
umask 077
(( EUID == 0 )) || { echo 'Requer root.' >&2; exit 1; }
usuario=${SUDO_USER:-${1:-}}
[[ -n $usuario && $usuario != root ]] && id "$usuario" >/dev/null || exit 1
stage=${CALLAS_RELEASE_DIR:?Arquivos de atualização não preparados}
[[ -d $stage && ! -L $stage && $(stat -c %u "$stage") == 0 ]] || exit 1

install_appearance() {
  install -d -m 0755 /usr/local/libexec
  install -m 0755 "$stage/callas-appearance.py" /usr/local/libexec/callas-appearance
  /usr/local/libexec/callas-appearance provision "$stage" "$@"
}

if [[ ${2:-} == --appearance-only ]]; then
  install_appearance
  python "$stage/callas-update-gui-install.py" --install-system "$usuario" \
    --gui "$stage/callas-update-gui.py"
  exit 0
fi

for name in callas-widget.py relogio-moderno.plasmoid relogio-japones.plasmoid callas-extras.py callas-lugares.py callas-bandeja.py callas-icones-steam.py callas-epic.py callas-remoto.py smart-video-pt_BR.po callas-perifericos.tar.gz callas-cursor-rgb.tar.gz callas-ultron.tar.gz callas-canto.tar.gz callas-automount.py callas-steam-libraries.py callas-steam-libraries.desktop callas-hd500-reparar.sh callas-secure-boot.service callas-secure-boot.initcpio; do
  [[ -f $stage/$name && ! -L $stage/$name && $(stat -c %u "$stage/$name") == 0 ]] || {
    echo "Arquivo verificado ausente/inseguro: $name" >&2; exit 1;
  }
done
for name in callas-discord.py callas-browser.py callas-defaults.py callas-uninstall.py callas-apps.py callas-apps.json callas-kernel-policy.py callas-nvidia-prepare.py callas-game-logs.py callas-update-state.py callas-spotify-permissions.sh callas-aur-install.py callas-autostart.py callas-version.py callas-nekofetch.sh callas-release.py callas-logs.py callas-kernel-check.sh put-update.sh callas-aur.py callas-storage.py callas-maintenance.py callas-native.py callas-boot-theme.py callas-secure-boot.py callas-cachyos-packages.py; do
  [[ -f $stage/$name && ! -L $stage/$name && $(stat -c %u "$stage/$name") == 0 ]] || {
    echo "Arquivo verificado ausente/inseguro: $name" >&2; exit 1;
  }
done
[[ -f $stage/default-app-icons.json && ! -L $stage/default-app-icons.json && $(stat -c %u "$stage/default-app-icons.json") == 0 ]] || exit 1
install -d -m 0755 /usr/local/share/callas-os
[[ -f $stage/spotify.gpg && ! -L $stage/spotify.gpg && $(stat -c %u "$stage/spotify.gpg") == 0 ]] || exit 1
install -D -o root -g root -m 0644 "$stage/spotify.gpg" /usr/local/share/callas-os/aur-keys/spotify.gpg
install -o root -g root -m 0644 "$stage/default-app-icons.json" /usr/local/share/callas-os/default-app-icons.json
install -d -m 0755 /etc/callas-os /usr/local/libexec /etc/pacman.d/hooks
install -d -m 0700 /var/log/callas-os
if [[ ! -f /etc/callas-os/maintenance.ini ]]; then
  cat > /etc/callas-os/maintenance.ini <<'POLICY'
[Backups]
limit_bytes = 1000000000
copies_per_type = 3
POLICY
  chmod 0644 /etc/callas-os/maintenance.ini
fi

# Back up before any settings are changed. Files stay root-only in Documents.
if [[ ${2:-} != --helpers-only ]]; then
  python "$stage/callas-storage.py" --migrate "$usuario"
  python "$stage/callas-storage.py" --security "$usuario"
fi

# No lingering passwordless pacman access, even after an interrupted old update.
rm -f /etc/sudoers.d/put-update /etc/sudoers.d/99-callas-instalacao
rm -f /etc/put-update-aur.sudoers /etc/put-update-paru.conf
for name in callas-discord.py callas-browser.py callas-defaults.py callas-uninstall.py callas-apps.py callas-apps.json callas-kernel-policy.py callas-nvidia-prepare.py callas-game-logs.py callas-update-state.py callas-spotify-permissions.sh callas-aur-install.py callas-autostart.py callas-version.py callas-nekofetch.sh callas-release.py callas-logs.py callas-kernel-check.sh put-update.sh callas-aur.py callas-storage.py callas-maintenance.py callas-native.py callas-boot-theme.py callas-secure-boot.py callas-cachyos-packages.py; do
  source_file="$stage/$name"
  [[ -f $source_file && ! -L $source_file && $(stat -c %u "$source_file") == 0 ]] || exit 1
  case $name in
    callas-discord.py) target=callas-discord ;;
    callas-browser.py) target=callas-browser ;;
    callas-defaults.py) target=callas-defaults ;;
    callas-uninstall.py) target=callas-uninstall ;;
    callas-apps.py) target=callas-apps ;;
    callas-apps.json) target=callas-apps.json ;;
    callas-kernel-policy.py) target=callas-kernel-policy ;;
    callas-nvidia-prepare.py) target=callas-nvidia-prepare ;;
    callas-game-logs.py) target=callas-game-logs ;;
    callas-update-state.py) target=callas-update-state ;;
    callas-spotify-permissions.sh) target=callas-spotify-permissions ;;
    callas-aur-install.py) target=callas-aur-install ;;
    callas-autostart.py) target=callas-autostart ;;
    callas-version.py) target=callas-version ;;
    callas-nekofetch.sh) target=callas-nekofetch ;;
    callas-release.py) target=callas-release ;;
    callas-logs.py) target=callas-logs ;;
    callas-kernel-check.sh) target=callas-kernel-check ;;
    callas-boot-theme.py) target=callas-boot-theme ;;
    callas-secure-boot.py) target=callas-secure-boot ;;
    callas-cachyos-packages.py) target=callas-cachyos-packages.py ;;
    put-update.sh) target=put-update ;;
    callas-aur.py) target=callas-aur ;;
    callas-storage.py) target=callas-storage ;;
    callas-maintenance.py) target=callas-maintenance ;;
    callas-native.py) target=callas-native ;;
  esac
  if [[ $name == callas-apps.json ]]; then
    cmp -s "$source_file" "/usr/local/libexec/$target" || install -o root -g root -m 0644 "$source_file" "/usr/local/libexec/$target"
  else
    cmp -s "$source_file" "/usr/local/libexec/$target" || install -o root -g root -m 0755 "$source_file" "/usr/local/libexec/$target"
  fi
done

# Retire the 3.18.4 automatic read-only fallback. Do not stop an already
# mounted FUSE volume in a running session; disable only future startups.
rescue_unit=/etc/systemd/system/callas-ntfs-rescue.service
if [[ -f $rescue_unit && ! -L $rescue_unit ]] &&
   grep -Fqx 'ExecStart=/usr/local/libexec/callas-automount --rescue' "$rescue_unit"; then
  if systemd-detect-virt --chroot >/dev/null 2>&1; then
    systemctl --root=/ disable callas-ntfs-rescue.service || :
  else
    systemctl disable callas-ntfs-rescue.service || :
  fi
  rm -f -- "$rescue_unit"
  if ! systemd-detect-virt --chroot >/dev/null 2>&1; then
    systemctl daemon-reload || :
  fi
  printf 'Serviço antigo de resgate NTFS somente leitura desativado; o disco não foi alterado.\n'
fi

automount_helper=/usr/local/libexec/callas-automount
if ! cmp -s "$stage/callas-automount.py" "$automount_helper"; then
  automount_candidate=$(mktemp /usr/local/libexec/.callas-automount.XXXXXXXX)
  install -o root -g root -m 0755 "$stage/callas-automount.py" "$automount_candidate"
  sync -d "$automount_candidate"
  mv -fT -- "$automount_candidate" "$automount_helper"
  sync -f /usr/local/libexec
fi
install -d -m 0755 /etc/systemd/system/multi-user.target.wants
ntfs_service=/etc/systemd/system/callas-ntfs-readonly.service
ntfs_candidate=$(mktemp /etc/systemd/system/.callas-ntfs-readonly.XXXXXXXX)
cat > "$ntfs_candidate" <<'CALLAS_NTFS_READONLY'
[Unit]
Description=Callas OS: give read-only access after failed NTFS data mounts
After=local-fs.target
Before=display-manager.service

[Service]
Type=oneshot
ExecStart=/usr/local/libexec/callas-automount --recover-ntfs
TimeoutStartSec=35s
Environment=PATH=/usr/bin:/bin
CALLAS_NTFS_READONLY
if cmp -s "$ntfs_candidate" "$ntfs_service"; then
  rm -f -- "$ntfs_candidate"
else
  chmod 0644 "$ntfs_candidate"
  sync -d "$ntfs_candidate"
  mv -fT -- "$ntfs_candidate" "$ntfs_service"
  sync -f /etc/systemd/system
fi
ntfs_enabled=/etc/systemd/system/multi-user.target.wants/callas-ntfs-readonly.service
if [[ $(readlink -- "$ntfs_enabled") != ../callas-ntfs-readonly.service ]]; then
  ln -sfnT ../callas-ntfs-readonly.service "$ntfs_enabled"
  sync -f /etc/systemd/system
fi

# Check the firmware on every boot. Image signing is dormant until prepared.
install -d -m 0755 /etc/initcpio/post
install -o root -g root -m 0755 "$stage/callas-secure-boot.initcpio" /etc/initcpio/post/90-callas-secure-boot
install -o root -g root -m 0644 "$stage/callas-secure-boot.service" /etc/systemd/system/callas-secure-boot.service
secure_boot_enabled=/etc/systemd/system/multi-user.target.wants/callas-secure-boot.service
if [[ $(readlink -- "$secure_boot_enabled") != ../callas-secure-boot.service ]]; then
  ln -sfnT ../callas-secure-boot.service "$secure_boot_enabled"
fi
if ! systemd-detect-virt --chroot >/dev/null 2>&1 && [[ -d /run/systemd/system ]]; then
  systemctl daemon-reload
fi

# Distribute the optional clock without installing a user applet on Update.
install -o root -g root -m 0755 "$stage/callas-widget.py" /usr/local/libexec/callas-widget
install -o root -g root -m 0644 "$stage/relogio-moderno.plasmoid" /usr/local/share/callas-os/relogio-moderno.plasmoid
install -o root -g root -m 0644 "$stage/relogio-japones.plasmoid" /usr/local/share/callas-os/relogio-japones.plasmoid

# This is an opt-in maintenance tool. Never execute it during setup or Update.
# It requires explicit destructive confirmation from the Central and fresh root auth.
install -o root -g root -m 0755 "$stage/callas-hd500-reparar.sh" /usr/local/libexec/callas-hd500-reparar

# Read /etc/fstab and reconcile Steam settings as the logged-in user.
install -d -m 0755 /etc/xdg/autostart
install -o root -g root -m 0755 "$stage/callas-steam-libraries.py" /usr/local/libexec/callas-steam-libraries
install -o root -g root -m 0644 "$stage/callas-steam-libraries.desktop" /etc/xdg/autostart/callas-steam-libraries.desktop
# Part of the Central: also covers a clean installation where the Central was never opened.
cat > /etc/xdg/autostart/callas-icones-steam.desktop <<'STEAM_ICONS'
[Desktop Entry]
Type=Application
Name=Ícones dos jogos da Steam no Callas OS
Exec=/usr/bin/python3 /usr/local/lib/callas-update/callas-icones-steam.py --iniciar
TryExec=/usr/local/lib/callas-update/callas-icones-steam.py
OnlyShowIn=KDE;
NoDisplay=true
StartupNotify=false
STEAM_ICONS
chmod 0644 /etc/xdg/autostart/callas-icones-steam.desktop

cat > /etc/pacman.d/hooks/95-callas-browser-defaults.hook <<'BROWSER_HOOK'
[Trigger]
Operation = Install
Operation = Upgrade
Type = Package
Target = brave-bin
Target = brave-origin-bin

[Action]
Description = Aplicar os mesmos padroes Callas OS ao Brave e Brave Origin
When = PostTransaction
Exec = /usr/local/libexec/callas-browser --system
BROWSER_HOOK
chmod 0644 /etc/pacman.d/hooks/95-callas-browser-defaults.hook

printf '%s\n' "$usuario" > /etc/callas-os/log-user
printf '%s\n' "${CALLAS_RELEASE_REF:-installation}" > /etc/callas-os/security-release

# Retire the Callas hooks that affected pacman outside the Central.
retire_hook() {
  local hook=$1 executable=$2
  if [[ -f $hook ]] && grep -Fxq "Exec = $executable" "$hook"; then
    rm -f -- "$hook"
  fi
}
retire_hook /etc/pacman.d/hooks/00-callas-kernel-policy.hook /usr/local/libexec/callas-kernel-policy
retire_hook /etc/pacman.d/hooks/00-callas-kernel-deny-remove.hook '/usr/local/libexec/callas-kernel-policy --remove'
retire_hook /etc/pacman.d/hooks/99-zz-callas-kernels.hook /usr/local/libexec/callas-kernel-check
retire_hook /etc/pacman.d/hooks/99-callas-grub-custom.hook /usr/local/libexec/callas-grub-custom

[[ ${2:-} != --helpers-only ]] || exit 0

logdir=$(mktemp -d /var/tmp/callas-security.XXXXXXXX)
finish() {
  local code=$?
  trap - EXIT
  exec 1>&3 2>&4
  wait "$logpid" || :
  /usr/local/libexec/callas-logs --record 'Seguranca e Firewall' < "$logdir/security.log" || :
  /usr/local/libexec/callas-logs --export "$usuario" || :
  rm -rf -- "$logdir"
  exit "$code"
}
exec 3>&1 4>&2
exec > >(tee "$logdir/security.log") 2>&1
logpid=$!
trap finish EXIT
# Process substitution preserves live progress without a pipeline subshell.
seguranca() {
  printf 'Segurança do Callas OS: %s\n' "$(date -Is)"
  # Preserve local-package policy for reviewed AUR packages; require trusted
  # signatures on repository packages, including old per-repository overrides.
  python - <<'PY'
import os
from pathlib import Path
import re
import shutil
p = Path('/etc/pacman.conf').resolve()
content = p.read_text()
# Remove only complete, project-managed blocks from earlier releases.
content = re.sub(r'(?m)^# CALLAS_NVIDIA_(610|PIN)_BEGIN\nIgnorePkg\s*=[^\n]*\n# CALLAS_NVIDIA_\1_END\n?', '', content)
lines = content.splitlines()
out, options, done = [], False, False
for line in lines:
    if line.strip().startswith('['):
        if options and not done:
            out.append('SigLevel = Required DatabaseOptional')
            done = True
        options = line.strip() == '[options]'
    if line.lstrip().startswith('SigLevel') and '=' in line:
        if not done:
            out.append('SigLevel = Required DatabaseOptional')
            done = True
        continue
    out.append(line)
if options and not done:
    out.append('SigLevel = Required DatabaseOptional')
temporary = p.with_name('.pacman.conf.callas')
with temporary.open('w') as stream:
    stream.write('\n'.join(out) + '\n')
    stream.flush()
    os.fsync(stream.fileno())
shutil.copystat(p, temporary)
os.replace(temporary, p)
PY
  nvidia_before=$(pacman -Q nvidia-utils nvidia-open-dkms lib32-nvidia-utils nvidia-settings libxnvctrl 2>/dev/null || :)
  if [[ ! -e /etc/callas-nvidia-version ]] && installed_nvidia=$(pacman -Q nvidia-utils 2>/dev/null); then
    version=${installed_nvidia#* }
    printf '%s\n' "${version%-*}" > /etc/callas-nvidia-version
    chmod 0644 /etc/callas-nvidia-version
  fi
  # Configuration updates install missing requirements; they do not initiate a
  # full Arch upgrade when every requirement is already available.
  if [[ ${2:-} != --installation ]]; then
    missing=()
    for package in ufw plasma-firewall python python-dbus python-gobject kscreen base-devel git rebuild-detector pacman-contrib acl usb_modeswitch; do
      if pacman -Qq "$package" >/dev/null 2>&1; then :; else
        code=$?; [[ $code == 1 ]] || { echo 'Falha ao consultar o banco de pacotes.' >&2; return 1; }
        missing+=("$package")
      fi
    done
    if (( ${#missing[@]} )); then
      mountpoint -q /boot || { echo '/boot não está montado; pacman não foi executado.' >&2; return 1; }
      /usr/local/libexec/callas-native --install "${missing[@]}"
    else
      printf 'Dependências já instaladas; atualização geral do Arch não executada.\n'
    fi
  fi
  nvidia_after=$(pacman -Q nvidia-utils nvidia-open-dkms lib32-nvidia-utils nvidia-settings libxnvctrl 2>/dev/null || :)
  [[ $nvidia_before == "$nvidia_after" ]] || { echo 'A pilha NVIDIA mudou inesperadamente.' >&2; return 1; }
  python "$stage/callas-apps.py" --apply security "$usuario"

  # Mission Center opens ready to use. These files replace its first-run setup,
  # which asks for the administrator password. The nethogs package already sets
  # its own capabilities. Energy counters are a known side channel, so only
  # administrators (wheel) can read them, not every account.
  cat > /etc/udev/rules.d/70-callas-mission-center.rules <<'CALLAS_POWERCAP_UDEV'
SUBSYSTEM=="powercap", KERNEL=="intel-rapl*", TEST=="energy_uj", RUN+="/usr/bin/chgrp wheel /sys%p/energy_uj", RUN+="/usr/bin/chmod g+r /sys%p/energy_uj"
CALLAS_POWERCAP_UDEV
  chmod 0644 /etc/udev/rules.d/70-callas-mission-center.rules
  # Initial values only: the application keeps whatever the user changes later.
  install -d -m 0755 /usr/share/glib-2.0/schemas
  cat > /usr/share/glib-2.0/schemas/90_callas-mission-center.gschema.override <<'CALLAS_MISSION_CENTER'
[io.missioncenter.MissionCenter]
first-time-running=false
is-maximized=true
window-selected-page='apps-page'
CALLAS_MISSION_CENTER
  chmod 0644 /usr/share/glib-2.0/schemas/90_callas-mission-center.gschema.override
  # The glib2 pacman hook also compiles it when mission-center is installed later.
  if [[ -x /usr/bin/glib-compile-schemas ]]; then
    ( umask 022; glib-compile-schemas /usr/share/glib-2.0/schemas ) ||
      printf 'Aviso: os padrões do Mission Center ficaram para a próxima atualização.\n'
  fi
  # Fan detection needs the installed kernel, so it runs once on a normal boot.
  cat > /etc/systemd/system/callas-sensores.service <<'CALLAS_SENSORS'
[Unit]
Description=Callas OS: detectar sensores e ventoinhas uma vez
ConditionPathExists=/usr/bin/sensors-detect
ConditionPathExists=!/etc/conf.d/lm_sensors
ConditionPathExists=!/var/lib/callas-os/sensores-detectados
ConditionVirtualization=no

[Service]
Type=oneshot
ExecStart=-/usr/bin/sensors-detect --auto
ExecStartPost=/usr/bin/touch /var/lib/callas-os/sensores-detectados
TimeoutStartSec=120s
Nice=10

[Install]
WantedBy=multi-user.target
CALLAS_SENSORS
  chmod 0644 /etc/systemd/system/callas-sensores.service
  if systemd-detect-virt --chroot >/dev/null; then
    systemctl --root=/ enable callas-sensores.service
  else
    systemctl daemon-reload
    systemctl enable callas-sensores.service
    udevadm control --reload-rules
    udevadm trigger --subsystem-match=powercap
  fi

  # G920: the official usb_modeswitch package already supplies the c261 ->
  # HID rule/profile. In HID mode (c262), the stock hid_logitech_hidpp driver
  # handles buttons, pedals and force feedback on linux and linux-lts.
  # Keep this before 73-seat-late.rules so logind grants the active local seat
  # read/write input access for FFB, without a global input group or mode 0666.
  # Do not replace the headset hidraw rules.
  install -d -m 0755 /etc/udev/rules.d
  cat > /etc/udev/rules.d/70-callas-g920.rules <<'CALLAS_G920_UDEV'
SUBSYSTEM=="input", KERNEL=="event*|js*", ATTRS{idVendor}=="046d", ATTRS{idProduct}=="c262", MODE="0660", TAG+="uaccess"
CALLAS_G920_UDEV
  chmod 0644 /etc/udev/rules.d/70-callas-g920.rules
  if ! systemd-detect-virt --chroot >/dev/null; then
    udevadm control --reload-rules
  fi
  printf 'G920 preparado com driver nativo e troca automática de modo USB. Reconecte o volante se já estiver conectado.\n'

  # The Central belongs to the system, so none of its operations asks for a password here. Only its own
  # root-owned helpers are free, each with the arguments the Central uses: never pacman, a shell or Python alone.
  # An operation added to the Central needs its line here. sudo ignores names with a dot until the file is checked.
  cat > /etc/sudoers.d/20-callas-security.novo <<'SUDO'
Defaults use_pty
Defaults timestamp_timeout=5
Defaults verifypw=any
Cmnd_Alias CALLAS_CENTRAL = \
  /usr/local/libexec/callas-appearance ^sddm (blue|black|crimson|emerald|sunset|violet)( --activate)?$, \
  /usr/local/libexec/put-update ^(--instalar|--manual (sistema|nativos|flatpaks))$, \
  /usr/local/libexec/callas-release "", \
  /usr/local/libexec/callas-maintenance ^--(clean|report|orphans) [^ ]+$, \
  /usr/local/libexec/callas-game-logs ^--collect [^ ]+( --jogo [0-9]{1,20})?$, \
  /usr/local/libexec/callas-hd500-reparar --recriar, \
  /usr/local/libexec/callas-kernel-policy ^--(kernel-select|nvidia-select|nvidia-repair-installed) [^ ]+$, \
  /usr/local/libexec/callas-secure-boot ^(--prepare|--setup-eac|--(boot-profile|install-cachyos) [^ ]+)$, \
  /usr/local/libexec/callas-automount ^[^ ]+ --manual$, \
  /usr/local/libexec/callas-defaults ^--(restore|update) .+$, \
  /usr/local/libexec/callas-uninstall ^--remove (native|flatpak-system) [^ ]+$, \
  /usr/local/libexec/callas-native ^--graphics [^ ]+$, \
  /usr/local/libexec/callas-native ^--install( (alsa-lib|at-spi2-core|curl|gcc|git|gnupg|gtk3|hidapi|libnotify|libsecret|libxss|libxtst|nodejs|npm|nss|pkgconf|pyside6|rust|tar|xdg-utils|xz|zstd))+$, \
  /usr/bin/python3 ^-I /usr/local/lib/callas-update/callas-extras[.]py --root-(mount|unmount|pacote|risemode|perifericos) .+$, \
  /usr/bin/python3 ^-I /usr/local/lib/callas-update/callas-extras[.]py --root-ventoy (idioma|remover)$, \
  /usr/bin/python3 ^-I /usr/local/lib/callas-update/callas-extras[.]py --root-remoto (senha|desligar|reiniciar|suspender|roda|sem-roda|(acordar|padrao|ouvir) [A-Za-z0-9_.-]{1,15})$, \
  /usr/bin/bash ^-- /usr/local/libexec/callas-kde-desligamento-login --sistema (aplicar|monitor) [A-Za-z0-9-]+$
Defaults!CALLAS_CENTRAL secure_path="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin"
%wheel ALL=(root) NOPASSWD: CALLAS_CENTRAL
SUDO
  chmod 0440 /etc/sudoers.d/20-callas-security.novo
  visudo -cf /etc/sudoers.d/20-callas-security.novo
  mv -f /etc/sudoers.d/20-callas-security.novo /etc/sudoers.d/20-callas-security
  # 4.1.6 could enter from the phone without the password; nothing of that stays.
  rm -f /etc/sddm.conf.d/zzz-callas-remoto.conf /run/callas-remoto-entrada.conf

  cat > /etc/sysctl.d/60-callas-security.conf <<'SYSCTL'
fs.protected_hardlinks = 1
fs.protected_symlinks = 1
fs.protected_fifos = 2
fs.protected_regular = 2
kernel.kptr_restrict = 2
kernel.dmesg_restrict = 1
SYSCTL
  if ! systemd-detect-virt --chroot >/dev/null; then
    sysctl -p /etc/sysctl.d/60-callas-security.conf
  fi

  # Keep another configured firewall rather than install competing live rules.
  # In a chroot, systemctl skips is-active and returns 0, as if both were running.
  if ! systemd-detect-virt --chroot >/dev/null &&
      { systemctl is-active --quiet firewalld || systemctl is-active --quiet nftables; }; then
    printf 'Outro firewall ativo: regras existentes preservadas; UFW não ativado.\n'
  # In a clean install, SSH belongs to the ISO; rules only load at the next boot.
  elif [[ -n ${SSH_CONNECTION:-} ]] && ! systemd-detect-virt --chroot >/dev/null; then
    printf 'Sessão SSH detectada: ativação do UFW pendente de revisão local.\n'
  else
    sed -i 's/^IPV6=.*/IPV6=yes/' /etc/default/ufw
    ufw default deny incoming
    ufw default allow outgoing
    ufw logging low
    if ! grep -q '^ENABLED=yes' /etc/ufw/ufw.conf; then
      if systemd-detect-virt --chroot >/dev/null; then
        sed -i 's/^ENABLED=.*/ENABLED=yes/' /etc/ufw/ufw.conf
      else
        ufw --force enable
      fi
    elif ! systemd-detect-virt --chroot >/dev/null; then
      ufw reload
    fi
    systemctl enable ufw
    printf 'UFW configurado; IPv4 e IPv6, entrada bloqueada por padrão.\n'
  fi

  # No server is enabled by this migration. If SSH is installed, disallow root.
  if [[ -d /etc/ssh/sshd_config.d ]]; then
    printf 'PermitRootLogin no\n' > /etc/ssh/sshd_config.d/00-callas-no-root.conf
    if command -v sshd >/dev/null; then
      sshd -t
      if systemctl is-active --quiet sshd; then systemctl reload sshd; fi
    fi
  fi

  if [[ -f /etc/systemd/system/risemode-driver.service ]]; then
    id callas-hw >/dev/null 2>&1 || useradd --system --user-group --no-create-home --shell /usr/bin/nologin callas-hw
    install -d -m 0755 /etc/systemd/system/risemode-driver.service.d
    cat > /etc/systemd/system/risemode-driver.service.d/security.conf <<'HARDWARE'
[Service]
User=callas-hw
Group=callas-hw
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
RestrictSUIDSGID=true
HARDWARE
    cat > /etc/udev/rules.d/99-risemode.rules <<'UDEV'
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="aa88", ATTRS{idProduct}=="8666", GROUP="callas-hw", MODE="0660", TAG+="uaccess"
SUBSYSTEM=="usb", ATTRS{idVendor}=="aa88", ATTRS{idProduct}=="8666", GROUP="callas-hw", MODE="0660", TAG+="uaccess"
UDEV
    if ! systemd-detect-virt --chroot >/dev/null; then
      systemctl daemon-reload
      udevadm control --reload-rules
      udevadm trigger --subsystem-match=hidraw
      if systemctl is-active --quiet risemode-driver; then systemctl restart risemode-driver; fi
    fi
  fi

  if ! id callas-aur >/dev/null 2>&1; then
    useradd --system --user-group --no-create-home --home-dir /var/empty/callas-aur --shell /usr/bin/nologin callas-aur
  fi
  [[ $(getent passwd callas-aur | cut -d: -f6-7) == /var/empty/callas-aur:/usr/bin/nologin ]] || {
    echo 'A conta callas-aur já existe com uma configuração inesperada.' >&2; return 1;
  }
  [[ $(id -nG callas-aur) == callas-aur ]] || { echo 'Grupos da conta de compilação inesperados.' >&2; return 1; }

  cat > /etc/systemd/system/callas-maintenance.service <<UNIT
[Unit]
Description=Limpeza conservadora e rotação dos backups Callas OS
[Service]
Type=oneshot
ExecStart=/usr/local/libexec/callas-maintenance --clean $usuario
Nice=10
IOSchedulingClass=idle
NoNewPrivileges=true
UNIT
  cat > /etc/systemd/system/callas-maintenance.timer <<'TIMER'
[Unit]
Description=Manutenção automática diária do Callas OS
[Timer]
OnBootSec=15min
OnUnitInactiveSec=1d
Unit=callas-maintenance.service
[Install]
WantedBy=timers.target
TIMER
  if systemd-detect-virt --chroot >/dev/null; then
    systemctl --root=/ enable callas-maintenance.timer
  else
    systemctl daemon-reload
    systemctl enable --now callas-maintenance.timer
  fi

  # Spotify upgrades replace package files and can reset their ACLs. Apply the
  # same per-user permissions after each native package install/upgrade.
  cat > /etc/pacman.d/hooks/95-callas-spotify-permissions.hook <<'SPOTIFY_HOOK'
[Trigger]
Operation = Install
Operation = Upgrade
Type = Package
Target = spotify

[Action]
Description = Preparar permissões do Spotify para Spicetify do usuário Callas OS
When = PostTransaction
Exec = /usr/local/libexec/callas-spotify-permissions
SPOTIFY_HOOK
  if [[ ${2:-} != --config-update ]]; then
    /usr/local/libexec/callas-spotify-permissions "$usuario"
  fi

# CALLAS_CLOCK_APPEARANCE_BEGIN
  if [[ ${2:-} == --config-update ]]; then
    uid_relogio=$(id -u "$usuario")
    home_relogio=$(getent passwd "$usuario" | cut -d: -f6)
    runuser -u "$usuario" -- env -i PATH=/usr/bin:/bin HOME="$home_relogio" \
      USER="$usuario" LOGNAME="$usuario" LANG=C.UTF-8 XDG_RUNTIME_DIR="/run/user/$uid_relogio" \
      DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid_relogio/bus" \
      /usr/local/libexec/callas-widget --migrate-appearance
  fi
# CALLAS_CLOCK_APPEARANCE_END
  /usr/local/libexec/callas-game-logs --install-system
  if [[ ${2:-} == --config-update ]]; then
    /usr/local/libexec/put-update --instalar-para "$usuario" --preserve-schedule
  else
    /usr/local/libexec/put-update --instalar-para "$usuario"
  fi
  # Same graphical updater for clean installation and option 5; updates are manual.
  python "$stage/callas-update-gui-install.py" --install-system "$usuario" \
    --gui "$stage/callas-update-gui.py"
  # Shared by --installation and --config-update: Callas Periféricos takes the
  # place of Callas Baterias and Solaar, with the package the Central also uses.
  python /usr/local/lib/callas-update/callas-extras.py --root-callas-os "$usuario"
  # CALLAS_GLASS_BEGIN
  if [[ ${2:-} == --installation ]]; then
    install -m 0755 "$stage/callas-kde-desligamento-login.sh" /usr/local/libexec/callas-kde-desligamento-login
    install_appearance --clean
    python "$stage/callas-kde-defaults.py" "$stage/callas-profile.png" --initial-user "$usuario"
    home_aparencia=$(getent passwd "$usuario" | cut -d: -f6)
    runuser -u "$usuario" -- env -i PATH=/usr/bin:/bin HOME="$home_aparencia" \
      /usr/local/libexec/callas-appearance mark-clean
    # Plasma liga o Não perturbe sozinho nestes casos e tira o som. Só a instalação limpa muda
    # o padrão; o pop-up fica atrás do jogo pela regra que callas-kde-defaults.py instala.
    for chave in WhenFullscreen WhenScreenSharing WhenScreensMirrored; do
      runuser -u "$usuario" -- env -i PATH=/usr/bin:/bin HOME="$home_aparencia" \
        kwriteconfig6 --file plasmanotifyrc --group DoNotDisturb --key "$chave" --type bool false ||
        printf 'Aviso: não consegui desligar o Não perturbe automático (%s).\n' "$chave" >&2
    done
  else
    python "$stage/callas-kde-defaults.py" "$stage/callas-profile.png"
  fi
  if [[ ${2:-} != --config-update ]]; then
    /usr/local/libexec/callas-kernel-check --verify-only
  fi
  if [[ ${2:-} == --installation ]]; then
    if [[ ! -x /usr/local/libexec/callas-storage-setup ]]; then
      python "$stage/callas-automount.py" "$usuario"
    fi
  fi
  printf '%s\n' '2026.11.11.security3' > /etc/callas-os/security-version
  printf 'Segurança aplicada. NVIDIA e senhas preservadas.\n'
}
# Do not place this function in an if/|| condition: Bash would suppress
# errexit for every command inside it and allow a failed transaction to continue.
seguranca "$@"
