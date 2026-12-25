CREATE DATABASE IF NOT EXISTS smart_rack;
USE smart_rack;

CREATE TABLE IF NOT EXISTS pengguna (
  id_pengguna INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(30) NOT NULL UNIQUE CHECK (CHAR_LENGTH(username) >= 6),
  password_hash VARCHAR(255) NOT NULL,
  nama VARCHAR(50) NOT NULL,
  peran ENUM('kepala_gudang','teknisi_iot','petugas_rak','staf_pengadaan') NOT NULL,
  status_aktif BOOLEAN NOT NULL DEFAULT TRUE,
  gagal_login TINYINT UNSIGNED NOT NULL DEFAULT 0,
  terkunci_sampai DATETIME NULL
);

CREATE TABLE IF NOT EXISTS produk (
  id_produk INT AUTO_INCREMENT PRIMARY KEY,
  nama_produk VARCHAR(100) NOT NULL,
  satuan VARCHAR(20) NOT NULL,
  berat_satuan DECIMAL(10,2) NOT NULL CHECK (berat_satuan > 0),
  threshold_minimum INT NOT NULL CHECK (threshold_minimum >= 1)
);

CREATE TABLE IF NOT EXISTS rak (
  id_rak INT AUTO_INCREMENT PRIMARY KEY,
  id_produk INT NOT NULL,
  nama_rak VARCHAR(50) NOT NULL,
  lokasi VARCHAR(100) NOT NULL,
  kapasitas_unit INT NOT NULL CHECK (kapasitas_unit > 0),
  berat_kosong DECIMAL(10,2) NOT NULL DEFAULT 0 CHECK (berat_kosong >= 0),
  stok_terkini INT NOT NULL DEFAULT 0 CHECK (stok_terkini >= 0),
  status_stok ENUM('aman','menipis','kosong') NOT NULL DEFAULT 'kosong',
  FOREIGN KEY (id_produk) REFERENCES produk(id_produk)
);

CREATE TABLE IF NOT EXISTS perangkat (
  id_perangkat CHAR(6) PRIMARY KEY,
  id_rak INT NOT NULL UNIQUE,
  kunci_hash VARCHAR(255) NOT NULL,
  faktor_kalibrasi DECIMAL(10,4) NOT NULL DEFAULT 1 CHECK (faktor_kalibrasi > 0),
  status ENUM('terhubung','terputus') NOT NULL DEFAULT 'terputus',
  terakhir_aktif DATETIME NULL,
  FOREIGN KEY (id_rak) REFERENCES rak(id_rak)
);

CREATE TABLE IF NOT EXISTS bacaan_sensor (
  id_bacaan BIGINT AUTO_INCREMENT PRIMARY KEY,
  id_perangkat CHAR(6) NOT NULL,
  berat_terbaca DECIMAL(10,2) NOT NULL,
  estimasi_stok INT NOT NULL CHECK (estimasi_stok >= 0),
  waktu DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (id_perangkat) REFERENCES perangkat(id_perangkat)
);

CREATE TABLE IF NOT EXISTS notifikasi (
  id_notifikasi INT AUTO_INCREMENT PRIMARY KEY,
  id_rak INT NULL,
  id_penerima INT NOT NULL,
  jenis ENUM('menipis','kosong','terputus','cadangan_habis','pengajuan','keputusan') NOT NULL,
  pesan VARCHAR(255) NOT NULL,
  status_baca BOOLEAN NOT NULL DEFAULT FALSE,
  waktu DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (id_rak) REFERENCES rak(id_rak),
  FOREIGN KEY (id_penerima) REFERENCES pengguna(id_pengguna)
);

CREATE TABLE IF NOT EXISTS tugas_restock (
  id_tugas INT AUTO_INCREMENT PRIMARY KEY,
  id_rak INT NOT NULL,
  id_petugas INT NULL,
  status ENUM('baru','dikerjakan','tertunda','selesai') NOT NULL DEFAULT 'baru',
  waktu_dibuat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  waktu_selesai DATETIME NULL,
  rak_aktif INT GENERATED ALWAYS AS (IF(status = 'selesai', NULL, id_rak)) VIRTUAL,
  UNIQUE KEY uq_tugas_aktif (rak_aktif),
  CHECK (waktu_selesai IS NULL OR waktu_selesai >= waktu_dibuat),
  FOREIGN KEY (id_rak) REFERENCES rak(id_rak),
  FOREIGN KEY (id_petugas) REFERENCES pengguna(id_pengguna)
);

CREATE TABLE IF NOT EXISTS pengadaan (
  id_pengadaan INT AUTO_INCREMENT PRIMARY KEY,
  id_pengaju INT NOT NULL,
  id_penyetuju INT NULL,
  status ENUM('diajukan','disetujui','ditolak','diterima') NOT NULL DEFAULT 'diajukan',
  alasan VARCHAR(255) NULL,
  tgl_ajuan DATE NOT NULL DEFAULT (CURRENT_DATE),
  tgl_keputusan DATE NULL,
  tgl_terima DATE NULL,
  CHECK (id_penyetuju IS NULL OR id_penyetuju <> id_pengaju),
  CHECK (status <> 'ditolak' OR (alasan IS NOT NULL AND CHAR_LENGTH(TRIM(alasan)) > 0)),
  CHECK (status = 'diajukan' OR (id_penyetuju IS NOT NULL AND tgl_keputusan IS NOT NULL)),
  CHECK (tgl_keputusan IS NULL OR tgl_keputusan >= tgl_ajuan),
  CHECK (tgl_terima IS NULL OR tgl_terima >= tgl_keputusan),
  CHECK (status <> 'diterima' OR tgl_terima IS NOT NULL),
  FOREIGN KEY (id_pengaju) REFERENCES pengguna(id_pengguna),
  FOREIGN KEY (id_penyetuju) REFERENCES pengguna(id_pengguna)
);

CREATE TABLE IF NOT EXISTS detail_pengadaan (
  id_pengadaan INT NOT NULL,
  id_produk INT NOT NULL,
  jumlah_diminta INT NOT NULL CHECK (jumlah_diminta >= 1),
  jumlah_diterima INT NULL CHECK (jumlah_diterima >= 0),
  PRIMARY KEY (id_pengadaan, id_produk),
  FOREIGN KEY (id_pengadaan) REFERENCES pengadaan(id_pengadaan),
  FOREIGN KEY (id_produk) REFERENCES produk(id_produk)
);

CREATE TABLE IF NOT EXISTS log_aktivitas (
  id_log BIGINT AUTO_INCREMENT PRIMARY KEY,
  id_pengguna INT NOT NULL,
  aktivitas VARCHAR(255) NOT NULL,
  nilai_lama TEXT NULL,
  nilai_baru TEXT NULL,
  waktu DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (id_pengguna) REFERENCES pengguna(id_pengguna)
);

DROP TRIGGER IF EXISTS log_tanpa_ubah;
CREATE TRIGGER log_tanpa_ubah BEFORE UPDATE ON log_aktivitas FOR EACH ROW
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Log aktivitas tidak dapat diubah';

DROP TRIGGER IF EXISTS log_tanpa_hapus;
CREATE TRIGGER log_tanpa_hapus BEFORE DELETE ON log_aktivitas FOR EACH ROW
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Log aktivitas tidak dapat dihapus';