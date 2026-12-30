import io, os, re, secrets, threading, time
from datetime import datetime, timedelta, date
from functools import wraps
from flask import Flask, g, request, session, redirect, render_template, flash, abort, jsonify, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from openpyxl import Workbook
import pymysql
from db import connect
import logic

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
KG, TK, PR, SP = "kepala_gudang", "teknisi_iot", "petugas_rak", "staf_pengadaan"
SEMUA = (KG, TK, PR, SP)
MENU = [("Beranda Stok", "/", SEMUA), ("Notifikasi", "/notifikasi", SEMUA), ("Pengguna", "/pengguna", (KG,)),
        ("Produk", "/produk", SEMUA), ("Rak", "/rak", (KG, TK)), ("Perangkat", "/perangkat", (KG, TK)),
        ("Simulasi", "/simulasi", (TK,)),
        ("Tugas Restock", "/tugas", (KG, PR)), ("Pengadaan", "/pengadaan", (KG, SP)),
        ("Laporan", "/laporan", (KG, SP)), ("Riwayat Aktivitas", "/riwayat", (KG,))]

def cur():
    if "db" not in g:
        g.db = connect()
    return g.db.cursor()

@app.teardown_appcontext
def tutup(_):
    db = g.pop("db", None)
    if db:
        db.close()

def q(sql, *a):
    c = cur(); c.execute(sql, a); return c.fetchall()

def one(sql, *a):
    r = q(sql, *a); return r[0] if r else None

def run(sql, *a):
    c = cur(); c.execute(sql, a); return c

def log(aktivitas, lama=None, baru=None):
    run("INSERT INTO log_aktivitas(id_pengguna,aktivitas,nilai_lama,nilai_baru) VALUES(%s,%s,%s,%s)",
        g.user["id_pengguna"], aktivitas[:100], str(lama)[:255] if lama else None, str(baru)[:255] if baru else None)

def simpan(pesan):
    g.db.commit(); flash(pesan, "ok")

@app.before_request
def jaga():
    if request.path == "/ingest" or request.path.startswith("/static"):
        return
    if request.method == "POST" and request.form.get("csrf") != session.get("csrf"):
        abort(400)
    session.setdefault("csrf", secrets.token_hex(16))
    g.user = None
    if "uid" in session:
        if time.time() - session.get("last", 0) > 1800:
            session.clear(); flash("Sesi berakhir karena 30 menit tidak aktif.", "err"); return redirect("/login")
        g.user = one("SELECT * FROM pengguna WHERE id_pengguna=%s AND status_aktif", session["uid"])
        if not request.args.get("auto"):
            session["last"] = time.time()

def peran(*boleh):
    def deco(f):
        @wraps(f)
        def w(*a, **k):
            if not g.user:
                return redirect("/login")
            if g.user["peran"] not in boleh:
                abort(403)
            return f(*a, **k)
        return w
    return deco

def hanya(*boleh):
    if g.user["peran"] not in boleh:
        abort(403)

@app.errorhandler(pymysql.err.IntegrityError)
@app.errorhandler(pymysql.err.OperationalError)
@app.errorhandler(pymysql.err.DataError)
@app.errorhandler(ValueError)
def gagal(e):
    if "db" in g:
        g.db.rollback()
    app.logger.warning("Ditolak: %s", e)
    flash("Data ditolak: periksa isian, data ganda, atau data yang sedang dipakai.", "err")
    return redirect(request.referrer or "/")

# ---- pembantu tampilan ----
def F(name, label, type="text", value="", options=None, required=True):
    return dict(name=name, label=label, type=type, value=value, options=options, required=required)

def form(judul, fields, tombol="Simpan", action=""):
    return dict(judul=judul, fields=fields, tombol=tombol, action=action)

def B(label, url, confirm=None, post=True):
    return dict(label=label, url=url, confirm=confirm, post=post)

def page(title, cols=(), rows=(), forms=(), cards=(), info=None, refresh=False):
    belum = one("SELECT COUNT(*) n FROM notifikasi WHERE id_penerima=%s AND NOT status_baca", g.user["id_pengguna"])["n"]
    menu = [(n + (f" ({belum})" if u == "/notifikasi" and belum else ""), u) for n, u, r in MENU if g.user["peran"] in r]
    return render_template("page.html", title=title, cols=cols, rows=rows, forms=forms, cards=cards,
                           info=info, refresh=refresh, menu=menu)

