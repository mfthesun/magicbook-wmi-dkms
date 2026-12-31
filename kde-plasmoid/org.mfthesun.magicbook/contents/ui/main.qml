// HONOR MagicBook / Huawei MateBook control widget for KDE Plasma 6.
// Backend: cross-DE CLI `magicbook-ctl` (installed to /usr/local/bin/magicbook-ctl).
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.components as PC3
import org.kde.plasma.extras as PlasmaExtras
import org.kde.plasma.plasma5support as P5Support
import org.kde.kirigami as Kirigami

PlasmoidItem {
    id: root

    readonly property bool isRu: Qt.locale().name.startsWith("ru")
    readonly property string ctlCmd: "magicbook-ctl"

    property var st: null
    property bool missingCtl: false
    property string errorText: ""
    property bool refreshInFlight: false
    property bool refreshPending: false

    function tr(ru, en) {
        return root.isRu ? ru : en
    }

    function profileLabel(id) {
        switch (id) {
        case "power-saver": return tr("Энергосб.", "Saver")
        case "balanced": return tr("Баланс", "Balanced")
        case "performance": return tr("Произв.", "Perf.")
        default: return id
        }
    }

    function runCtl(args, callback) {
        const cmd = root.ctlCmd + " " + args
        exec.run(cmd, (exitCode, stdout, stderr) => {
            if (exitCode === 127) {
                root.missingCtl = true
                root.st = null
                if (callback)
                    callback(exitCode, stdout, stderr)
                return
            }
            root.missingCtl = false
            if (callback) {
                callback(exitCode, stdout, stderr)
            } else {
                if (exitCode !== 0 && stderr.trim().length > 0)
                    root.errorText = stderr.trim()
                else
                    root.errorText = ""
                root.refresh()
            }
        })
    }

    function refresh() {
        if (root.refreshInFlight) {
            root.refreshPending = true
            return
        }
        root.refreshInFlight = true
        runCtl("status --json", (exitCode, stdout, stderr) => {
            root.refreshInFlight = false
            if (exitCode !== 127) {
                if (exitCode !== 0) {
                    root.errorText = (stderr || stdout || "").trim()
                } else {
                    try {
                        root.st = JSON.parse(stdout)
                        root.errorText = ""
                    } catch (e) {
                        root.errorText = tr("Ошибка чтения JSON от magicbook-ctl", "Failed to parse JSON from magicbook-ctl")
                    }
                }
            }
            if (root.refreshPending) {
                root.refreshPending = false
                root.refresh()
            }
        })
    }

    function formatTelemetry() {
        if (!root.st)
            return ""
        const parts = []
        if (root.st.fans && root.st.fans.fan1 !== null) {
            const f1 = root.st.fans.fan1
            const f2 = root.st.fans.fan2
            parts.push(f2 !== null
                ? tr("Вентил.: ", "Fans: ") + f1 + "/" + f2 + " RPM"
                : tr("Вентил.: ", "Fan: ") + f1 + " RPM")
        }
        if (root.st.temps) {
            if (root.st.temps.cpu_c !== null)
                parts.push("CPU " + root.st.temps.cpu_c + "°C")
            if (root.st.temps.ssd_c !== null)
                parts.push("SSD " + root.st.temps.ssd_c + "°C")
        }
        if (root.st.battery) {
            const b = root.st.battery
            if (b.health_pct !== null) {
                let s = tr("АКБ ", "Bat ") + b.health_pct + "%"
                if (b.cycles !== null && b.cycles >= 0)
                    s += " · " + b.cycles + tr(" ц.", " cyc")
                if (b.watts !== null && b.watts >= 0.2)
                    s += " · " + b.watts.toFixed(1) + tr(" Вт", " W")
                parts.push(s)
            }
        }
        return parts.join("  ·  ")
    }

    toolTipMainText: "HONOR MagicBook"
    toolTipSubText: root.st && root.st.kbd && root.st.kbd.mode
        ? tr("Подсветка: ", "Backlight: ") + root.st.kbd.mode
        : tr("Управление ноутбуком", "Laptop hardware controls")

    onExpandedChanged: {
        if (expanded)
            refresh()
    }

    Timer {
        interval: 2000
        repeat: true
        running: root.expanded && !root.missingCtl
        onTriggered: root.refresh()
    }

    Component.onCompleted: refresh()

    P5Support.DataSource {
        id: exec
        engine: "executable"
        connectedSources: []
        property var handlers: ({})
        property int seq: 0

        function run(cmd, cb) {
            seq += 1
            // Shell comment makes each source key unique without changing argv
            const key = cmd + " # mbook-" + seq
            handlers[key] = cb
            connectSource(key)
        }

        onNewData: (source, data) => {
            const cb = handlers[source]
            delete handlers[source]
            disconnectSource(source)
            if (cb)
                cb(data["exit code"], data["stdout"] || "", data["stderr"] || "")
        }
    }

    fullRepresentation: PlasmaExtras.Representation {
        Layout.minimumWidth: Kirigami.Units.gridUnit * 19
        Layout.preferredWidth: Kirigami.Units.gridUnit * 20
        Layout.implicitHeight: contentCol.implicitHeight + Kirigami.Units.largeSpacing * 2

        header: PlasmaExtras.PlasmoidHeading {
            RowLayout {
                anchors.fill: parent
                Kirigami.Icon {
                    source: "computer"
                    Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
                    Layout.preferredHeight: Kirigami.Units.iconSizes.smallMedium
                }
                PC3.Label {
                    text: "HONOR MagicBook"
                    font.weight: Font.DemiBold
                    Layout.fillWidth: true
                }
                PC3.ToolButton {
                    icon.name: "view-refresh"
                    PC3.ToolTip.text: tr("Обновить", "Refresh")
                    PC3.ToolTip.visible: hovered
                    onClicked: root.refresh()
                }
            }
        }

        ColumnLayout {
            id: contentCol
            anchors {
                left: parent.left
                right: parent.right
                top: parent.top
                margins: Kirigami.Units.smallSpacing
            }
            spacing: Kirigami.Units.smallSpacing

            PC3.Label {
                visible: root.missingCtl
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
                text: tr(
                    "Не найден magicbook-ctl. Установите magicbook-wmi-dkms (sudo bash install.sh).",
                    "magicbook-ctl was not found. Install magicbook-wmi-dkms (sudo bash install.sh)."
                )
            }

            // 1. Keyboard backlight
            PC3.Label {
                visible: root.st !== null && root.st.kbd && root.st.kbd.available
                text: tr("Подсветка клавиатуры", "Keyboard backlight")
                font.pointSize: Kirigami.Theme.smallFont.pointSize
                opacity: 0.75
            }
            RowLayout {
                visible: root.st !== null && root.st.kbd && root.st.kbd.available
                Layout.fillWidth: true
                spacing: 4
                Repeater {
                    model: [
                        { id: "auto", label: tr("Авто", "Auto") },
                        { id: "low", label: tr("Слабая", "Low") },
                        { id: "high", label: tr("Сильная", "High") },
                        { id: "off", label: tr("Выкл", "Off") }
                    ]
                    delegate: PC3.Button {
                        required property var modelData
                        text: modelData.label
                        checkable: true
                        checked: root.st !== null && root.st.kbd && root.st.kbd.mode === modelData.id
                        Layout.fillWidth: true
                        onClicked: root.runCtl("kbd " + modelData.id)
                    }
                }
            }

            // 2. Auto-off timer
            RowLayout {
                visible: root.st !== null && root.st.kbd && root.st.kbd.available && root.st.kbd.timeout_sec !== null
                Layout.fillWidth: true
                spacing: 4
                Repeater {
                    model: [
                        { sec: 15, label: tr("15с", "15s") },
                        { sec: 30, label: tr("30с", "30s") },
                        { sec: 60, label: tr("1м", "1m") },
                        { sec: 300, label: tr("5м", "5m") },
                        { sec: 0, label: "∞" }
                    ]
                    delegate: PC3.Button {
                        required property var modelData
                        text: modelData.label
                        checkable: true
                        checked: root.st !== null && root.st.kbd && root.st.kbd.timeout_sec === modelData.sec
                        Layout.fillWidth: true
                        onClicked: root.runCtl("timeout " + modelData.sec)
                    }
                }
            }

            // 3. Fn-Lock
            PC3.CheckBox {
                visible: root.st !== null && root.st.fn_lock !== null
                text: "Fn-Lock"
                checked: root.st !== null && root.st.fn_lock === true
                onClicked: root.runCtl("fnlock toggle")
            }

            // 4. Display refresh rate
            PC3.Label {
                visible: root.st !== null && root.st.display && Object.keys(root.st.display.modes || {}).length >= 2
                text: tr("Частота экрана", "Refresh rate")
                font.pointSize: Kirigami.Theme.smallFont.pointSize
                opacity: 0.75
            }
            RowLayout {
                visible: root.st !== null && root.st.display && Object.keys(root.st.display.modes || {}).length >= 2
                Layout.fillWidth: true
                spacing: 4
                Repeater {
                    model: root.st && root.st.display ? Object.keys(root.st.display.modes) : []
                    delegate: PC3.Button {
                        required property string modelData
                        text: modelData + tr(" Гц", " Hz")
                        checkable: true
                        checked: root.st !== null && root.st.display && String(root.st.display.current_hz) === modelData
                        Layout.fillWidth: true
                        onClicked: root.runCtl("rate " + modelData)
                    }
                }
            }

            // 5. Power profile
            PC3.Label {
                visible: root.st !== null && root.st.profile && root.st.profile.current
                         && (root.st.profile.choices || []).length > 0
                text: tr("Профиль питания", "Power profile")
                font.pointSize: Kirigami.Theme.smallFont.pointSize
                opacity: 0.75
            }
            RowLayout {
                visible: root.st !== null && root.st.profile && root.st.profile.current
                         && (root.st.profile.choices || []).length > 0
                Layout.fillWidth: true
                spacing: 4
                Repeater {
                    model: {
                        const choices = (root.st && root.st.profile && root.st.profile.choices)
                            ? root.st.profile.choices : []
                        return choices.map(id => ({ id: id, label: root.profileLabel(id) }))
                    }
                    delegate: PC3.Button {
                        required property var modelData
                        text: modelData.label
                        checkable: true
                        checked: root.st !== null && root.st.profile && root.st.profile.current === modelData.id
                        Layout.fillWidth: true
                        onClicked: root.runCtl("profile " + modelData.id)
                    }
                }
            }

            // 6. Battery protection thresholds
            PC3.Label {
                visible: root.st !== null && root.st.battery && root.st.battery.thresholds !== null
                text: tr("Защита батареи", "Battery protection")
                font.pointSize: Kirigami.Theme.smallFont.pointSize
                opacity: 0.75
            }
            RowLayout {
                visible: root.st !== null && root.st.battery && root.st.battery.thresholds !== null
                Layout.fillWidth: true
                spacing: 4
                Repeater {
                    model: [
                        { id: "home", s: 40, e: 70, label: "40–70%" },
                        { id: "office", s: 70, e: 90, label: "70–90%" },
                        { id: "travel", s: 95, e: 100, label: "95–100%" },
                        { id: "full", s: 0, e: 100, label: "100%" }
                    ]
                    delegate: PC3.Button {
                        required property var modelData
                        text: modelData.label
                        checkable: true
                        checked: root.st !== null && root.st.battery && root.st.battery.thresholds
                                 && root.st.battery.thresholds.start === modelData.s
                                 && root.st.battery.thresholds.end === modelData.e
                        Layout.fillWidth: true
                        onClicked: root.runCtl("battery " + modelData.id)
                    }
                }
            }

            // 7. Audio EasyEffects presets
            PC3.Label {
                visible: root.st !== null && root.st.audio !== null
                text: tr("Звук (EasyEffects)", "Audio (EasyEffects)")
                font.pointSize: Kirigami.Theme.smallFont.pointSize
                opacity: 0.75
            }
            RowLayout {
                visible: root.st !== null && root.st.audio !== null
                Layout.fillWidth: true
                spacing: 4
                Repeater {
                    model: [
                        { id: "standard", label: tr("Стандарт", "Std") },
                        { id: "cinema", label: tr("Кино", "Cinema") },
                        { id: "music", label: tr("Музыка", "Music") },
                        { id: "night", label: tr("Ночной", "Night") }
                    ]
                    delegate: PC3.Button {
                        required property var modelData
                        text: modelData.label
                        checkable: true
                        checked: root.st !== null && root.st.audio && root.st.audio.active === modelData.id
                        Layout.fillWidth: true
                        onClicked: root.runCtl("audio " + modelData.id)
                    }
                }
            }

            // 8. Webcam
            PC3.CheckBox {
                visible: root.st !== null && root.st.camera && root.st.camera.available
                text: tr("Веб-камера", "Webcam")
                checked: root.st !== null && root.st.camera && root.st.camera.enabled === true
                onClicked: root.runCtl("camera toggle")
            }

            // 9. Telemetry
            PC3.Label {
                visible: root.formatTelemetry().length > 0
                text: root.formatTelemetry()
                font.pointSize: Kirigami.Theme.smallFont.pointSize
                opacity: 0.75
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
            }

            PC3.Label {
                visible: root.errorText.length > 0
                text: root.errorText
                color: Kirigami.Theme.negativeTextColor
                font.pointSize: Kirigami.Theme.smallFont.pointSize
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
            }
        }
    }
}
