# HONOR MagicBook Pro 16 (`DRA-XX`) — WMI DKMS Driver & Helper

Out-of-tree DKMS-модуль `huawei-wmi-dra` (`0.6`) и системный helper `honor-dra-helper.py` для **HONOR MagicBook Pro 16 (2024, `DRA-XX`)** на Linux (ядро `6.14–7.x`, Ubuntu 24.04 / 26.04).

## Возможности

- **Подсветка клавиатуры (`platform::kbd_backlight`, `max_brightness = 2`)**:
  - управление через `\GKBM`/`\SKBM`, аппаратный цикл `Fn+Space` (`0x2b1–0x2b4`, `LED_BRIGHT_HW_CHANGED`), сохранение режима при suspend/resume (включая `AUTO`);
  - таймаут автовыключения `stop_timeout` (`\GKBT`/`\SKBT`, ввод `s/m/h/d`, вывод в формате `30s`, `0` отключает выключение);
  - точная таблица автоподсветки по датчику освещённости (ALS) из Windows `osdservice.exe` (`0–110 лк → 60`, `90–260 лк → 30`, `240+ лк → 0`).
- **`platform_profile`** (`balanced` / `performance` через `0x0E04`/`0x0F04` `\STUB`, интеграция с `power-profiles-daemon`).
- **Обороты вентиляторов (`hwmon` `huawei_wmi`)**: `fan1_input`, `fan2_input` через `\GFNS` (`0x0802`).
- **`Fn-Lock` (`fn_lock_state`)**: через WMI `0x0604`/`0x0704` с fallback на `\GFRS`/`\SFRS`.
- **Горячие клавиши**: `Fn+R` (`0x2a7` → `KEY_REFRESH_RATE_TOGGLE`, кросс-DE переключение герцовки: Mutter / KDE `kscreen-doctor` / `wlr-randr` / `hyprctl` / `xrandr`), `F8` (переключение USB-камеры `3277:009f`), тачпад (`0x283`/`0x2a3`).
- **Кросс-DE CLI `magicbook-ctl`** (`/usr/local/bin/magicbook-ctl`): `status [--json]`, `kbd`, `timeout`, `fnlock`, `battery`, `camera`, `profile`, `audio`, `rate` — работает на GNOME, KDE, Sway, Hyprland, X11 и в TTY.
- **Виджет KDE Plasma 6** (`kde-plasmoid/org.mfthesun.magicbook`): нативный плазмоид системного трея поверх `magicbook-ctl` (установка: `bash kde-plasmoid/install.sh`).
- **`udev`-правило `90-honor-dra-kbd.rules`**: права на запись в `platform::kbd_backlight`, `charge_control_thresholds`, `fn_lock_state` и `authorized` веб-камеры `3277:009f` для группы `input`.

## Установка и удаление

```bash
git clone https://github.com/mfthesun/magicbook-wmi-dkms.git
cd magicbook-wmi-dkms
sudo bash install.sh
```

Откат к штатному драйверу ядра:

```bash
sudo bash install.sh --uninstall
```

## Полезные команды

```bash
sensors                                                                  # обороты вентиляторов
powerprofilesctl list                                                    # профили питания
cat /sys/class/leds/platform::kbd_backlight/stop_timeout               # текущий таймаут (30s)
echo 0 | sudo tee /sys/class/leds/platform::kbd_backlight/stop_timeout   # не выключать подсветку
```

## Связанные репозитории

- **Главный хаб (ссылки, хронология, upstream-патчи):** [`mfthesun/honor-magicbook-pro-16-linux`](https://github.com/mfthesun/honor-magicbook-pro-16-linux)
- **Расширение GNOME Quick Settings:** [`mfthesun/magicbook-gnome-extension`](https://github.com/mfthesun/magicbook-gnome-extension)
- **Звук (6 динамиков + EasyEffects):** [`mfthesun/magicbook-linux-audio`](https://github.com/mfthesun/magicbook-linux-audio)
- **Раскладки клавиатуры:** [`mfthesun/magicbook-keyboard-layouts`](https://github.com/mfthesun/magicbook-keyboard-layouts)
- **Сканер отпечатков `10a5:a921`:** [`mfthesun/fpc-a921`](https://github.com/mfthesun/fpc-a921)

## Лицензия

`GPL-2.0-only` — см. [LICENSE](LICENSE).
