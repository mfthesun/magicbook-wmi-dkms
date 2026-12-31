#!/bin/bash
# Установка: sudo bash install.sh     Откат: sudo bash install.sh --remove
set -e
cd "$(dirname "$0")"
usage() {
  echo "Usage: sudo bash install.sh [--install|--remove|--uninstall]"
}

remove_dkms() {
  while IFS= read -r module; do
    [ -n "$module" ] && dkms remove "$module" --all >/dev/null 2>&1 || true
  done < <(dkms status huawei-wmi-dra 2>/dev/null | awk '{sub(/[:,]$/, "", $1); print $1}')
}

case "${1:-}" in
  --remove|--uninstall)
    remove_dkms
    systemctl disable --now honor-dra-helper 2>/dev/null || true
    rm -f /usr/local/sbin/honor-dra-helper.py /usr/local/bin/magicbook-ctl /etc/systemd/system/honor-dra-helper.service /etc/udev/rules.d/90-honor-dra-kbd.rules
    udevadm control --reload-rules 2>/dev/null || true
    udevadm trigger --subsystem-match=leds --subsystem-match=platform --subsystem-match=usb 2>/dev/null || true
    systemctl daemon-reload
    modprobe -r huawei_wmi; modprobe huawei_wmi; systemctl restart upower
    systemctl restart power-profiles-daemon 2>/dev/null || true
  if [ -n "$SUDO_USER" ]; then
    uid=$(id -u "$SUDO_USER")
    su - "$SUDO_USER" -c "XDG_RUNTIME_DIR=/run/user/$uid DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus systemctl --user restart org.gnome.SettingsDaemon.Power.target" 2>/dev/null || true
  fi
    echo "Удалено, работает штатный huawei-wmi."; exit 0
    ;;
  ""|--install)
    remove_dkms
    rm -rf /usr/src/huawei-wmi-dra-0.6 && cp -r huawei-wmi-dra-0.6 /usr/src/
    dkms install huawei-wmi-dra/0.6
    modprobe -r huawei_wmi; modprobe huawei_wmi
    install -m 755 helper/honor-dra-helper.py /usr/local/sbin/
    install -m 755 helper/magicbook-ctl /usr/local/bin/
    [ -f /etc/honor-dra-helper.conf ] || install -m 644 helper/honor-dra-helper.conf /etc/
    install -m 644 helper/honor-dra-helper.service /etc/systemd/system/
    install -m 644 helper/90-honor-dra-kbd.rules /etc/udev/rules.d/
    udevadm control --reload-rules
    udevadm trigger --subsystem-match=leds --subsystem-match=platform --subsystem-match=usb
    systemctl daemon-reload
    systemctl enable honor-dra-helper >/dev/null 2>&1; systemctl restart honor-dra-helper
    systemctl restart upower
    systemctl restart power-profiles-daemon 2>/dev/null || true
    if [ -n "$SUDO_USER" ]; then
      uid=$(id -u "$SUDO_USER")
      su - "$SUDO_USER" -c "XDG_RUNTIME_DIR=/run/user/$uid DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus systemctl --user restart org.gnome.SettingsDaemon.Power.target" 2>/dev/null || true
    fi
    echo; echo "=== Проверка ==="
    modinfo -n huawei_wmi
    cat /sys/class/leds/platform::kbd_backlight/max_brightness
    systemctl --no-pager -n 5 status honor-dra-helper | tail -5
    ;;
  -h|--help)
    usage
    exit 0
    ;;
  *)
    echo "Неизвестный аргумент: $1" >&2
    usage >&2
    exit 1
    ;;
esac