def tgl(v):
    return v.strftime("%d-%m-%Y %H:%M:%S" if isinstance(v, datetime) else "%d-%m-%Y") if v else "-"

# ---- autentikasi ----
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = one("SELECT * FROM pengguna WHERE username=%s FOR UPDATE", request.form["username"])
        now = one("SELECT NOW() n")["n"]
        if u and u["terkunci_sampai"] and u["terkunci_sampai"] > now:
            flash(f"Akun terkunci sampai {tgl(u['terkunci_sampai'])}.", "err")
        elif u and check_password_hash(u["password_hash"], request.form["password"]):
            if not u["status_aktif"]:
                flash("Akun tidak aktif.", "err")
            else:
                run("UPDATE pengguna SET gagal_login=0,terkunci_sampai=NULL WHERE id_pengguna=%s", u["id_pengguna"])
                g.db.commit(); session.clear()
                session.update(uid=u["id_pengguna"], last=time.time(), csrf=secrets.token_hex(16))
                return redirect("/")
        else:
            if u:
                n = u["gagal_login"] + 1
                run("UPDATE pengguna SET gagal_login=%s,terkunci_sampai=%s WHERE id_pengguna=%s",
                    0 if n >= 5 else n, now + timedelta(minutes=15) if n >= 5 else None, u["id_pengguna"])
                g.db.commit()
            flash("Username atau password salah.", "err")
    return render_template("login.html")

@app.post("/logout")
def logout():
    session.clear(); return redirect("/login")

# ---- beranda dan notifikasi ----
@app.route("/")
@peran(*SEMUA)
def beranda():
    data = q("""SELECT r.*,p.nama_produk,d.status ds,d.terakhir_aktif FROM rak r JOIN produk p USING(id_produk)
                LEFT JOIN perangkat d ON d.id_rak=r.id_rak WHERE r.nama_rak LIKE %s OR p.nama_produk LIKE %s ORDER BY r.nama_rak""",
             *[f"%{request.args.get('cari', '')}%"] * 2)
    cards = [(s.title(), sum(r["status_stok"] == s for r in data)) for s in ("aman", "menipis", "kosong")]
    cards.append(("Terputus", sum(r["ds"] == "terputus" for r in data)))
    rows = [[r["nama_rak"], r["lokasi"], r["nama_produk"], f"{r['stok_terkini']} / {r['kapasitas_unit']}",
             r["status_stok"].title(), "Belum ada perangkat" if not r["ds"] else
             ("Terhubung" if r["ds"] == "terhubung" else f"Terputus (data terakhir {tgl(r['terakhir_aktif'])})")] for r in data]
    return page("Beranda Stok", ["Rak", "Lokasi", "Produk", "Stok / Kapasitas", "Status", "Perangkat"], rows,
                cards=cards, refresh=True)

@app.route("/notifikasi")
@peran(*SEMUA)
def notifikasi():
    rows = [[tgl(n["waktu"]), n["jenis"], n["pesan"], "Dibaca" if n["status_baca"] else
             [B("Tandai dibaca", f"/notifikasi/{n['id_notifikasi']}")]]
            for n in q("SELECT * FROM notifikasi WHERE id_penerima=%s ORDER BY waktu DESC,id_notifikasi DESC LIMIT 100", g.user["id_pengguna"])]
    return page("Notifikasi", ["Waktu", "Jenis", "Pesan", "Aksi"], rows)

@app.post("/notifikasi/<int:i>")
@peran(*SEMUA)
def baca(i):
    run("UPDATE notifikasi SET status_baca=1 WHERE id_notifikasi=%s AND id_penerima=%s", i, g.user["id_pengguna"])
    g.db.commit(); return redirect("/notifikasi")

