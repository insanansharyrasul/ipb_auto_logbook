import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import App 1.0
import "../Theme.js" as Theme
import "../components"

Item {
    id: page

    readonly property var slowMoValues: [50, 100, 150, 200, 250, 300, 350, 400, 450, 500]

    ScrollView {
        id: scroll
        anchors.fill: parent
        contentWidth: availableWidth
        leftPadding: Theme.pageMargin
        rightPadding: Theme.pageMargin
        topPadding: Theme.pageMargin
        bottomPadding: Theme.pageMargin
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        clip: true

        ColumnLayout {
            width: scroll.availableWidth
            spacing: Theme.spaceLg

            Card {
                title: "Account"
                Layout.fillWidth: true

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceLg
                    FieldLabel { text: "Username" }
                    AppTextField {
                        Layout.fillWidth: true
                        text: Controller.username
                        onTextEdited: Controller.username = text
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceLg
                    FieldLabel { text: "Password" }
                    AppTextField {
                        id: passwordField
                        property bool showPassword: false
                        Layout.fillWidth: true
                        echoMode: showPassword ? TextInput.Normal : TextInput.Password
                        rightPadding: 40
                        text: Controller.password
                        onTextEdited: Controller.password = text

                        MouseArea {
                            id: eyeToggle
                            anchors.right: parent.right
                            anchors.rightMargin: Theme.spaceXs
                            anchors.verticalCenter: parent.verticalCenter
                            width: 30
                            height: 30
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: passwordField.showPassword = !passwordField.showPassword

                            Rectangle {
                                anchors.fill: parent
                                radius: Theme.radiusXs
                                color: eyeToggle.containsMouse ? Theme.surfaceHover : "transparent"
                            }

                            Image {
                                anchors.centerIn: parent
                                source: passwordField.showPassword ? "../icons/eye-off.svg" : "../icons/eye.svg"
                                sourceSize.width: 18
                                sourceSize.height: 18
                                opacity: eyeToggle.containsMouse ? 1.0 : 0.75
                            }

                            ToolTip.visible: eyeToggle.containsMouse
                            ToolTip.text: passwordField.showPassword ? "Hide password" : "Show password"
                            ToolTip.delay: 400
                        }
                    }
                }
            }

            Card {
                title: "Logbook"
                Layout.fillWidth: true

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceLg
                    FieldLabel {
                        text: "Dosen"
                        info: "Nama Dosen Penggerak dari Student Portal.\n"
                              + "Kemahasiswaan → Aktivitas → Log (ikon list) → Tambah.\n"
                              + "Contoh: 'Jeffrey Einstein, S.Komp., Ph.D.'.\n"
                              + "Lebih dari satu dosen: pisahkan dengan titik koma (;)."
                    }
                    AppTextField {
                        Layout.fillWidth: true
                        text: Controller.dosen
                        onTextEdited: Controller.dosen = text
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceLg
                    FieldLabel {
                        text: "Row Number"
                        info: "Angka di kolom 'No' pada halaman Kemahasiswaan → Aktivitas."
                    }
                    AppTextField {
                        Layout.fillWidth: true
                        text: Controller.rowNumber
                        onTextEdited: Controller.rowNumber = text
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceLg
                    FieldLabel {
                        text: "Semester"
                        info: "Tahun & semester sesuai kolom 'Tahun Semester'.\n"
                              + "Contoh: '2026/2027 Semester Genap'."
                    }
                    AppTextField {
                        Layout.fillWidth: true
                        text: Controller.semester
                        onTextEdited: Controller.semester = text
                    }
                }
            }

            Card {
                title: "Data Source"
                Layout.fillWidth: true

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceLg
                    FieldLabel { text: "CSV File" }
                    AppTextField {
                        Layout.fillWidth: true
                        text: Controller.csvPath
                        onTextEdited: Controller.csvPath = text
                    }
                    AppButton {
                        text: "Browse"
                        onClicked: Controller.chooseCsvFile()
                    }
                }
            }

            Card {
                title: "Options"
                Layout.fillWidth: true

                AppCheckBox {
                    text: "Headless (no browser window)"
                    checked: Controller.headless
                    onToggled: Controller.headless = checked
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceLg
                    FieldLabel { text: "Slow Mo (ms)" }
                    AppComboBox {
                        Layout.fillWidth: true
                        indicatorLeft: true
                        model: page.slowMoValues
                        currentIndex: Math.max(0, page.slowMoValues.indexOf(Controller.slowMo))
                        onActivated: Controller.slowMo = page.slowMoValues[currentIndex]
                    }
                }
            }

            Item { Layout.preferredHeight: Theme.spaceXs }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                AppButton {
                    text: "Save Config"
                    variant: "primary"
                    onClicked: Controller.chooseSaveConfig()
                }
                AppButton {
                    text: "Load Config"
                    onClicked: Controller.chooseLoadConfig()
                }
                Item { Layout.fillWidth: true }
            }

            Item { Layout.fillHeight: true }
        }
    }
}
