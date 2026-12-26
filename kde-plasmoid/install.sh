#!/usr/bin/env bash
# Установка виджета HONOR MagicBook для KDE Plasma 6:
#   ./install.sh            — установить / обновить плазмоид для текущего пользователя
#   ./install.sh --remove   — удалить плазмоид
#   ./install.sh --package  — собрать архив magicbook-plasma.plasmoid
set -euo pipefail
cd "$(dirname "$0")"

PKG="org.mfthesun.magicbook"
if [ "${1:-}" = "--package" ]; then
  OUT="magicbook-plasma.plasmoid"
  rm -f "$OUT"
  python3 - "$PKG" "$OUT" <<'PY'
import os, sys, zipfile
src, out = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
    for root, _dirs, files in os.walk(src):
        for fn in sorted(files):
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, src)
            zf.write(full, rel)
print("Собрано:", out)
PY
  exit 0
fi

if ! command -v kpackagetool6 >/dev/null 2>&1; then
  echo "kpackagetool6 не найден — установите пакет kde-cli-tools / plasma-framework (KDE Plasma 6)." >&2
  exit 1
fi

if [ "${1:-}" = "--remove" ]; then
  kpackagetool6 -t Plasma/Applet -r "$PKG"
  echo "Удалено: $PKG"
  exit 0
fi

if kpackagetool6 -t Plasma/Applet -s "$PKG" >/dev/null 2>&1; then
  kpackagetool6 -t Plasma/Applet -u "$PKG"
  echo "Обновлено: $PKG"
else
  kpackagetool6 -t Plasma/Applet -i "$PKG"
  echo "Установлено: $PKG"
fi
echo "Добавьте виджет «HONOR MagicBook» в системный трей или на панель KDE Plasma."
