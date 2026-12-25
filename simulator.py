"""Simulator 14 perangkat rak supermarket."""
import json
import time
import urllib.request

BASE_URL = "http://127.0.0.1:8000"

# (id_perangkat, kunci, berat_total_gram)
PERANGKAT = [
    ("PR0002", "smartrack002", 40000),  # Beras 8 sak
    ("PR0003", "smartrack003", 22000),  # Gula 22 pcs
    ("PR0004", "smartrack004", 3680),   # Minyak 4 pouch
    ("PR0005", "smartrack005", 15000),  # Tepung 15 pcs
    ("PR0006", "smartrack006", 18540),  # Susu UHT 18 kotak
    ("PR0007", "smartrack007", 2100),   # Kecap 3 botol
    ("PR0008", "smartrack008", 5000),   # Kopi 25 pcs
    ("PR0009", "smartrack009", 1200),   # Teh 12 kotak
    ("PR0010", "smartrack010", 0),      # Biskuit kosong
    ("PR0011", "smartrack011", 13440),  # Sabun cair 28 botol
    ("PR0012", "smartrack012", 950),    # Sampo 5 botol
    ("PR0013", "smartrack013", 12800),  # Deterjen 16 pcs
    ("PR0014", "smartrack014", 6400),   # Tisu 32 pcs
    ("PR0015", "smartrack015", 1710),   # Pasta gigi 9 pcs
]

def kirim(device_id, kunci, berat):
    payload = {"id_perangkat": device_id, "kunci": kunci, "berat": berat}
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        f"{BASE_URL}/ingest",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        print(device_id, "kirim", berat, "g ->", r.status)

if __name__ == "__main__":
    while True:
        for device_id, kunci, berat in PERANGKAT:
            try:
                kirim(device_id, kunci, berat)
            except Exception as e:
                print(device_id, "gagal:", e)
        print("--- satu putaran selesai, tunggu 10 detik ---")
        time.sleep(10)