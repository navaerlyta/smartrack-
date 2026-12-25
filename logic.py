"""Aturan bisnis stok, notifikasi, dan tugas (BR-03 s.d. BR-07, BR-14)."""

def notif(cur, peran, jenis, pesan, id_rak=None):
    cur.execute("""INSERT INTO notifikasi(id_rak,id_penerima,jenis,pesan)
        SELECT %s,id_pengguna,%s,%s FROM pengguna WHERE peran=%s AND status_aktif""", (id_rak, jenis, pesan, peran))

def evaluasi(cur, id_rak, stok):
    cur.execute("SELECT r.*,p.threshold_minimum t FROM rak r JOIN produk p USING(id_produk) WHERE id_rak=%s FOR UPDATE", (id_rak,))
    r = cur.fetchone()
    status = "kosong" if stok == 0 else "menipis" if stok <= r["t"] else "aman"
    cur.execute("UPDATE rak SET stok_terkini=%s,status_stok=%s WHERE id_rak=%s", (stok, status, id_rak))
    if status == "aman":
        cur.execute("UPDATE tugas_restock SET status='selesai',waktu_selesai=NOW() WHERE id_rak=%s AND status<>'selesai'", (id_rak,))
        return
    if status != r["status_stok"]:
        pesan = f"Rak {r['nama_rak']} {status} (stok {stok})"
        notif(cur, "petugas_rak", status, pesan, id_rak)
        if status == "kosong":
            notif(cur, "kepala_gudang", status, pesan, id_rak)
    cur.execute("SELECT 1 FROM tugas_restock WHERE id_rak=%s AND status<>'selesai'", (id_rak,))
    if not cur.fetchone():
        cur.execute("INSERT INTO tugas_restock(id_rak) VALUES(%s)", (id_rak,))

def terima_bacaan(cur, perangkat, berat):
    cur.execute("SELECT r.id_rak,r.berat_kosong,p.berat_satuan FROM rak r JOIN produk p USING(id_produk) WHERE id_rak=%s", (perangkat["id_rak"],))
    r = cur.fetchone()
    stok = max(0, int((berat - float(r["berat_kosong"])) * float(perangkat["faktor_kalibrasi"]) / float(r["berat_satuan"]) + 0.5))
    cur.execute("INSERT INTO bacaan_sensor(id_perangkat,berat_terbaca,estimasi_stok,waktu) VALUES(%s,%s,%s,NOW())",
                (perangkat["id_perangkat"], berat, stok))
    cur.execute("UPDATE perangkat SET status='terhubung',terakhir_aktif=NOW() WHERE id_perangkat=%s", (perangkat["id_perangkat"],))
    evaluasi(cur, r["id_rak"], stok)
    return stok

def cek_terputus(cur):
    cur.execute("""SELECT id_perangkat,id_rak FROM perangkat WHERE status='terhubung'
                   AND terakhir_aktif < NOW() - INTERVAL 60 SECOND FOR UPDATE""")
    for p in cur.fetchall():
        cur.execute("UPDATE perangkat SET status='terputus' WHERE id_perangkat=%s", (p["id_perangkat"],))
        notif(cur, "teknisi_iot", "terputus", f"Perangkat {p['id_perangkat']} terputus", p["id_rak"])
