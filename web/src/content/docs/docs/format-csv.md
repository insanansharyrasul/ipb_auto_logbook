---
title: Format CSV dan XLSX
description: Kolom yang wajib ada, contoh isian, dan cara menghindari masalah di Excel.
---

Untuk XLSX, gunakan lembar pertama. Pilih folder bukti di aplikasi dan tulis nama file beserta ekstensinya tanpa awalan folder.

Baris pertama berisi nama kolom dengan huruf kecil. Setiap baris setelahnya adalah satu entri logbook.

| Kolom | Isi | Contoh |
| :-- | :-- | :-- |
| `tanggal` | Hari/bulan/tahun | `02/09/2026` |
| `mulai` | Jam mulai | `08:00` |
| `selesai` | Jam selesai | `16:00` |
| `keterangan` | Apa yang kamu kerjakan | `Diskusi pembagian tugas` |
| `file` | Bukti untuk baris ini | `rapat.jpg` |
| `tipe` | `offline`, `online`, atau `hybrid` | `offline` |
| `lokasi` | Tempat kegiatan | `Kantor Bogor` |
| `berita` | `kegiatan`, `ujian`, atau `bimbingan` | `kegiatan` |
| `dosen` | Tidak wajib. Dosen tambahan khusus baris ini, pisahkan dengan `;` | `Dr. Contoh Satu, M.Si.` |

## Contoh

```csv
tanggal,mulai,selesai,keterangan,file,tipe,lokasi,berita
02/09/2026,08:00,16:00,"Perkenalan tim, lalu pembagian tugas",rapat.jpg,offline,Kantor Bogor,kegiatan
03/09/2026,19:00,20:00,Bimbingan mingguan dengan dosen,bimbingan.png,online,Zoom,bimbingan
```

Pakai tanda kutip kalau isinya mengandung koma. Excel dan Google Sheets melakukannya otomatis.

## Semua isi masuk ke satu kolom di Excel

Pilih kolom A, buka **Data → Text to Columns → Delimited**, lalu centang pemisah yang dipakai filemu: **Comma** atau **Semicolon**.
