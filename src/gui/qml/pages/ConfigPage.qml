import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import App 1.0
import "../Theme.js" as Theme
import "../components"

Item {
    id: page

    signal requestOpenConfigTab()

    readonly property var saveDelayValues: [500, 1000, 2000, 3000, 5000]

    readonly property var errors: Controller.configErrors
    property bool showAllErrors: false

    Connections {
        target: Controller
        function onConfigLoaded() { page.showAllErrors = true }
        function onConfigValidationFailed() {
            page.showAllErrors = true
            page.requestOpenConfigTab()
            Qt.callLater(page.focusFirstInvalidField)
        }
    }

    function focusFirstInvalidField() {
        const fields = [usernameField, passwordField, rowNumberField, semesterField, csvPathField]
        const field = fields.find(f => f.invalid)
        if (!field)
            return

        field.forceActiveFocus()
        const view = scroll.contentItem
        const y = field.mapToItem(view.contentItem, 0, 0).y
        const bottom = y + field.height + Theme.pageMargin
        if (y < view.contentY)
            view.contentY = Math.max(0, y - Theme.pageMargin)
        else if (bottom > view.contentY + view.height)
            view.contentY = bottom - view.height
    }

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
                        id: usernameField
                        Layout.fillWidth: true
                        text: Controller.username
                        onTextEdited: Controller.username = text
                        errorText: page.errors.username || ""
                        showError: touched || page.showAllErrors
                    }
                }
                FieldError { field: usernameField }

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
                        errorText: page.errors.password || ""
                        showError: touched || page.showAllErrors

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
                FieldError { field: passwordField }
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
                        id: rowNumberField
                        Layout.fillWidth: true
                        text: Controller.rowNumber
                        onTextEdited: Controller.rowNumber = text
                        errorText: page.errors.rowNumber || ""
                        showError: touched || page.showAllErrors
                    }
                }
                FieldError { field: rowNumberField }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceLg
                    FieldLabel {
                        text: "Semester"
                        info: "Tahun & semester sesuai kolom 'Tahun Semester'.\n"
                              + "Contoh: '2026/2027 Semester Genap'."
                    }
                    AppTextField {
                        id: semesterField
                        Layout.fillWidth: true
                        placeholderText: "Contoh: 2026/2027 Semester Genap"
                        text: Controller.semester
                        onTextEdited: Controller.semester = text
                        errorText: page.errors.semester || ""
                        showError: touched || page.showAllErrors
                    }
                }
                FieldError { field: semesterField }
            }

            Card {
                title: "Data Source"
                Layout.fillWidth: true

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceLg
                    FieldLabel { text: "CSV File" }
                    AppTextField {
                        id: csvPathField
                        Layout.fillWidth: true
                        text: Controller.csvPath
                        onTextEdited: Controller.csvPath = text
                        errorText: page.errors.csvPath || ""
                        showError: touched || page.showAllErrors
                    }
                    AppButton {
                        text: "Browse"
                        onClicked: Controller.chooseCsvFile()
                    }
                }
                FieldError { field: csvPathField }
            }

            Card {
                title: "Options"
                Layout.fillWidth: true

                AppCheckBox {
                    text: "Skip baris yang sudah ada di portal (auto-resume)"
                    checked: Controller.skipExisting
                    onToggled: Controller.skipExisting = checked
                }

                AppCheckBox {
                    text: "Headless (no browser window)"
                    checked: Controller.headless
                    onToggled: Controller.headless = checked
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceLg
                    FieldLabel {
                        text: "Save Delay (s)"
                        info: "Jeda setelah setiap Simpan dan saat navigasi awal.\n"
                              + "Pengisian form tidak diberi jeda."
                    }
                    AppComboBox {
                        Layout.fillWidth: true
                        indicatorLeft: true
                        model: page.saveDelayValues.map(ms => ms / 1000)
                        currentIndex: Math.max(0, page.saveDelayValues.indexOf(Controller.saveDelay))
                        onActivated: Controller.saveDelay = page.saveDelayValues[currentIndex]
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
