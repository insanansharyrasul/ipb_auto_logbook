import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import App 1.0
import "../Theme.js" as Theme
import "../components"

Item {
    id: page

    signal requestOpenDataTab()

    property bool saveWarningDismissed: false

    Connections {
        target: Controller
        function onRunningChanged() {
            if (Controller.running)
                page.saveWarningDismissed = false
        }
    }

    readonly property color statusColor: {
        switch (Controller.statusKind) {
        case "running": return "#F9A825"
        case "success": return Theme.success
        case "warning": return Theme.warning
        case "error": return Theme.danger
        default: return Theme.muted
        }
    }

    readonly property int scrollLatchMs: 60
    property string wallPanel: ""
    property int wallDir: 0
    property double wallHitMs: 0

    function scrollFlick(f, dy) {
        if (!f)
            return false
        var maxY = Math.max(0, f.contentHeight - f.height)
        if (maxY <= 0)
            return false
        var nextY = Math.max(0, Math.min(maxY, f.contentY - dy))
        if (Math.abs(nextY - f.contentY) < 0.5)
            return false
        f.contentY = nextY
        return true
    }

    function scrollNested(inner, dy, panelKey) {
        if (!inner || inner.contentHeight <= inner.height) {
            scrollFlick(runScroll.contentItem, dy)
            return
        }
        var dir = dy < 0 ? -1 : (dy > 0 ? 1 : 0)
        var now = Date.now()
        var maxY = Math.max(0, inner.contentHeight - inner.height)

        if (scrollFlick(inner, dy)) {
            if ((dir < 0 && inner.contentY >= maxY - 0.5) || (dir > 0 && inner.contentY <= 0.5)) {
                wallPanel = panelKey
                wallDir = dir
                wallHitMs = now
            } else {
                wallPanel = ""
                wallDir = 0
                wallHitMs = 0
            }
            return
        }

        if (wallPanel === panelKey && wallDir === dir && (now - wallHitMs) < scrollLatchMs)
            return

        wallPanel = ""
        wallDir = 0
        wallHitMs = 0
        scrollFlick(runScroll.contentItem, dy)
    }

    ScrollView {
        id: runScroll
        anchors.fill: parent
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ScrollBar.vertical.policy: ScrollBar.AsNeeded
        ScrollBar.vertical.interactive: true
        clip: true
        Component.onCompleted: {
            if (contentItem) {
                contentItem.interactive = false
                contentItem.boundsBehavior = Flickable.StopAtBounds
            }
        }

        WheelHandler {
            target: null
            // Wayland marks two-finger scrolling as synthesized, which is ignored unless TouchPad is accepted.
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            onWheel: function(ev) {
                if (failedHover.hovered)
                    return
                var dy = ev.pixelDelta.y !== 0 ? ev.pixelDelta.y : ev.angleDelta.y * 0.5
                if (logHover.hovered)
                    page.scrollNested(logScroll, dy, "log")
                else
                    page.scrollFlick(runScroll.contentItem, dy)
            }
        }

        Item {
            readonly property int bottomMargin: (Theme.pageMargin + Theme.spaceLg) * 2
            width: runScroll.availableWidth
            implicitHeight: contentCol.implicitHeight + Theme.pageMargin + bottomMargin
            height: Math.max(runScroll.availableHeight, implicitHeight)

            ColumnLayout {
                id: contentCol
                anchors.fill: parent
                anchors.leftMargin: Theme.pageMargin
                anchors.rightMargin: Theme.pageMargin
                anchors.topMargin: Theme.pageMargin
                anchors.bottomMargin: parent.bottomMargin
                spacing: Theme.spaceLg

        SetupSection {
            Layout.fillWidth: true
            enabled: !Controller.running
            onAttentionNeeded: runScroll.contentItem.contentY = 0
        }

        Card {
            title: "4. Kirim"
            Layout.fillWidth: true

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceLg

                AppButton {
                    text: Controller.running ? "■  Stop" : "▶  Start"
                    variant: Controller.running ? "danger" : "success"
                    enabled: !Controller.stopping && !Controller.fetching
                    onClicked: {
                        if (Controller.running)
                            Controller.stop()
                        else
                            Controller.start()
                    }
                }

                AppButton {
                    visible: !Controller.running && Controller.failedEntries.count > 0
                    enabled: Controller.failedEntries.selectedCount > 0 && !Controller.fetching
                    text: "↻  Retry"
                    variant: "primary"
                    onClicked: Controller.retryFailed()
                }

                Text {
                    Layout.fillWidth: true
                    text: Controller.statusText
                    color: page.statusColor
                    font.pixelSize: Theme.fontSize
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }

                RowLayout {
                    enabled: !Controller.running && !Controller.fetching
                    spacing: Theme.spaceSm

                    AppButton {
                        text: "Load Config"
                        ToolTip.visible: hovered
                        ToolTip.delay: 400
                        ToolTip.text: "Buka pengaturan yang pernah disimpan"
                        onClicked: Controller.chooseLoadConfig()
                    }
                    AppButton {
                        text: "Save Config"
                        ToolTip.visible: hovered
                        ToolTip.delay: 400
                        ToolTip.text: "Simpan aktivitas, dosen, logbook, folder bukti dan mode ke file. Password tidak ikut disimpan."
                        onClicked: Controller.chooseSaveConfig()
                    }
                }
            }

            ProgressBar {
                id: progress
                Layout.fillWidth: true
                from: 0
                to: Controller.progressTotal > 0 ? Controller.progressTotal : 1
                value: Controller.progressCurrent

                background: Rectangle {
                    implicitHeight: 6
                    radius: 3
                    color: Theme.track
                }

                contentItem: Item {
                    implicitHeight: 6

                    Rectangle {
                        width: parent.width * progress.visualPosition
                        height: parent.height
                        radius: 3
                        color: Theme.accent
                    }
                }
            }

            Rectangle {
                visible: Controller.hasUnsavedChanges
                Layout.fillWidth: true
                implicitHeight: unsavedRunText.implicitHeight + Theme.spaceSm * 2
                radius: Theme.radiusSm
                color: Theme.warningBg
                border.width: 1
                border.color: Theme.warningBorder

                Text {
                    id: unsavedRunText
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.margins: Theme.spaceSm
                    text: "⚠ Ada perubahan di Logbook Data yang belum disimpan. Simpan CSV terlebih dahulu, atau perubahan terbaru tidak masuk ke logbook (kecuali saat Retry baris gagal)."
                    color: Theme.warning
                    font.pixelSize: Theme.fontSizeSmall
                    wrapMode: Text.Wrap
                }
            }
        }

        Card {
            title: "Failed & Unprocessed Entries"
            visible: Controller.failedEntries.count > 0
            Layout.fillWidth: true

            Flow {
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                Repeater {
                    model: [
                        {
                            count: Controller.failedEntries.fillFailedCount,
                            label: "Gagal Isi",
                            fg: Theme.danger,
                            bg: Theme.dangerBg,
                            dot: Theme.danger
                        },
                        {
                            count: Controller.failedEntries.saveFailedCount,
                            label: "Gagal Simpan",
                            fg: Theme.warning,
                            bg: Theme.warningBg,
                            dot: Theme.warningBorder
                        },
                        {
                            count: Controller.failedEntries.unprocessedCount,
                            label: "Belum Diupload",
                            fg: Theme.textSoft,
                            bg: Theme.navBackground,
                            dot: Theme.placeholder
                        }
                    ]

                    Rectangle {
                        required property var modelData
                        visible: modelData.count > 0
                        implicitWidth: summaryPillRow.implicitWidth + 16
                        implicitHeight: 26
                        radius: 13
                        color: modelData.bg

                        RowLayout {
                            id: summaryPillRow
                            anchors.centerIn: parent
                            spacing: 6

                            Rectangle {
                                width: 7
                                height: 7
                                radius: 3.5
                                color: modelData.dot
                            }

                            Text {
                                text: modelData.count + " " + modelData.label
                                color: modelData.fg
                                font.pixelSize: Theme.fontSizeSmall
                                font.weight: Font.DemiBold
                            }
                        }
                    }
                }
            }

            Rectangle {
                visible: Controller.failedEntries.hasSelectedSaveFailed && !page.saveWarningDismissed
                Layout.fillWidth: true
                implicitHeight: saveWarnRow.implicitHeight + Theme.spaceSm * 2
                radius: Theme.radiusSm
                color: Theme.warningBg
                clip: true

                Rectangle {
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    width: 3
                    color: Theme.warningBorder
                }

                RowLayout {
                    id: saveWarnRow
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.leftMargin: 14
                    anchors.rightMargin: 10
                    spacing: Theme.spaceMd

                    Text {
                        Layout.fillWidth: true
                        text: "Baris berstatus 'Gagal Simpan' mungkin sudah masuk di Student Portal. Cek portal dulu sebelum retry agar tidak ada baris yang duplikat."
                        color: Theme.warning
                        font.pixelSize: Theme.fontSizeSmall + 1
                        wrapMode: Text.Wrap
                    }

                    AppButton {
                        compact: true
                        variant: "ghost"
                        text: "OK"
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: page.saveWarningDismissed = true
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: listContainerCol.implicitHeight + 2
                radius: Theme.radiusSm
                color: Theme.surface
                border.width: 1
                border.color: Theme.border
                clip: true

                ColumnLayout {
                    id: listContainerCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 1
                    spacing: 0

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 42
                        color: Theme.navBackground

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 12
                            anchors.rightMargin: 10
                            spacing: Theme.spaceSm

                            AppCheckBox {
                                checked: Controller.failedEntries.count > 0
                                         && Controller.failedEntries.selectedCount === Controller.failedEntries.count
                                enabled: !Controller.running
                                ToolTip.visible: hovered
                                ToolTip.delay: 400
                                ToolTip.text: checked ? "Batal pilih semua baris" : "Pilih semua baris"
                                onToggled: {
                                    if (checked)
                                        Controller.failedEntries.selectAll()
                                    else
                                        Controller.failedEntries.deselectAll()
                                }
                            }

                            Text {
                                text: Controller.failedEntries.selectedCount + " dari " + Controller.failedEntries.count + " dipilih"
                                color: Controller.failedEntries.selectedCount > 0 ? Theme.text : Theme.muted
                                font.pixelSize: Theme.fontSizeSmall
                                font.weight: Font.DemiBold
                            }

                            Item { Layout.fillWidth: true }

                            AppButton {
                                compact: true
                                variant: "ghost"
                                text: "Select All"
                                enabled: !Controller.running
                                         && Controller.failedEntries.selectedCount < Controller.failedEntries.count
                                ToolTip.visible: hovered
                                ToolTip.delay: 400
                                ToolTip.text: "Pilih semua baris"
                                onClicked: Controller.failedEntries.selectAll()
                            }
                            AppButton {
                                compact: true
                                variant: "outline"
                                text: "Buka Logbook Data"
                                enabled: !Controller.running
                                ToolTip.visible: hovered
                                ToolTip.delay: 400
                                ToolTip.text: "Buka di tab Logbook Data untuk memperbaiki baris yang gagal"
                                onClicked: {
                                    if (Controller.prepareEditFailedInDataTab())
                                        page.requestOpenDataTab()
                                }
                            }
                            AppButton {
                                compact: true
                                variant: "outline"
                                text: "Export to CSV"
                                ToolTip.visible: hovered
                                ToolTip.delay: 400
                                ToolTip.text: "Simpan baris yang gagal/belum diupload ke file CSV baru"
                                onClicked: Controller.exportFailedCsv()
                            }

                            Rectangle {
                                width: 1
                                height: 18
                                color: Theme.border
                            }

                            AppButton {
                                compact: true
                                variant: Controller.failedEntries.selectedCount > 0 ? "ghost" : "danger"
                                text: Controller.failedEntries.selectedCount > 0 ? "Clear" : "Remove List"
                                enabled: !Controller.running
                                ToolTip.visible: hovered
                                ToolTip.delay: 400
                                ToolTip.text: Controller.failedEntries.selectedCount > 0
                                              ? "Batal pilih semua baris"
                                              : "Kosongkan daftar ini saja (data di Logbook Data dan file CSV asli tetap aman)"
                                onClicked: {
                                    if (Controller.failedEntries.selectedCount > 0)
                                        Controller.failedEntries.deselectAll()
                                    else
                                        Controller.failedEntries.clear()
                                }
                            }
                        }

                        Rectangle {
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            height: 1
                            color: Theme.border
                        }
                    }

                    ListView {
                        id: failedList
                        Layout.fillWidth: true
                        Layout.preferredHeight: Math.min(contentHeight, 192)
                        clip: true
                        spacing: 0
                        boundsBehavior: Flickable.StopAtBounds
                        model: Controller.failedEntries
                        ScrollBar.vertical: ScrollBar {
                            id: failedScrollBar
                            policy: ScrollBar.AsNeeded
                            interactive: true
                        }

                        HoverHandler {
                            id: failedHover
                        }

                        WheelHandler {
                            target: null
                            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                            onWheel: function(ev) {
                                var dy = ev.pixelDelta.y !== 0 ? ev.pixelDelta.y : ev.angleDelta.y * 0.5
                                page.scrollNested(failedList, dy, "failed")
                            }
                        }

                        delegate: Rectangle {
                            id: failedItem
                            required property int index
                            required property int rowIndex
                            required property string tanggal
                            required property string keterangan
                            required property string status
                            required property string error
                            required property bool selected

                            width: failedList.width
                            implicitHeight: Math.max(48, itemRow.implicitHeight + 14)
                            color: rowMouse.containsMouse ? Theme.surfaceHover : Theme.surface

                            readonly property string badgeText: {
                                switch (failedItem.status) {
                                case "fill_failed": return "Gagal Isi"
                                case "save_failed": return "Gagal Simpan"
                                default: return "Belum Diupload"
                                }
                            }
                            readonly property color badgeColor: {
                                switch (failedItem.status) {
                                case "fill_failed": return Theme.danger
                                case "save_failed": return Theme.warning
                                default: return Theme.muted
                                }
                            }
                            readonly property color badgeBg: {
                                switch (failedItem.status) {
                                case "fill_failed": return Theme.dangerBg
                                case "save_failed": return Theme.warningBg
                                default: return Theme.surfaceHover
                                }
                            }
                            readonly property color accentColor: {
                                switch (failedItem.status) {
                                case "fill_failed": return Theme.danger
                                case "save_failed": return Theme.warningBorder
                                default: return "transparent"
                                }
                            }
                            readonly property color dotColor: {
                                switch (failedItem.status) {
                                case "fill_failed": return Theme.danger
                                case "save_failed": return Theme.warningBorder
                                default: return Theme.placeholder
                                }
                            }
                            readonly property color subtitleColor: {
                                switch (failedItem.status) {
                                case "fill_failed": return Theme.danger
                                case "save_failed": return Theme.warning
                                default: return Theme.muted
                                }
                            }

                            Rectangle {
                                visible: failedItem.accentColor !== "transparent"
                                anchors.left: parent.left
                                anchors.top: parent.top
                                anchors.bottom: parent.bottom
                                width: 3
                                color: failedItem.accentColor
                            }

                            MouseArea {
                                id: rowMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                enabled: !Controller.running
                                cursorShape: Qt.PointingHandCursor
                                onClicked: Controller.failedEntries.setSelected(failedItem.index, !failedItem.selected)
                            }

                            RowLayout {
                                id: itemRow
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.leftMargin: 12
                                anchors.rightMargin: failedScrollBar.visible ? 18 : 12
                                spacing: 10

                                AppCheckBox {
                                    checked: failedItem.selected
                                    enabled: !Controller.running
                                    onToggled: Controller.failedEntries.setSelected(failedItem.index, checked)
                                }

                                Text {
                                    text: "#" + (failedItem.rowIndex + 1)
                                    color: Theme.muted
                                    font.pixelSize: 12
                                    font.weight: Font.Medium
                                    Layout.preferredWidth: 32
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 2

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 6

                                        Text {
                                            visible: failedItem.tanggal !== ""
                                            text: failedItem.tanggal
                                            color: Theme.muted
                                            font.pixelSize: 12
                                        }

                                        Text {
                                            visible: failedItem.tanggal !== ""
                                            text: "·"
                                            color: Theme.borderStrong
                                            font.pixelSize: 12
                                        }

                                        Text {
                                            Layout.fillWidth: true
                                            text: failedItem.keterangan || "(tanpa keterangan)"
                                            color: Theme.text
                                            font.pixelSize: 13
                                            font.weight: Font.DemiBold
                                            elide: Text.ElideRight
                                        }
                                    }

                                    Text {
                                        visible: failedItem.error !== ""
                                        Layout.fillWidth: true
                                        text: failedItem.error
                                        color: failedItem.subtitleColor
                                        font.pixelSize: 11
                                        elide: Text.ElideRight
                                    }
                                }

                                Rectangle {
                                    implicitWidth: badgeRow.implicitWidth + 14
                                    implicitHeight: 22
                                    radius: 11
                                    color: failedItem.badgeBg

                                    RowLayout {
                                        id: badgeRow
                                        anchors.centerIn: parent
                                        spacing: 5

                                        Rectangle {
                                            width: 6
                                            height: 6
                                            radius: 3
                                            color: failedItem.dotColor
                                        }

                                        Text {
                                            text: failedItem.badgeText
                                            color: failedItem.badgeColor
                                            font.pixelSize: 11
                                            font.weight: Font.DemiBold
                                        }
                                    }
                                }
                            }

                            Rectangle {
                                visible: failedItem.index < failedList.count - 1
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.bottom: parent.bottom
                                anchors.leftMargin: 12
                                anchors.rightMargin: 12
                                height: 1
                                color: Theme.border
                            }
                        }
                    }
                }
            }
        }

        Card {
            id: logCard
            title: "Log"
            expanded: true
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 200

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: Theme.radiusSm
                color: Theme.navBackground
                border.width: 1
                border.color: Theme.border
                clip: true

                Flickable {
                    id: logScroll
                    anchors.fill: parent
                    anchors.margins: 1
                    contentWidth: width
                    contentHeight: logArea.implicitHeight
                    interactive: false
                    boundsBehavior: Flickable.StopAtBounds
                    clip: true

                    ScrollBar.vertical: ScrollBar {
                        id: logScrollBar
                        z: 2
                        policy: ScrollBar.AsNeeded
                        interactive: true
                    }

                    HoverHandler {
                        id: logHover
                    }

                    TextArea {
                        id: logArea
                        width: logScroll.width
                        height: Math.max(logScroll.height, implicitHeight)
                        readOnly: true
                        selectByMouse: true
                        text: Controller.logText
                        color: Theme.textSoft
                        font.family: "monospace"
                        font.pixelSize: 12
                        wrapMode: TextEdit.Wrap
                        leftPadding: Theme.spaceMd
                        topPadding: Theme.spaceMd
                        bottomPadding: Theme.spaceMd
                        rightPadding: logScrollBar.visible ? 18 : Theme.spaceMd

                        background: null

                        onTextChanged: {
                            if (Controller.running) {
                                Qt.callLater(function() {
                                    logScroll.contentY =
                                        Math.max(0, logScroll.contentHeight - logScroll.height)
                                })
                            }
                        }
                    }
                }
            }
        }
            }
        }
    }
}
