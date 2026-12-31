# HONOR MagicBook Pro 16 (`DRA-XX`) — WMI DKMS Driver & Helper

Out-of-tree DKMS-модуль `huawei-wmi-dra` (`0.6`) и системный helper `honor-dra-helper.py` для **HONOR MagicBook Pro 16 (2024, `DRA-XX`)** на Linux (ядро `6.14–7.x`, т.е. нижняя граница `6.14`; Ubuntu 24.04 / 26.04). Нижняя граница `6.14` определяется API LED (`LED_RETAIN_AT_SHUTDOWN`), `platform_profile` и `cleanup.h` (`kzalloc` вместо `kzalloc_obj` из `7.0`).

## Возможности

- **Подсветка клавиатуры (`platform::kbd_backlight`, `max_brightness = 2`)**:
  - управление через `\GKBM`/`\SKBM`, аппаратный цикл `Fn+Space` (`0x2b1–0x2b4`, `0x2b5` с перечитыванием `\GKBM`, `LED_BRIGHT_HW_CHANGED`), сохранение режима при suspend/resume (включая `AUTO`);
  - таймаут автовыключения `stop_timeout` (`\GKBT`/`\SKBT`, ввод в секундах `0..65535` или с суффиксами `s`/`m`/`h` — максимум `65535s` / `1092m` / `18h`, суффикса `d` нет; вывод в формате `30s`, `0` отключает выключение);
  - точная таблица автоподсветки по датчику освещённости (ALS) из Windows `osdservice.exe` (`0–110 лк → 60`, `90–260 лк → 30`, `240+ лк → 0`).
- **`platform_profile`** (`balanced` / `performance` через `0x0E04` `\GTUB` (get) и `0x0F04` `\STUB` (set), интеграция с `power-profiles-daemon`).
- **Датчики `hwmon` `huawei_wmi`**: обороты вентиляторов `fan1_input`, `fan2_input` через `\GFNS` (`0x0802`); температура батареи `temp1_input` (`temp1_label = battery`, миллиградусы °C) через `\GTMP(0x0E)`; напряжения групп ячеек `in0_input..in3_input` (`in*_label = cell1..cell4`, мВ) через `\GBAI 0x07..0x0A`. Номера `cell1..cell4` соответствуют селекторам, физический порядок групп не утверждается.
- **`Fn-Lock` (`fn_lock_state`)**: через WMI `0x0604`/`0x0704` с fallback на `\GFRS`/`\SFRS`.
- **Горячие клавиши**: `Fn+R` (`0x2a7` → `KEY_REFRESH_RATE_TOGGLE`, кросс-DE переключение герцовки: Mutter / KDE `kscreen-doctor` / `wlr-randr` / `hyprctl` / `xrandr`), `F8` (переключение USB-камеры `3277:009f`), тачпад (`0x283`/`0x2a3`).
- **Кросс-DE CLI `magicbook-ctl`** (`/usr/local/bin/magicbook-ctl`): `status [--json]`, `kbd`, `timeout`, `fnlock`, `battery`, `camera`, `profile`, `audio`, `rate` — работает на GNOME, KDE, Sway, Hyprland, X11 и в TTY. Прямая установка `magicbook-ctl rate <Hz>` поддерживается только через GNOME Mutter или KDE `kscreen-doctor`; на остальных бэкендах (`wlr-randr`, `hyprctl`, `xrandr`) используйте `magicbook-ctl rate cycle`.
- **Виджет KDE Plasma 6** (`kde-plasmoid/org.mfthesun.magicbook`): нативный плазмоид системного трея поверх `magicbook-ctl` (установка: `bash kde-plasmoid/install.sh`).
- **`udev`-правило `90-honor-dra-kbd.rules`**: права на запись в `brightness`, `auto_mode`, `stop_timeout`, `charge_control_thresholds`, `fn_lock_state` и `authorized` веб-камеры `3277:009f` для группы `input` (`auto_level` остаётся доступным на запись только root — его пишет сервис `honor-dra-helper`).

> Запись из `magicbook-ctl` и плазмоида без `sudo` требует членства вашего пользователя в группе `input` (проверка: `id -nG | grep -w input`; добавление: `sudo usermod -aG input "$USER"` с повторным входом в сессию).

## Установка и удаление

```bash
git clone https://github.com/mfthesun/magicbook-wmi-dkms.git
cd magicbook-wmi-dkms
sudo bash install.sh
```

Откат к штатному драйверу ядра:

```bash
sudo bash install.sh --remove
```

Если устанавливали виджет KDE Plasma 6, удалите его отдельно (основной `install.sh --remove` плазмоид не снимает):

```bash
bash kde-plasmoid/install.sh --remove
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
