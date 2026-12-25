# Smart Rack (Flask + MySQL)

## Siapkan
1. Pasang Python 3.10+, VS Code (ekstensi Python), dan MySQL 8.0.16+ (atau XAMPP; MariaDB belum diuji).
2. Buka folder `smartrack` di VS Code, lalu buka Terminal:

       python -m venv .venv
       .venv\Scripts\activate          (Mac/Linux: source .venv/bin/activate)
       pip install -r requirements.txt

3. Nyalakan MySQL. Bila root memakai password: `set DB_PASS=passwordmu` (PowerShell: `$env:DB_PASS="passwordmu"`).
4. `python init_db.py` (sekali saja), lalu `python app.py`. Buka http://127.0.0.1:5000

## Coba alurnya
1. kepala01: Produk -> tambah (contoh berat 1000, threshold 5).
2. teknisi01: Rak -> tambah (kapasitas 20); Perangkat -> daftarkan PR0001 (kunci min. 8 karakter).
3. Terminal kedua: `python simulator.py PR0001 kuncimu` (mengirim 500 g = rak kosong).
4. teknisi01: Perangkat -> Kalibrasi -> Simpan berat kosong. Ketik 5500 di simulator, tunggu, isi acuan 5000.
5. Ketik 3500 di simulator (stok 3) -> petugas01 mendapat tugas -> Ambil -> Lapor Cadangan Habis.
6. staf0001 mengajukan pengadaan -> kepala01 menyetujui -> staf0001 mencatat penerimaan.
7. Petugas mengambil tugas lagi; ketik 20500 -> tugas selesai otomatis.

## Catatan
- Untuk demo di komputer sendiri. Untuk dipasang di server perlu HTTPS, SECRET_KEY tetap, akun MySQL khusus, dan server WSGI.
- "Cetak / PDF" memakai dialog cetak peramban.
- Belum ada penanda "sudah dikalibrasi": sebelum kalibrasi, stok bisa keliru dan memicu tugas.
