"""
BACKTEST BOT PERPETUAL HYPERLIQUID
  python uji/backtest.py cek               tes koneksi ke Hyperliquid dan Binance
  python uji/backtest.py jalan             backtest 365 hari, semua koin
  python uji/backtest.py jalan --hari 90   periode lebih pendek
  python uji/backtest.py jalan --koin BTC,ETH,SOL
"""
import argparse
import os
import sys
import time
try:
    for _lib in ("numpy", "requests"):
        __import__(_lib)
except ImportError as x:
    sys.exit(f"Library '{x.name}' belum terpasang. Jalankan: python -m pip install -r requirements.txt")
import _jalur  # noqa: F401
import data_uji as D
import laporan as R
import mesin as E
import pengaturan as P
import simulasi as S


def catat(teks):
    print(f"[{time.strftime('%H:%M')}] {teks}", flush=True)


def hitung(bahan, mulai, akhir, tidak_ada=(), catatan=()):
    """bahan: koin -> {m5, funding, volume}. Semua angka di laporan berasal dari sini."""
    btc, alasan, sinyal = E.gabung(bahan["BTC"]["m5"], P.TF_BESAR), {}, []
    for n, k in enumerate(bahan):
        sinyal += E.sinyal_koin(k, bahan[k]["m5"], btc, alasan, mulai)
        if (n + 1) % 10 == 0:
            catat(f"    {n + 1}/{len(bahan)} koin dianalisis")
    alasan.pop("lolos grade", None)
    alasan.pop("tembusan sah", None)
    candle = S.Candle(lambda k: bahan[k]["m5"])
    fund = {k: S.Funding(x["funding"]) for k, x in bahan.items()}
    vol = {k: S.VolumeHarian(x["volume"]) for k, x in bahan.items()}
    sinyal = S.saring(sinyal, fund, vol, alasan)
    simpan = {}

    def uji(**a):
        return S.simulasi(sinyal, candle, fund, _simpan=simpan, **a)
    utama = S.simulasi(sinyal, candle, fund, catat=alasan, _simpan=simpan)
    tengah = (mulai + akhir) / 2
    variasi = [("Aturan utama", utama), ("SL tidak dipindah setelah TP1", uji(bep=False)), ("Kamu telat masuk 15 menit", uji(telat=3)), ("Kamu telat masuk 1 jam", uji(telat=12)),
               ("Tanpa biaya (hanya pembanding)", uji(biaya=0.0)), ("Biaya 0,09% (tanpa selisih)", uji(biaya=0.0009)), ("Biaya 0,25% (lebih mahal)", uji(biaya=0.0025)),
               ("Paruh pertama periode", [p for p in utama if p["waktu"] < tengah]), ("Paruh kedua periode", [p for p in utama if p["waktu"] >= tengah])]
    semua = []
    for s in sinyal:                                                  # tiap sinyal dihitung sendiri-sendiri, tanpa kuota
        semua += S.simulasi([s], candle, fund, _simpan=simpan)
    return {"posisi": utama, "semua": semua, "variasi": variasi, "catat": alasan, "mulai": mulai, "akhir": akhir,
            "jumlah_koin": len(bahan), "tidak_ada": list(tidak_ada), "catatan": list(catatan)}


def simpan_hasil(h, folder=P.HASIL):
    teks = R.buat(h)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "ringkasan.txt"), "w", encoding="utf-8-sig") as f:
        f.write(teks)
    R.simpan_csv(h["posisi"], os.path.join(folder, "posisi.csv"))
    R.simpan_csv(sorted(h["semua"], key=lambda p: p["waktu"]), os.path.join(folder, "semua_sinyal.csv"))
    return teks


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("perintah", choices=["cek", "jalan"])
    a.add_argument("--hari", type=int, default=365)
    a.add_argument("--koin", default="")
    x = a.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if x.perintah == "cek":
        print("Mengecek sumber data...")
        ok = D.cek_koneksi()
        print("\nSiap. Lanjutkan dengan: python uji/backtest.py jalan" if ok else "\nBelum siap. Coba ganti jaringan, misalnya hotspot HP.")
        return 0 if ok else 1
    try:
        bahan, mulai, akhir, tidak_ada = D.siapkan(x.hari, {k.strip().upper() for k in x.koin.split(",") if k.strip()}, catat)
        catat("3/3 Menganalisis...")
        teks = simpan_hasil(hitung(bahan, mulai, akhir, tidak_ada))
    except D.GagalAmbil as z:
        print(f"\nBerhenti: {z}\nYang sudah terunduh tetap tersimpan. Jalankan lagi perintah yang sama untuk melanjutkan.")
        return 1
    except KeyboardInterrupt:
        print("\nDihentikan. Yang sudah terunduh tetap tersimpan.")
        return 1
    print("\n" + teks + f"\nTersimpan di folder: {P.HASIL}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