# ---- pengguna ----
@app.route("/pengguna", methods=["GET", "POST"])
@peran(KG)
def pengguna():
    e = request.args.get("edit", type=int)
    if request.method == "POST":
        f = request.form
        pw = f.get("password", "")
        if not re.fullmatch(r"\w{6,30}", f["username"]) or (pw and len(pw) < 8) or (not e and not pw):
            raise ValueError("username/password")
        if e:
            if e == g.user["id_pengguna"] and f["peran"] != KG:
                raise ValueError("peran sendiri")
            run("UPDATE pengguna SET username=%s,nama=%s,peran=%s WHERE id_pengguna=%s", f["username"], f["nama"], f["peran"], e)
            if pw:
                run("UPDATE pengguna SET password_hash=%s WHERE id_pengguna=%s", generate_password_hash(pw), e)
        else:
            run("INSERT INTO pengguna(username,password_hash,nama,peran) VALUES(%s,%s,%s,%s)",
                f["username"], generate_password_hash(pw), f["nama"], f["peran"])
        log("Simpan akun", baru=f"{f['username']} {f['peran']}"); simpan("Akun tersimpan."); return redirect("/pengguna")
    x = one("SELECT * FROM pengguna WHERE id_pengguna=%s", e) or {}
    fm = form("Ubah Akun" if e else "Tambah Akun", [F("username", "Username", value=x.get("username", "")),
              F("nama", "Nama", value=x.get("nama", "")), F("peran", "Peran", "select", x.get("peran"), [(p, p) for p in SEMUA]),
              F("password", "Password (min. 8; kosongkan bila tidak diubah)", "password", required=not e)])
    rows = [[u["username"], u["nama"], u["peran"], "Aktif" if u["status_aktif"] else "Nonaktif",
             [B("Ubah", f"/pengguna?edit={u['id_pengguna']}", post=False)] + ([] if u["id_pengguna"] == g.user["id_pengguna"] else
             [B("Nonaktifkan" if u["status_aktif"] else "Aktifkan", f"/pengguna/{u['id_pengguna']}/status", "Ubah status akun ini?")])]
            for u in q("SELECT * FROM pengguna ORDER BY username")]
    return page("Akun Pengguna", ["Username", "Nama", "Peran", "Status", "Aksi"], rows, [fm])

@app.post("/pengguna/<int:i>/status")
@peran(KG)
def status_akun(i):
    if i == g.user["id_pengguna"]:
        abort(400)
    run("UPDATE pengguna SET status_aktif=NOT status_aktif WHERE id_pengguna=%s", i)
    log("Ubah status akun", baru=i); simpan("Status akun diubah."); return redirect("/pengguna")

# ---- produk dan rak ----
@app.route("/produk", methods=["GET", "POST"])
@peran(*SEMUA)
def produk():
    e, kelola = request.args.get("edit", type=int), g.user["peran"] == KG
    if request.method == "POST":
        hanya(KG)
        f = request.form
        berat, t = float(f["berat"]), int(f["threshold"])
        if berat <= 0 or t < 1 or (e and one("SELECT 1 x FROM rak WHERE id_produk=%s AND kapasitas_unit<=%s", e, t)):
            flash("Berat harus > 0 dan 1 ≤ threshold < kapasitas rak.", "err"); return redirect(request.full_path)
        val = (f["nama"], f["satuan"], berat, t)
        if e:
            lama = one("SELECT threshold_minimum t FROM produk WHERE id_produk=%s", e)["t"]
            run("UPDATE produk SET nama_produk=%s,satuan=%s,berat_satuan=%s,threshold_minimum=%s WHERE id_produk=%s", *val, e)
            for r in q("SELECT id_rak,stok_terkini FROM rak WHERE id_produk=%s", e):
                logic.evaluasi(cur(), r["id_rak"], r["stok_terkini"])
            log("Ubah produk/threshold", lama, t)
        else:
            run("INSERT INTO produk(nama_produk,satuan,berat_satuan,threshold_minimum) VALUES(%s,%s,%s,%s)", *val)
            log("Tambah produk", baru=f["nama"])
        simpan("Produk tersimpan."); return redirect("/produk")
    x = one("SELECT * FROM produk WHERE id_produk=%s", e) or {}
    forms = [form("Ubah Produk" if e else "Tambah Produk", [F("nama", "Nama produk", value=x.get("nama_produk", "")),
             F("satuan", "Satuan", value=x.get("satuan", "")), F("berat", "Berat satuan (gram)", "number", x.get("berat_satuan", "")),
             F("threshold", "Threshold (unit)", "number", x.get("threshold_minimum", ""))])] if kelola else []
    rows = [[p["nama_produk"], p["satuan"], f"{p['berat_satuan']} g", p["threshold_minimum"]] + ([[
             B("Ubah", f"/produk?edit={p['id_produk']}", post=False), B("Hapus", f"/hapus/produk/{p['id_produk']}", "Hapus produk?")]] if kelola else [])
            for p in q("SELECT * FROM produk ORDER BY nama_produk")]
    return page("Produk dan Threshold", ["Produk", "Satuan", "Berat", "Threshold"] + (["Aksi"] if kelola else []), rows, forms)

