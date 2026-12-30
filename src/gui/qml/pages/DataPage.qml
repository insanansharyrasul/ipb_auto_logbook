import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import App 1.0
import "../Theme.js" as Theme
import "../components"

Item {
    id: page

    readonly property var tipeValues: ["offline", "online", "hybrid"]
    readonly property var beritaValues: ["kegiatan", "ujian", "bimbingan"]

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.pageMargin
        spacing: Theme.spaceLg

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceSm

            AppButton {
                text: "Buka CSV/XLSX"
                onClicked: Controller.chooseCsvFile()
            }
            AppButton {
                text: "Simpan CSV"
                variant: "primary"
                onClicked: Controller.chooseSaveCsv()
            }
            Text {
                Layout.maximumWidth: 260
                text: Controller.loadedCsvName
                color: Theme.muted
                font.pixelSize: Theme.fontSize
                elide: Text.ElideMiddle
            }
            Rectangle {
                visible: Controller.hasUnsavedChanges
                implicitWidth: unsavedLabel.implicitWidth + Theme.spaceMd * 2
                implicitHeight: 28
                radius: 14
                color: "#FEF3C7"
                border.width: 1
                border.color: "#F59E0B"

                Text {
                    id: unsavedLabel
                    anchors.centerIn: parent
                    text: "• Belum disimpan"
                    color: "#B45309"
                    font.pixelSize: Theme.fontSizeSmall
                    font.weight: Font.DemiBold
                }
            }
            Item { Layout.fillWidth: true }
        }

        Rectangle {
            id: dataBanner
            visible: Controller.dataMessage !== ""
            Layout.fillWidth: true
            implicitHeight: bannerRow.implicitHeight + Theme.spaceMd * 2
            radius: Theme.radiusSm
            border.width: 1
            color: {
                switch (Controller.dataMessageKind) {
                case "success": return Theme.successBg
                case "warning": return Theme.warningBg
                case "error": return Theme.dangerBg
                default: return Theme.surface
                }
            }
            border.color: {
                switch (Controller.dataMessageKind) {
                case "success": return Theme.success
                case "warning": return Theme.warningBorder
                case "error": return Theme.danger
                default: return Theme.border
                }
            }

            readonly property color textColor: {
                switch (Controller.dataMessageKind) {
                case "success": return Theme.success
                case "warning": return Theme.warning
                case "error": return Theme.danger
                default: return Theme.text
                }
            }

            RowLayout {
                id: bannerRow
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.margins: Theme.spaceMd
                spacing: Theme.spaceSm

                Text {
                    Layout.fillWidth: true
                    text: Controller.dataMessage
                    color: dataBanner.textColor
                    font.pixelSize: Theme.fontSizeSmall
                    wrapMode: Text.Wrap
                }

                AppButton {
                    compact: true
                    text: "×"
                    Layout.preferredWidth: 28
                    onClicked: Controller.clearDataMessage()
                }
            }
        }

        Card {
            title: "Logbook Rows"
            expanded: true
            Layout.fillWidth: true
            Layout.fillHeight: true

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceXs

                readonly property bool any: Controller.rows.selectedCount > 0
                id: actions

                AppButton {
                    compact: true
                    text: "+ Tambah baris"
                    ToolTip.visible: hovered
                    ToolTip.delay: 400
                    ToolTip.text: "Tambah baris di bawah baris yang dipilih, atau di akhir tabel"
                    onClicked: rowList.positionViewAtIndex(Controller.rows.addRow(), ListView.Contain)
                }
                AppButton {
                    compact: true
                    text: "Duplikat"
                    enabled: actions.any
                    ToolTip.visible: hovered
                    ToolTip.delay: 400
                    ToolTip.text: "Salin baris yang dipilih."
                    onClicked: Controller.rows.duplicateSelected()
                }
                AppButton {
                    compact: true
                    text: "↑ Naik"
                    enabled: actions.any
                    onClicked: Controller.rows.moveSelected(-1)
                }
                AppButton {
                    compact: true
                    text: "↓ Turun"
                    enabled: actions.any
                    onClicked: Controller.rows.moveSelected(1)
                }
                AppButton {
                    compact: true
                    text: "Urutkan tanggal"
                    enabled: Controller.rows.count > 1
                    onClicked: Controller.rows.sortByDate()
                }
                AppButton {
                    compact: true
                    text: "Urungkan"
                    enabled: Controller.rows.canUndo
                    ToolTip.visible: hovered
                    ToolTip.delay: 400
                    ToolTip.text: "Batalkan perubahan terakhir di tabel"
                    onClicked: Controller.rows.undo()
                }

                Item { Layout.fillWidth: true }

                Text {
                    text: actions.any ? Controller.rows.selectedCount + " dipilih" : Controller.rows.count + " baris"
                    color: Theme.muted
                    font.pixelSize: Theme.fontSizeSmall
                    rightPadding: Theme.spaceSm
                }
                AppButton {
                    compact: true
                    text: "Hapus"
                    variant: actions.any ? "danger" : "outline"
                    enabled: actions.any
                    onClicked: Controller.rows.removeSelected()
                }
                AppButton {
                    compact: true
                    text: "Hapus semua"
                    enabled: Controller.rows.count > 0
                    onClicked: Controller.clearRows()
                }
            }

            ListView {
                id: rowList
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: Controller.rows
                reuseItems: true
                cacheBuffer: 46 * 4
                boundsBehavior: Flickable.StopAtBounds
                flickableDirection: Flickable.HorizontalAndVerticalFlick
                contentWidth: Math.max(width, Theme.tableMinWidth)
                ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AsNeeded }
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                header: Rectangle {
                    width: rowList.contentWidth
                    height: headerRow.implicitHeight + Theme.spaceXs + Theme.spaceSm + 1
                    color: Theme.surface

                    RowLayout {
                        id: headerRow
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        anchors.leftMargin: Theme.spaceXs
                        anchors.rightMargin: Theme.spaceXs
                        anchors.topMargin: Theme.spaceXs
                        spacing: Theme.columnGap

                        AppCheckBox {
                            checked: Controller.rows.count > 0 && Controller.rows.selectedCount === Controller.rows.count
                            Accessible.name: "Pilih semua baris"
                            onToggled: Controller.rows.selectAll(checked)
                        }
                        Text {
                            Layout.preferredWidth: Theme.numberWidth
                            text: "No"
                            color: Theme.muted
                            font.pixelSize: Theme.fontSizeSmall
                            font.weight: Font.DemiBold
                        }

                        Repeater {
                            model: ["Tanggal", "Mulai", "Selesai", "Keterangan", "File", "Tipe", "Lokasi", "Berita", "Dosen Tambahan"]

                            Text {
                                required property int index
                                required property string modelData
                                Layout.preferredWidth: Theme.columnWidths[index]
                                text: modelData
                                color: Theme.muted
                                font.pixelSize: Theme.fontSizeSmall
                                font.weight: Font.DemiBold
                                elide: Text.ElideRight
                            }
                        }

                        Item { Layout.fillWidth: true }
                    }

                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        height: 1
                        color: Theme.border
                    }
                }

                delegate: Rectangle {
                    id: rowRoot
                    required property int index
                    required property string tanggal
                    required property string mulai
                    required property string selesai
                    required property string keterangan
                    required property string file
                    required property string tipe
                    required property string lokasi
                    required property string berita
                    required property string dosen
                    required property string uploadStatus
                    required property string uploadError
                    required property bool selected
                    required property string number

                    width: rowList.contentWidth
                    height: 46
                    color: {
                        if (rowHover.hovered)
                            return Theme.surfaceHover
                        switch (rowRoot.uploadStatus) {
                        case "fill_failed": return Theme.dangerBg
                        case "save_failed": return Theme.warningBg
                        case "succeeded": return Theme.successBg
                        default: return "transparent"
                        }
                    }

                    HoverHandler { id: rowHover }

                    ToolTip.visible: rowHover.hovered && rowRoot.uploadError !== ""
                    ToolTip.text: rowRoot.uploadError
                    ToolTip.delay: 250

                    Rectangle {
                        visible: rowRoot.uploadStatus !== ""
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        anchors.topMargin: 4
                        anchors.bottomMargin: 4
                        width: 4
                        radius: 2
                        color: {
                            switch (rowRoot.uploadStatus) {
                            case "fill_failed": return Theme.danger
                            case "save_failed": return Theme.warningBorder
                            case "succeeded": return Theme.success
                            default: return Theme.muted
                            }
                        }
                    }

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.spaceXs
                        anchors.rightMargin: Theme.spaceXs
                        spacing: Theme.columnGap

                        AppCheckBox {
                            Layout.leftMargin: Theme.spaceXs
                            Layout.rightMargin: -Theme.spaceXs
                            checked: rowRoot.selected
                            Accessible.name: "Pilih baris " + rowRoot.number
                            onToggled: Controller.rows.setSelected(rowRoot.index, checked)
                        }
                        Text {
                            Layout.preferredWidth: Theme.numberWidth
                            text: rowRoot.number
                            color: Theme.muted
                            font.pixelSize: Theme.fontSizeSmall
                            font.weight: Font.DemiBold
                        }

                        AppTextField {
                            compact: true
                            Layout.preferredWidth: Theme.columnWidths[0]
                            text: rowRoot.tanggal
                            onTextEdited: Controller.rows.setField(rowRoot.index, "tanggal", text)
                        }

                        AppTextField {
                            compact: true
                            Layout.preferredWidth: Theme.columnWidths[1]
                            text: rowRoot.mulai
                            onTextEdited: Controller.rows.setField(rowRoot.index, "mulai", text)
                        }

                        AppTextField {
                            compact: true
                            Layout.preferredWidth: Theme.columnWidths[2]
                            text: rowRoot.selesai
                            onTextEdited: Controller.rows.setField(rowRoot.index, "selesai", text)
                        }

                        AppTextField {
                            compact: true
                            Layout.preferredWidth: Theme.columnWidths[3]
                            text: rowRoot.keterangan
                            onTextEdited: Controller.rows.setField(rowRoot.index, "keterangan", text)
                        }

                        RowLayout {
                            Layout.preferredWidth: Theme.columnWidths[4]
                            Layout.fillWidth: false
                            spacing: Theme.spaceXs

                            AppTextField {
                                compact: true
                                Layout.fillWidth: true
                                text: rowRoot.file
                                onTextEdited: Controller.rows.setField(rowRoot.index, "file", text)
                            }
                            AppButton {
                                compact: true
                                text: "…"
                                Layout.preferredWidth: 32
                                onClicked: Controller.chooseRowFile(rowRoot.index)
                            }
                        }

                        AppComboBox {
                            compact: true
                            Layout.preferredWidth: Theme.columnWidths[5]
                            model: page.tipeValues
                            currentIndex: page.tipeValues.indexOf(rowRoot.tipe)
                            onActivated: Controller.rows.setField(rowRoot.index, "tipe", currentText)
                        }

                        AppTextField {
                            compact: true
                            Layout.preferredWidth: Theme.columnWidths[6]
                            text: rowRoot.lokasi
                            onTextEdited: Controller.rows.setField(rowRoot.index, "lokasi", text)
                        }

                        AppComboBox {
                            compact: true
                            Layout.preferredWidth: Theme.columnWidths[7]
                            model: page.beritaValues
                            currentIndex: page.beritaValues.indexOf(rowRoot.berita)
                            onActivated: Controller.rows.setField(rowRoot.index, "berita", currentText)
                        }

                        AppTextField {
                            compact: true
                            Layout.preferredWidth: Theme.columnWidths[8]
                            text: rowRoot.dosen
                            placeholderText: "opsional"
                            onTextEdited: Controller.rows.setField(rowRoot.index, "dosen", text)
                        }

                        Item { Layout.fillWidth: true }
                    }
                }
            }
        }
    }
}
