import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../Theme.js" as Theme
import App 1.0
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
                title: "Siapkan data"
                Layout.fillWidth: true

                Repeater {
                    model: [
                        "Kamu butuh dua hal: satu CSV berisi kegiatanmu, dan file bukti untuk setiap kegiatan.",
                        "1. Buka <a href='data.csv'>data.csv</a>. Satu baris adalah satu entri logbook. Isinya masih contoh, jadi ganti dengan kegiatanmu lalu simpan.",
                        "2. Buka <a href='files'>files/</a> dan taruh foto, tangkapan layar atau PDF buktimu di sana (PNG, JPG atau PDF, maksimal 10 MB). Folder files/ di sebelah CSV-mu juga bisa dipakai.",
                        "3. Di kolom file, tulis nama bukti untuk baris itu. Contoh: foto rapat.jpg di folder files/ ditulis files/rapat.jpg."
                    ]
                    TutorialText {}
                }

                GridLayout {
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: Theme.spaceXl
                    rowSpacing: Theme.spaceXs

                    Repeater {
                        model: [
                            "tanggal", "Hari/bulan/tahun, misalnya 02/09/2026",
                            "mulai, selesai", "Jam kegiatan, misalnya 08:00 dan 16:00",
                            "keterangan", "Apa yang kamu kerjakan",
                            "file", "Bukti untuk baris ini, misalnya files/rapat.jpg",
                            "tipe", "offline, online atau hybrid",
                            "lokasi", "Tempat kegiatan, misalnya Kantor Bogor",
                            "berita", "kegiatan, ujian atau bimbingan"
                        ]

                        Text {
                            required property int index
                            required property string modelData
                            Layout.fillWidth: index % 2 === 1
                            text: modelData
                            color: index % 2 ? Theme.textSoft : Theme.text
                            font.pixelSize: Theme.fontSize
                            font.weight: index % 2 ? Font.Normal : Font.DemiBold
                            wrapMode: Text.Wrap
                        }
                    }
                }

                RowLayout {
                    spacing: Theme.spaceMd
                    AppButton {
                        text: "Buka data.csv"
                        variant: "primary"
                        onClicked: Controller.openData("data.csv")
                    }
                    AppButton {
                        text: "Buka folder files/"
                        onClicked: Controller.openData("files")
                    }
                }

                Repeater {
                    model: [
                        "Baris contoh tidak akan dikirim ke portal. Memperbarui aplikasi tidak mengubah CSV dan file buktimu.",
                        "Kalau Excel menampilkan semua isi dalam satu kolom, pilih kolom A, buka Data > Text to Columns > Delimited, lalu centang Semicolon."
                    ]
                    TutorialText {}
                }
            }

            Card {
                title: "Cara pakai"
                Layout.fillWidth: true

                Repeater {
                    model: [
                        "1. Di tab Isi Logbook, masukkan username dan password portal, lalu klik Masuk & ambil aktivitas.",
                        "2. Cari aktivitas dengan nama kegiatannya, klik, lalu centang Dosen Penggerak.",
                        "3. Pilih CSV. Yang terpilih sejak awal adalah <a href='data.csv'>data.csv</a>. Untuk percobaan pertama, pakai CSV berisi satu atau dua baris saja.",
                        "4. Klik Start, lalu cek hasilnya di portal sebelum mengirim sisanya."
                    ]

                    TutorialText {}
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