@app.route("/rak", methods=["GET", "POST"])
@peran(KG, TK)
def rak():
    e, kelola = request.args.get("edit", type=int), g.user["peran"] == TK
    if request.method == "POST":
        hanya(TK)
        f = request.form
        kap = int(f["kapasitas"])
        t = one("SELECT threshold_minimum t FROM produk WHERE id_produk=%s", f["produk"])
        if not t or kap <= t["t"]:
            flash("Kapasitas harus lebih besar dari threshold produk.", "err"); return redirect(request.full_path)
        val = (f["produk"], f["nama"], f["lokasi"], kap)
        if e:
            run("UPDATE rak SET id_produk=%s,nama_rak=%s,lokasi=%s,kapasitas_unit=%s WHERE id_rak=%s", *val, e)
        else:
            run("INSERT INTO rak(id_produk,nama_rak,lokasi,kapasitas_unit) VALUES(%s,%s,%s,%s)", *val)
        log("Simpan rak", baru=f["nama"]); simpan("Rak tersimpan."); return redirect("/rak")
    x = one("SELECT * FROM rak WHERE id_rak=%s", e) or {}
    opsi = [(p["id_produk"], p["nama_produk"]) for p in q("SELECT * FROM produk ORDER BY nama_produk")]
    forms = [form("Ubah Rak" if e else "Tambah Rak", [F("nama", "Nama rak", value=x.get("nama_rak", "")),
             F("lokasi", "Lokasi", value=x.get("lokasi", "")), F("produk", "Produk", "select", x.get("id_produk"), opsi),
             F("kapasitas", "Kapasitas (unit)", "number", x.get("kapasitas_unit", ""))])] if kelola else []
    rows = [[r["nama_rak"], r["lokasi"], r["nama_produk"], r["kapasitas_unit"]] + ([[
             B("Ubah", f"/rak?edit={r['id_rak']}", post=False), B("Hapus", f"/hapus/rak/{r['id_rak']}", "Hapus rak?")]] if kelola else [])
            for r in q("SELECT * FROM rak JOIN produk USING(id_produk) ORDER BY nama_rak")]
    return page("Rak", ["Rak", "Lokasi", "Produk", "Kapasitas"] + (["Aksi"] if kelola else []), rows, forms)

@app.post("/hapus/<jenis>/<int:i>")
@peran(KG, TK)
def hapus(jenis, i):
    if jenis not in ("produk", "rak"):
        abort(404)
    hanya(KG if jenis == "produk" else TK)
    try:
        run(f"DELETE FROM {jenis} WHERE id_{jenis}=%s", i)   # FK menolak data yang punya riwayat
    except pymysql.err.IntegrityError:
        g.db.rollback()
        flash(f"{jenis.capitalize()} tidak dapat dihapus karena sudah punya riwayat atau masih dipakai.", "err")
        return redirect("/" + jenis)
    log(f"Hapus {jenis}", lama=i); simpan("Data dihapus."); return redirect("/" + jenis)

# ---- perangkat dan kalibrasi ----
@app.route("/perangkat", methods=["GET", "POST"])
@peran(KG, TK)
def perangkat():
    kelola = g.user["peran"] == TK
    if request.method == "POST":
        hanya(TK)
        f = request.form
        if not re.fullmatch(r"PR\d{4}", f["id"]) or len(f["kunci"]) < 8:
            raise ValueError("id/kunci")
        run("INSERT INTO perangkat(id_perangkat,id_rak,kunci_hash) VALUES(%s,%s,%s)", f["id"], f["rak"], generate_password_hash(f["kunci"]))
        log("Daftarkan perangkat", baru=f["id"]); simpan("Perangkat terdaftar."); return redirect("/perangkat")
    opsi = [(r["id_rak"], r["nama_rak"]) for r in q("SELECT * FROM rak WHERE id_rak NOT IN (SELECT id_rak FROM perangkat)")]
    forms = [form("Daftarkan Perangkat", [F("id", "ID (PR0001)"), F("rak", "Rak", "select", None, opsi),
             F("kunci", "Kunci perangkat (min. 8)", "password")], "Daftarkan")] if kelola else []
    rows = [[d["id_perangkat"], d["nama_rak"], d["faktor_kalibrasi"], d["status"], tgl(d["terakhir_aktif"])] +
            ([[B("Kalibrasi", f"/kalibrasi/{d['id_perangkat']}", post=False)]] if kelola else [])
            for d in q("SELECT * FROM perangkat JOIN rak USING(id_rak) ORDER BY id_perangkat")]
    return page("Perangkat", ["ID", "Rak", "Faktor", "Status", "Data terakhir"] + (["Aksi"] if kelola else []), rows, forms)

