// Made-up rows, shown on the landing page and used as the example in the AI prompt.
export const csvColumns = ['tanggal', 'mulai', 'selesai', 'keterangan', 'file', 'tipe', 'lokasi', 'berita'];
export const csvRows = [
  ['02/09/2026', '08:00', '16:00', 'Perkenalan tim dan pembagian tugas', 'files/rapat-tim.jpg', 'offline', 'Kantor Bogor', 'kegiatan'],
  ['03/09/2026', '08:00', '16:00', 'Menyusun rancangan basis data', 'files/rancangan.pdf', 'offline', 'Kantor Bogor', 'kegiatan'],
  ['04/09/2026', '13:00', '15:00', 'Uji coba bersama mitra', 'files/uji-coba.png', 'online', 'Zoom', 'kegiatan'],
  ['07/09/2026', '08:00', '16:00', 'Membuat halaman masuk aplikasi', 'files/layar-masuk.png', 'hybrid', 'Kantor Bogor', 'kegiatan'],
];

const example = [csvColumns, ...csvRows].map((row) => row.join(',')).join('\n');

export const csvPrompt = `Buatkan CSV dari catatan kegiatanku. Ikuti persis format contoh ini:

${example}

Contoh di atas hanya untuk format, jangan masukkan isinya ke hasil.
- Satu baris untuk satu kegiatan, urut dari tanggal paling awal
- tipe hanya boleh offline, online, atau hybrid
- berita hanya boleh kegiatan, ujian, atau bimbingan
- Kalau isi kolom mengandung koma, apit dengan tanda kutip ganda
- Jangan mengarang. Kalau ada data yang kurang, tanyakan dulu
- Berikan hasilnya sebagai file logbook.csv, atau dalam satu blok kode

Catatanku:
`;
