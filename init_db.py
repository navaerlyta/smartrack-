"""Membuat database, tabel, dan 4 akun awal. Jalankan sekali."""
import re
from werkzeug.security import generate_password_hash
from db import connect

def buat(password):
    sql = re.sub(r"(?m)^\s*--.*$", "", open("smart_rack.sql", encoding="utf-8").read())
    c = connect(None)
    cur = c.cursor()
    for s in re.split(r";\s*\n", sql):
        if s.strip():
            cur.execute(s)

    akun = [
        ("kepala01", "Kepala Gudang", "kepala_gudang"),
        ("teknisi01", "Teknisi IoT", "teknisi_iot"),
        ("petugas01", "Petugas Rak", "petugas_rak"),
        ("staf01", "Staf Pengadaan", "staf_pengadaan"),
    ]
    for username, nama, peran in akun:
        cur.execute(
            "INSERT INTO pengguna (username, password_hash, nama, peran) "
            "VALUES (%s, %s, %s, %s) "
            "ON DUPLICATE KEY UPDATE password_hash = VALUES(password_hash), "
            "nama = VALUES(nama), peran = VALUES(peran), status_aktif = TRUE, "
            "gagal_login = 0, terkunci_sampai = NULL",
            (username, generate_password_hash(password), nama, peran),
        )
    c.commit()
    cur.close()
    c.close()

if __name__ == "__main__":
    pw = input("Password awal untuk 4 akun (minimal 8 karakter): ")
    if len(pw) < 8:
        raise SystemExit("Password minimal 8 karakter.")
    buat(pw)
    print("Database smart_rack siap.")
    print("Login: kepala01 / teknisi01 / petugas01 / staf01")