@app.route("/kalibrasi/<pid>", methods=["GET", "POST"])
@peran(TK)
def kalibrasi(pid):
    d = one("SELECT d.*,r.berat_kosong FROM perangkat d JOIN rak r USING(id_rak) WHERE id_perangkat=%s", pid) or abort(404)
    b = one("""SELECT berat_terbaca w FROM bacaan_sensor WHERE id_perangkat=%s AND waktu>=NOW()-INTERVAL 60 SECOND
               ORDER BY id_bacaan DESC LIMIT 1""", pid)
    if request.method == "POST":
        if not b:
            flash("Tidak ada bacaan dalam 60 detik terakhir.", "err")
        elif request.form.get("langkah") == "kosong":
            run("UPDATE rak SET berat_kosong=%s WHERE id_rak=%s", b["w"], d["id_rak"])
            log("Catat berat kosong", d["berat_kosong"], b["w"]); simpan("Berat kosong disimpan.")
        else:
            acuan, bersih = float(request.form["acuan"]), float(b["w"]) - float(d["berat_kosong"])
            if acuan <= 0 or bersih <= 0:
                raise ValueError("beban")
            baru = round(acuan / bersih, 4)   # sama dengan faktor lama x acuan / (bersih x faktor lama)
            run("UPDATE perangkat SET faktor_kalibrasi=%s WHERE id_perangkat=%s", baru, pid)
            log("Kalibrasi " + pid, d["faktor_kalibrasi"], baru); simpan(f"Faktor kalibrasi: {baru}")
        return redirect(f"/kalibrasi/{pid}")
    info = f"Bacaan terakhir: {b['w'] if b else 'tidak ada'} g. Berat kosong: {d['berat_kosong']} g. Faktor: {d['faktor_kalibrasi']}"
    return page("Kalibrasi " + pid, forms=[
        form("Langkah 1: kosongkan rak", [F("langkah", "", "hidden", "kosong")], "Simpan sebagai berat kosong"),
        form("Langkah 2: pasang beban acuan", [F("acuan", "Berat acuan (gram)", "number")], "Hitung dan simpan")], info=info)

@app.post("/ingest")
def ingest():
    j = request.get_json(silent=True) or {}
    d = one("SELECT * FROM perangkat WHERE id_perangkat=%s FOR UPDATE", str(j.get("id_perangkat")))
    if not d or not check_password_hash(d["kunci_hash"], str(j.get("kunci"))):
        return jsonify(error="perangkat tidak dikenal"), 401
    w = j.get("berat")
    if not isinstance(w, (int, float)) or not 0 <= w <= 1_000_000:
        return jsonify(error="berat tidak valid"), 422
    stok = logic.terima_bacaan(cur(), d, float(w))   # waktu memakai jam server
    g.db.commit()
    return jsonify(stok=stok), 201

# ---- simulasi ESP32 (demo tanpa alat fisik) ----
STOK_SIMULASI = {"Rak A1":12,"Rak A2":8,"Rak A3":18,"Rak A4":7,"Rak A5":12,
                 "Rak B1":20,"Rak B2":2,"Rak B3":14,"Rak B4":25,"Rak B5":0,
                 "Rak C1":15,"Rak C2":18,"Rak C3":0}
# Rak C4 dan C5 sengaja tidak disimulasikan, biar tetap Terputus
_simulasi_jalan = False

def _kirim_simulasi():
    while True:
        try:
            c = connect(); cur2 = c.cursor()
            cur2.execute("""SELECT d.*,r.nama_rak,r.berat_kosong,p.berat_satuan
                            FROM perangkat d JOIN rak r USING(id_rak)
                            JOIN produk p USING(id_produk)""")
            for d in cur2.fetchall():
                stok = STOK_SIMULASI.get(d["nama_rak"])
                if stok is None:
                    continue
                berat = float(d["berat_kosong"]) + stok * float(d["berat_satuan"]) / float(d["faktor_kalibrasi"])
                logic.terima_bacaan(cur2, d, berat)
            c.commit(); c.close()
        except Exception as e:
            app.logger.warning("Simulasi: %s", e)
        time.sleep(20)

