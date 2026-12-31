---
title: Aplikasi desktop
description: Pasang aplikasi, pilih aktivitas, dan kirim logbook dari CSV.
---

## Pasang

Unduh file untuk sistemmu dari [halaman utama](../../#unduh). Aplikasi memakai Microsoft Edge atau Google Chrome yang sudah terpasang.

### Peringatan Windows

Installer belum ditandatangani, sehingga Windows mungkin menampilkan peringatan. Unduh dari [rilis resmi proyek](https://github.com/insanansharyrasul/ipb_auto_logbook/releases/latest) dan cocokkan SHA-256 untuk berkas serta versi yang sama sebelum menjalankannya. GitHub menampilkan SHA-256 di bagian **Assets**. Kamu juga bisa melihatnya di bagian [Unduh](../../#unduh) jika tersedia.

Dari folder unduhan, jalankan perintah berikut di PowerShell.

```powershell
Get-FileHash .\IPB-Auto-Logbook-Setup.exe -Algorithm SHA256
```

Jika hasilnya berbeda, hentikan pemasangan dan unduh ulang dari GitHub. Checksum membantu memeriksa isi berkas dan tidak menggantikan tanda tangan digital penerbit.

## Siapkan data

1. Buka `data.csv` yang ikut terpasang. Satu baris adalah satu entri logbook. Isinya masih contoh, jadi ganti dengan kegiatanmu.
2. Kumpulkan semua bukti langsung di satu folder.
3. Di kolom `file`, tulis nama buktinya, misalnya `rapat.jpg`.

Baris contoh tidak akan dikirim ke portal.

## Kirim logbook

1. Di tab **Isi Logbook**, masukkan username dan password portal, lalu klik **Masuk & ambil aktivitas**.
2. Cari aktivitas dengan nama kegiatannya, klik, lalu centang **Dosen Penggerak**.
3. Pilih CSV atau XLSX, lalu klik **Pilih folder bukti**. Untuk percobaan pertama, pakai satu atau dua baris saja.
4. Klik **Start**, lalu cek hasilnya di portal sebelum mengirim sisanya.

## Edit logbook di aplikasi

Tab **Logbook Data** membuka CSV atau XLSX sebagai tabel. Kamu bisa menambah, menyalin, memindahkan, mengurutkan, dan menghapus baris, lalu menyimpan hasilnya sebagai CSV. **Ambil dari portal** menampilkan entri yang sudah ada di portal tanpa mengubahnya.
