import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import App 1.0
import "../Theme.js" as Theme
import "."

ColumnLayout {
    id: root

    signal attentionNeeded()

    readonly property var saveDelayValues: [500, 1000, 2000, 3000, 5000]
    readonly property var modeValues: ["human", "experimental"]
    readonly property var modeLabels: ["Human (UI - Stable)", "Experimental (Direct HTTP - Fast)"]
    readonly property var errors: Controller.configErrors
    readonly property string activityError: errors.rowNumber || errors.semester || ""
    readonly property bool hasActivity: activityError === ""
    property bool showAllErrors: false
    property bool choosing: false
    property bool showAdvanced: false

    readonly property var matches: {
        const words = search.text.toLowerCase().split(/\s+/).filter(w => w)
        return Controller.activities.filter(a => {
            const text = (a.nama + " " + a.semester + " " + a.status).toLowerCase()
            return words.every(w => text.includes(w))
        })
    }

    spacing: Theme.spaceLg

    Connections {
        target: Controller
        function onConfigLoaded() { root.showAllErrors = true }
        function onConfigValidationFailed() {
            root.showAllErrors = true
            root.attentionNeeded()
            const field = [usernameField, passwordField, csvPathField].find(f => f.invalid)
            if (field)
                field.forceActiveFocus()
        }
    }

    Card {
        title: "1. Masuk ke portal"
        Layout.fillWidth: true

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceLg
            FieldLabel { text: "Username" }
            AppTextField {
                id: usernameField
                Layout.fillWidth: true
                enabled: !Controller.fetching
                text: Controller.username
                onTextEdited: Controller.username = text
                errorText: root.errors.username || ""
                showError: touched || root.showAllErrors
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
                    errorText: root.errors.password || ""
                    showError: touched || root.showAllErrors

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

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceMd

            AppButton {
                text: Controller.activities.length > 0 ? "Ambil ulang aktivitas" : "Masuk & ambil aktivitas"
                variant: Controller.activities.length > 0 ? "outline" : "primary"
                enabled: !Controller.fetching
                onClicked: {
                    root.choosing = true
                    Controller.fetchActivities()
                }
            }
            Text {
                Layout.fillWidth: true
                visible: text !== ""
                text: Controller.fetching ? "Membaca data dari portal..." : Controller.fetchError
                color: Controller.fetching ? Theme.muted : Theme.danger
                font.pixelSize: Theme.fontSize
                wrapMode: Text.Wrap
            }
        }
    }

    Card {
        title: "2. Pilih aktivitas"
        Layout.fillWidth: true

        RowLayout {
            visible: root.hasActivity && !root.choosing
            Layout.fillWidth: true
            spacing: Theme.spaceMd

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text {
                    Layout.fillWidth: true
                    text: Controller.activityName || ("Aktivitas No " + Controller.rowNumber)
                    color: Theme.text
                    font.pixelSize: Theme.fontSize
                    font.weight: Font.DemiBold
                    wrapMode: Text.Wrap
                }
                Text {
                    text: Controller.semester
                    color: Theme.muted
                    font.pixelSize: Theme.fontSizeSmall
                }
            }
            AppButton {
                visible: Controller.activities.length > 0
                enabled: !Controller.fetching
                text: "Ganti"
                onClicked: root.choosing = true
            }
        }

        Text {
            visible: Controller.activities.length === 0 && (root.choosing || !root.hasActivity)
            Layout.fillWidth: true
            text: "Masuk dulu supaya daftar aktivitasmu muncul di sini."
            color: root.showAllErrors ? Theme.danger : Theme.muted
            font.pixelSize: Theme.fontSize
            wrapMode: Text.Wrap
        }

        ColumnLayout {
            visible: Controller.activities.length > 0 && (root.choosing || !root.hasActivity)
            Layout.fillWidth: true
            spacing: Theme.spaceSm

            AppTextField {
                id: search
                Layout.fillWidth: true
                placeholderText: "Cari nama kegiatan atau semester"
            }
            Text {
                visible: root.matches.length === 0
                text: "Tidak ada aktivitas yang cocok dengan pencarian ini."
                color: Theme.muted
                font.pixelSize: Theme.fontSize
            }

            Repeater {
                model: root.matches

                Button {
                    id: item
                    required property var modelData
                    Layout.fillWidth: true
                    enabled: !Controller.fetching
                    padding: Theme.spaceMd
                    Accessible.name: modelData.nama + ", " + modelData.semester + ", " + modelData.status
                    onClicked: {
                        root.choosing = false
                        search.clear()
                        Controller.selectActivity(modelData.no, modelData.semester, modelData.nama)
                    }

                    contentItem: RowLayout {
                        spacing: Theme.spaceMd
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            Text {
                                Layout.fillWidth: true
                                text: item.modelData.nama
                                color: Theme.text
                                font.pixelSize: Theme.fontSize
                                font.weight: Font.DemiBold
                                wrapMode: Text.Wrap
                            }
                            Text {
                                Layout.fillWidth: true
                                text: "No " + item.modelData.no + " · " + item.modelData.semester + " · " + item.modelData.waktu
                                color: Theme.muted
                                font.pixelSize: Theme.fontSizeSmall
                                wrapMode: Text.Wrap
                            }
                        }
                        Text {
                            text: item.modelData.status
                            color: text.startsWith("Ditolak") ? Theme.danger
                                   : text.startsWith("Disetujui") ? Theme.success : Theme.warning
                            font.pixelSize: Theme.fontSizeSmall
                            font.weight: Font.DemiBold
                        }
                    }
                    background: Rectangle {
                        radius: Theme.radiusSm
                        color: item.hovered ? Theme.surfaceHover : Theme.surface
                        border.width: 1
                        border.color: item.activeFocus ? Theme.accent : Theme.border
                    }
                }
            }
        }

        ColumnLayout {
            visible: root.hasActivity && !root.choosing
            Layout.fillWidth: true
            spacing: Theme.spaceSm

            Text {
                text: "Dosen Penggerak"
                color: Theme.text
                font.pixelSize: Theme.fontSize
            }
            Text {
                Layout.fillWidth: true
                text: "Form portal mewajibkan minimal satu dosen di setiap entri logbook. Kalau hanya ada satu, dosen itu dicentang otomatis."
                color: Theme.muted
                font.pixelSize: Theme.fontSizeSmall
                wrapMode: Text.Wrap
            }
            Text {
                visible: Controller.dosenOptions.length === 0
                Layout.fillWidth: true
                text: Controller.fetching ? "Mengambil daftar dosen..."
                      : Controller.dosen || "Belum dipilih. Masuk ke portal, lalu pilih aktivitas untuk melihat daftarnya."
                color: Theme.muted
                font.pixelSize: Theme.fontSize
                wrapMode: Text.Wrap
            }
            Repeater {
                model: Controller.dosenOptions

                AppCheckBox {
                    required property string modelData
                    text: modelData
                    checked: Controller.selectedDosen.includes(modelData)
                    onToggled: Controller.toggleDosen(modelData, checked)
                }
            }
        }
    }

    Card {
        title: "3. Pilih logbook (CSV/XLSX) dan folder bukti"
        Layout.fillWidth: true

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceLg
            AppTextField {
                id: csvPathField
                Layout.fillWidth: true
                text: Controller.csvPath
                onTextEdited: Controller.csvPath = text
                errorText: root.errors.csvPath || ""
                showError: touched || root.showAllErrors
            }
            AppButton {
                text: "Browse"
                onClicked: Controller.chooseCsvFile()
            }
            AppButton {
                text: "Buka folder data"
                onClicked: Controller.openData(".")
            }
        }
        FieldError { field: csvPathField }

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceLg
            AppTextField {
                Layout.fillWidth: true
                placeholderText: "Folder bukti (default: files/)"
                text: Controller.proofFolder
                onTextEdited: Controller.proofFolder = text
            }
            AppButton {
                text: "Pilih folder bukti"
                onClicked: Controller.chooseProofFolder()
            }
        }

        AppButton {
            compact: true
            variant: "ghost"
            text: root.showAdvanced ? "Tutup pengaturan lanjutan ▴" : "Pengaturan lanjutan ▾"
            onClicked: root.showAdvanced = !root.showAdvanced
        }

        ColumnLayout {
            visible: root.showAdvanced
            Layout.fillWidth: true
            spacing: Theme.spaceMd

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceLg
                FieldLabel {
                    text: "Mode"
                    info: "Human: mengisi form lewat browser (stabil, default).\n"
                          + "Experimental: mengirim HTTP POST langsung (jauh lebih cepat, "
                          + "tetapi berisiko kena rate limit atau gagal bila form portal berubah)."
                }
                AppComboBox {
                    Layout.fillWidth: true
                    indicatorLeft: true
                    model: root.modeLabels
                    currentIndex: Math.max(0, root.modeValues.indexOf(Controller.mode))
                    onActivated: Controller.mode = root.modeValues[currentIndex]
                }
            }

            Rectangle {
                visible: Controller.mode === "experimental"
                Layout.fillWidth: true
                implicitHeight: expWarnText.implicitHeight + Theme.spaceSm * 2
                radius: Theme.radiusSm
                color: Theme.warningBg
                border.width: 1
                border.color: Theme.warningBorder

                Text {
                    id: expWarnText
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.margins: Theme.spaceSm
                    text: "⚠ Experimental Mode mengirim HTTP POST langsung ke portal. Lebih cepat untuk ratusan baris, namun berisiko terkena rate limit bila jeda terlalu kecil atau gagal jika struktur form portal berubah."
                    color: Theme.warning
                    font.pixelSize: Theme.fontSizeSmall
                    wrapMode: Text.Wrap
                }
            }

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
                visible: Controller.mode !== "experimental"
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
                    model: root.saveDelayValues.map(ms => ms / 1000)
                    currentIndex: Math.max(0, root.saveDelayValues.indexOf(Controller.saveDelay))
                    onActivated: Controller.saveDelay = root.saveDelayValues[currentIndex]
                }
            }

            RowLayout {
                visible: Controller.mode === "experimental"
                Layout.fillWidth: true
                spacing: Theme.spaceLg
                FieldLabel {
                    text: "Request Delay (ms)"
                    info: "Rentang jeda acak antar request POST di Experimental Mode.\n"
                          + "Nilai diambil dari distribusi normal (Gaussian) dengan μ = (Min + Max) / 2 "
                          + "dan σ = (Max - Min) / 4, lalu dibatasi di [Min, Max].\n"
                          + "Isi Min dan Max sama jika ingin jeda tetap."
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceSm

                    AppSpinBox {
                        Layout.fillWidth: true
                        from: 0
                        to: 10000
                        stepSize: 50
                        editable: true
                        value: Controller.requestDelayMinMs
                        onValueModified: {
                            Controller.requestDelayMinMs = value
                            if (value > Controller.requestDelayMaxMs) {
                                Controller.requestDelayMaxMs = value
                            }
                        }
                    }

                    Text {
                        text: "-"
                        color: Theme.muted
                        font.pixelSize: Theme.fontSize
                    }

                    AppSpinBox {
                        Layout.fillWidth: true
                        from: 0
                        to: 10000
                        stepSize: 50
                        editable: true
                        value: Controller.requestDelayMaxMs
                        onValueModified: {
                            Controller.requestDelayMaxMs = value
                            if (value < Controller.requestDelayMinMs) {
                                Controller.requestDelayMinMs = value
                            }
                        }
                    }

                    Text {
                        text: "ms"
                        color: Theme.muted
                        font.pixelSize: Theme.fontSizeSmall
                    }
                }
            }

            RowLayout {
                visible: Controller.mode === "experimental"
                Layout.fillWidth: true
                spacing: Theme.spaceLg

                Item {
                    Layout.preferredWidth: Theme.labelWidth
                }

                Text {
                    Layout.fillWidth: true
                    color: Theme.muted
                    font.pixelSize: Theme.fontSizeSmall
                    wrapMode: Text.Wrap
                    text: {
                        var lo = Math.min(Controller.requestDelayMinMs, Controller.requestDelayMaxMs)
                        var hi = Math.max(Controller.requestDelayMinMs, Controller.requestDelayMaxMs)
                        if (lo === hi) {
                            return lo === 0 ? "Tanpa jeda antar request." : "Jeda tetap: " + lo + " ms."
                        }
                        var mean = Math.round((lo + hi) / 2)
                        var sigma = Math.round((hi - lo) / 4)
                        return "Distribusi normal: μ = " + mean + " ms, σ = " + sigma + " ms (rentang " + lo + "-" + hi + " ms)."
                    }
                }
            }
        }
    }
}