@app.route("/simulasi", methods=["GET", "POST"])
@peran(TK)
def simulasi():
    global _simulasi_jalan
    if request.method == "POST" and not _simulasi_jalan:
        _simulasi_jalan = True
        threading.Thread(target=_kirim_simulasi, daemon=True).start()
        flash("Simulasi ESP32 berjalan, data dikirim tiap 20 detik.", "ok")
        return redirect("/perangkat")
    status = "berjalan" if _simulasi_jalan else "belum berjalan"
    return page("Simulasi ESP32", forms=[form(f"Simulasi {status}",
                [F("mulai", "Kirim data berat simulasi untuk Rak A1-C3", "hidden", "1")],
                "Mulai Simulasi")],
                info="Rak C4 dan C5 sengaja dibiarkan Terputus untuk demo notifikasi.")
_simulasi_jalan = True
threading.Thread(target=_kirim_simulasi, daemon=True).start()
# ---- tugas restock ----
@app.route("/tugas")
@peran(KG, PR)
def tugas():
    rows = []
    for t in q("""SELECT t.*,r.nama_rak,p.nama_produk,u.nama petugas FROM tugas_restock t JOIN rak r USING(id_rak)
                  JOIN produk p USING(id_produk) LEFT JOIN pengguna u ON u.id_pengguna=t.id_petugas
                  ORDER BY t.status='selesai',t.waktu_dibuat"""):
        aksi = "-"
        if g.user["peran"] == PR and t["status"] == "baru":
            aksi = [B("Ambil", f"/tugas/{t['id_tugas']}/ambil")]
        elif g.user["peran"] == PR and t["status"] == "dikerjakan" and t["id_petugas"] == g.user["id_pengguna"]:
            aksi = [B("Lapor Cadangan Habis", f"/tugas/{t['id_tugas']}/habis", "Laporkan cadangan habis?")]
        rows.append([t["nama_rak"], t["nama_produk"], t["status"], t["petugas"] or "-", tgl(t["waktu_dibuat"]), aksi])
    return page("Tugas Restock", ["Rak", "Produk", "Status", "Petugas", "Dibuat", "Aksi"], rows)

@app.post("/tugas/<int:i>/<aksi>")
@peran(PR)
def aksi_tugas(i, aksi):
    me = g.user["id_pengguna"]
    if aksi == "ambil":
        n = run("UPDATE tugas_restock SET status='dikerjakan',id_petugas=%s WHERE id_tugas=%s AND status='baru'", me, i).rowcount
    elif aksi == "habis":
        n = run("UPDATE tugas_restock SET status='tertunda' WHERE id_tugas=%s AND status='dikerjakan' AND id_petugas=%s", i, me).rowcount
        if n:
            r = one("SELECT r.id_rak,r.nama_rak FROM tugas_restock t JOIN rak r USING(id_rak) WHERE id_tugas=%s", i)
            logic.notif(cur(), SP, "cadangan_habis", f"Cadangan habis untuk rak {r['nama_rak']}", r["id_rak"])
    else:
        abort(404)
    if not n:
        flash("Tugas sudah diambil atau statusnya berubah.", "err"); return redirect("/tugas")
    log(f"Tugas {aksi}", baru=i); simpan("Tugas diperbarui."); return redirect("/tugas")

