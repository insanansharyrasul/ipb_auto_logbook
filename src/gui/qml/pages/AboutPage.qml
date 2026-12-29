import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../Theme.js" as Theme
import "../components"

Item {
    id: page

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

            Text {
                Layout.fillWidth: true
                text: "IPB Auto Logbook"
                color: Theme.text
                font.pixelSize: Theme.fontSizeHero
                font.weight: Font.Bold
            }

            Text {
                Layout.fillWidth: true
                text: "Automated logbook filler for IPB University Student Portal · v" + Qt.application.version
                color: Theme.muted
                font.pixelSize: Theme.fontSize
            }

            Card {
                title: "Cara pakai"
                Layout.fillWidth: true

                Repeater {
                    model: [
                        "1. Siapkan CSV dengan kolom tanggal, mulai, selesai, keterangan, file, tipe, lokasi, berita. Contohnya data.csv: klik Buka folder data di tab Isi Logbook.",
                        "2. Taruh file bukti (PNG, JPG atau PDF, maksimal 10 MB) di folder files/ yang ada di folder data itu, lalu tulis namanya di kolom file, misalnya files/bukti-01.png. Folder files/ di sebelah CSV-mu juga bisa dipakai.",
                        "3. Di tab Isi Logbook, masukkan username dan password portal, lalu klik Masuk & ambil aktivitas.",
                        "4. Cari aktivitas dengan nama kegiatannya, klik, lalu centang Dosen Penggerak.",
                        "5. Pilih CSV. Untuk percobaan pertama, pakai CSV berisi satu atau dua baris saja.",
                        "6. Klik Start, lalu cek hasilnya di portal sebelum mengirim sisanya."
                    ]

                    Text {
                        required property string modelData
                        Layout.fillWidth: true
                        text: modelData
                        color: Theme.textSoft
                        font.pixelSize: Theme.fontSize
                        wrapMode: Text.Wrap
                    }
                }
            }

            Card {
                title: "Kalau ada masalah"
                Layout.fillWidth: true

                Repeater {
                    model: [
                        ["Aktivitas tidak muncul", "Pastikan aktivitas ada di portal: Kemahasiswaan → Aktivitas. Setelah itu, ambil ulang daftarnya."],
                        ["Baris bermasalah", "Alasannya tertulis di Log. Perbaiki CSV, simpan, lalu klik Start lagi."],
                        ["Gagal Simpan", "Cek portal dulu. Entri mungkin sudah masuk, dan mengirim ulang bisa membuat duplikat."],
                        ["Pengiriman lambat", "Buka Pengaturan lanjutan dan pilih mode Experimental."]
                    ]

                    ColumnLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 2

                        Text {
                            text: modelData[0]
                            color: Theme.text
                            font.pixelSize: Theme.fontSize
                            font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.fillWidth: true
                            text: modelData[1]
                            color: Theme.textSoft
                            font.pixelSize: Theme.fontSize
                            wrapMode: Text.Wrap
                        }
                    }
                }
            }

            Card {
                title: "Project Founder"
                Layout.fillWidth: true

                Text {
                    Layout.fillWidth: true
                    text: "Insan Anshary Rasul (https://github.com/insanansharyrasul)"
                    color: Theme.textSoft
                    font.pixelSize: Theme.fontSize
                }
            }

            Card {
                title: "Contributors"
                Layout.fillWidth: true

                Repeater {
                    model: ["Aghnat Hasya Sayyidina (https://github.com/AghnatHs)", "Rafif Farras (https://github.com/Raphcel)", "Raihan Putra Kirana (https://github.com/raihanpka)", "Walid Nadirul Ahnaf (https://github.com/walidan-nadilaw)", "Naufal Akmal Rizqulloh (https://github.com/naufalarizq)", "Aldi Pramudya (https://github.com/stezd)", "Berton Adiwidya Wibowo (https://github.com/badiwidya)"]

                    Text {
                        required property string modelData
                        Layout.fillWidth: true
                        text: modelData
                        color: Theme.textSoft
                        font.pixelSize: Theme.fontSize
                    }
                }
            }

            Card {
                title: "Project"
                Layout.fillWidth: true

                Text {
                    Layout.fillWidth: true
                    text: "Repository: https://github.com/insanansharyrasul/ipb_auto_logbook"
                    color: Theme.textSoft
                    font.pixelSize: Theme.fontSize
                }

                Text {
                    Layout.fillWidth: true
                    text: "License: GNU General Public License v3.0"
                    color: Theme.textSoft
                    font.pixelSize: Theme.fontSize
                }
            }

            Item {
                Layout.fillHeight: true
            }
        }
    }
}
