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
                text: "Load CSV from Config"
                onClicked: {
                    if (Controller.csvPath === "")
                        Controller.chooseLoadCsv()
                    else
                        Controller.loadCsv()
                }
            }
            AppButton {
                text: "Add Row"
                onClicked: Controller.rows.addRow()
            }
            AppButton {
                text: "Delete Last"
                onClicked: Controller.rows.removeLastRow()
            }
            AppButton {
                text: "Save CSV"
                variant: "primary"
                onClicked: Controller.chooseSaveCsv()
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

            ScrollView {
                id: tableScroll
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: Math.max(availableWidth, Theme.tableMinWidth)
                ScrollBar.horizontal.policy: ScrollBar.AsNeeded

                ColumnLayout {
                    width: Math.max(tableScroll.availableWidth, Theme.tableMinWidth)
                    spacing: 0

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.leftMargin: Theme.spaceXs
                        Layout.rightMargin: Theme.spaceXs
                        Layout.topMargin: Theme.spaceXs
                        Layout.bottomMargin: Theme.spaceSm
                        spacing: Theme.columnGap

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
                        Layout.fillWidth: true
                        implicitHeight: 1
                        color: Theme.border
                    }

                    Repeater {
                        model: Controller.rows

                        Rectangle {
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

                            Layout.fillWidth: true
                            implicitHeight: 46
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
                                    currentIndex: Math.max(0, page.tipeValues.indexOf(rowRoot.tipe))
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
                                    currentIndex: Math.max(0, page.beritaValues.indexOf(rowRoot.berita))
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
    }
}