# ---- pengadaan ----
@app.route("/pengadaan", methods=["GET", "POST"])
@peran(KG, SP)
def pengadaan():
    staf = g.user["peran"] == SP
    if request.method == "POST":
        hanya(SP)
        items = [(int(request.form[f"p{i}"]), int(request.form[f"j{i}"])) for i in range(3)
                 if request.form.get(f"p{i}") and request.form.get(f"j{i}")]
        if not items or any(j <= 0 for _, j in items):
            flash("Isi minimal satu produk dengan jumlah lebih dari 0.", "err"); return redirect("/pengadaan")
        pid = run("INSERT INTO pengadaan(id_pengaju) VALUES(%s)", g.user["id_pengguna"]).lastrowid
        for p, j in items:
            run("INSERT INTO detail_pengadaan(id_pengadaan,id_produk,jumlah_diminta) VALUES(%s,%s,%s)", pid, p, j)
        logic.notif(cur(), KG, "pengajuan", f"Pengajuan pengadaan #{pid}")
        log("Ajukan pengadaan", baru=pid); simpan("Pengajuan dikirim."); return redirect("/pengadaan")
    opsi = [("", "- pilih -")] + [(p["id_produk"], p["nama_produk"]) for p in q("SELECT * FROM produk ORDER BY nama_produk")]
    forms = [form("Buat Pengajuan", sum([[F(f"p{i}", f"Produk {i+1}", "select", None, opsi, i == 0),
             F(f"j{i}", f"Jumlah {i+1}", "number", required=i == 0)] for i in range(3)], []), "Kirim Pengajuan")] if staf else []
    rows = [[f"#{p['id_pengadaan']}", tgl(p["tgl_ajuan"]), p["nama"], p["status"], p["alasan"] or "-",
             [B("Detail", f"/pengadaan/{p['id_pengadaan']}", post=False)]]
            for p in q("SELECT p.*,u.nama FROM pengadaan p JOIN pengguna u ON u.id_pengguna=p.id_pengaju ORDER BY id_pengadaan DESC")]
    return page("Pengadaan", ["No", "Tanggal", "Pengaju", "Status", "Alasan", "Aksi"], rows, forms)

@app.route("/pengadaan/<int:i>")
@peran(KG, SP)
def detail(i):
    p = one("SELECT * FROM pengadaan WHERE id_pengadaan=%s", i) or abort(404)
    items = q("SELECT d.*,x.nama_produk FROM detail_pengadaan d JOIN produk x USING(id_produk) WHERE id_pengadaan=%s", i)
    forms = []
    if g.user["peran"] == KG and p["status"] == "diajukan":
        forms = [form("Setujui", [], "Setujui", f"/pengadaan/{i}/setuju"),
                 form("Tolak", [F("alasan", "Alasan (wajib)")], "Tolak Pengajuan", f"/pengadaan/{i}/tolak")]
    if g.user["peran"] == SP and p["status"] == "disetujui":
        forms = [form("Penerimaan Barang", [F(f"d{d['id_produk']}", f"Diterima: {d['nama_produk']}", "number") for d in items],
                      "Simpan Penerimaan", f"/pengadaan/{i}/terima")]
    rows = [[d["nama_produk"], d["jumlah_diminta"], "-" if d["jumlah_diterima"] is None else d["jumlah_diterima"],
             "-" if d["jumlah_diterima"] is None else d["jumlah_diminta"] - d["jumlah_diterima"]] for d in items]
    return page(f"Pengadaan #{i}", ["Produk", "Diminta", "Diterima", "Selisih"], rows, forms, info=f"Status: {p['status']}. {p['alasan'] or ''}")

@app.post("/pengadaan/<int:i>/<aksi>")
@peran(KG, SP)
def putus(i, aksi):
    me = g.user["id_pengguna"]
    if aksi in ("setuju", "tolak"):
        hanya(KG)
        alasan = request.form.get("alasan", "").strip() if aksi == "tolak" else None
        if aksi == "tolak" and not alasan:
            flash("Alasan penolakan wajib diisi.", "err"); return redirect(f"/pengadaan/{i}")
        st = "disetujui" if aksi == "setuju" else "ditolak"
        n = run("""UPDATE pengadaan SET status=%s,alasan=%s,id_penyetuju=%s,tgl_keputusan=CURDATE()
                   WHERE id_pengadaan=%s AND status='diajukan'""", st, alasan, me, i).rowcount
        if n:
            logic.notif(cur(), SP, "keputusan", f"Pengadaan #{i} {st}" + (f": {alasan}" if alasan else ""))
    elif aksi == "terima":
        hanya(SP)
        n = run("UPDATE pengadaan SET status='diterima',tgl_terima=CURDATE() WHERE id_pengadaan=%s AND status='disetujui'", i).rowcount
        if n:
            for d in q("SELECT id_produk FROM detail_pengadaan WHERE id_pengadaan=%s", i):
                jml = int(request.form[f"d{d['id_produk']}"])
                run("UPDATE detail_pengadaan SET jumlah_diterima=%s WHERE id_pengadaan=%s AND id_produk=%s", jml, i, d["id_produk"])
                if jml > 0:
                    run("""UPDATE tugas_restock SET status='baru',id_petugas=NULL WHERE status='tertunda'
                           AND id_rak IN (SELECT id_rak FROM rak WHERE id_produk=%s)""", d["id_produk"])
    else:
        abort(404)
    if not n:
        flash("Status pengajuan sudah berubah.", "err"); return redirect(f"/pengadaan/{i}")
    log(f"Pengadaan {aksi}", baru=i); simpan("Tersimpan."); return redirect(f"/pengadaan/{i}")

# ---- laporan dan log ----
def data_laporan(jenis, a, b):
    if jenis == "stok":
        return (["Rak", "Produk", "Stok", "Status"], [[r["nama_rak"], r["nama_produk"], r["stok_terkini"], r["status_stok"]]
                for r in q("SELECT * FROM rak JOIN produk USING(id_produk) ORDER BY nama_rak")])
    if jenis == "restock":
        hanya(KG)
        return (["Rak", "Jumlah tugas", "Selesai", "Rata-rata menit"], [list(r.values()) for r in q(
            """SELECT nama_rak,COUNT(*),SUM(status='selesai'),ROUND(AVG(TIMESTAMPDIFF(MINUTE,waktu_dibuat,waktu_selesai)),1)
               FROM tugas_restock JOIN rak USING(id_rak) WHERE DATE(waktu_dibuat) BETWEEN %s AND %s GROUP BY id_rak,nama_rak""", a, b)])
    if jenis == "pengadaan":
        return (["No", "Tanggal", "Status", "Produk", "Diminta", "Diterima"], [list(r.values()) for r in q(
            """SELECT id_pengadaan,tgl_ajuan,status,nama_produk,jumlah_diminta,jumlah_diterima FROM pengadaan
               JOIN detail_pengadaan USING(id_pengadaan) JOIN produk USING(id_produk)
               WHERE tgl_ajuan BETWEEN %s AND %s ORDER BY id_pengadaan""", a, b)])
    abort(404)

@app.route("/laporan")
@peran(KG, SP)
def laporan():
    jenis = request.args.get("jenis", "stok")
    a = date.fromisoformat(request.args.get("awal") or date.today().replace(day=1).isoformat())
    b = date.fromisoformat(request.args.get("akhir") or date.today().isoformat())
    if a > b:
        flash("Tanggal awal tidak boleh melewati tanggal akhir.", "err"); return redirect("/laporan")
    cols, rows = data_laporan(jenis, a, b)
    if request.args.get("excel"):
        wb = Workbook(); ws = wb.active; ws.append(cols)
        for r in rows:
            ws.append(r)
        out = io.BytesIO(); wb.save(out); out.seek(0)
        return send_file(out, as_attachment=True, download_name=f"laporan_{jenis}.xlsx")
    opsi = [("stok", "Stok"), ("pengadaan", "Pengadaan")] + ([("restock", "Restock")] if g.user["peran"] == KG else [])
    f = form("Filter", [F("jenis", "Jenis", "select", jenis, opsi), F("awal", "Dari", "date", a), F("akhir", "Sampai", "date", b)], "Tampilkan")
    f["get"] = True
    info = f"Laporan {jenis} {tgl(a)} s.d. {tgl(b)}, dicetak {tgl(date.today())}. Total baris: {len(rows)}"
    if jenis == "stok":
        info += f". Total unit: {sum(r[2] for r in rows)}"
    f["extra"] = [("Excel", f"/laporan?jenis={jenis}&awal={a}&akhir={b}&excel=1")]
    return page("Laporan", cols, rows, [f], info=info)

@app.route("/riwayat")
@peran(KG)
def riwayat():
    rows = [[tgl(x["waktu"]), x["nama"], x["aktivitas"], x["nilai_lama"] or "-", x["nilai_baru"] or "-"] for x in
            q("SELECT l.*,u.nama FROM log_aktivitas l JOIN pengguna u USING(id_pengguna) ORDER BY id_log DESC LIMIT 200")]
    return page("Riwayat Aktivitas", ["Waktu", "Pengguna", "Aktivitas", "Lama", "Baru"], rows)

def penjadwal():
    while True:
        try:
            c = connect(); logic.cek_terputus(c.cursor()); c.commit(); c.close()
        except Exception as e:
            app.logger.warning("Penjadwal: %s", e)
        time.sleep(10)

if __name__ == "__main__":
    threading.Thread(target=penjadwal, daemon=True).start()
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))