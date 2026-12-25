"""Ringkasan hasil dalam bahasa sehari-hari, dan daftar posisi untuk Excel."""
import csv
import datetime as dt
import os
import numpy as np
import _jalur  # noqa: F401
import pengaturan as P

WIB = dt.timezone(dt.timedelta(hours=7))
BULAN = "Jan Feb Mar Apr Mei Jun Jul Agu Sep Okt Nov Des".split()


def tgl(ms, jam=True):
    t = dt.datetime.fromtimestamp(ms / 1000, WIB)
    return f"{t.day} {BULAN[t.month - 1]} {t.year}" + (f" {t:%H:%M}" if jam else "")


def koma(x, n=2, tanda=False):
    return f"{x:{'+' if tanda else ''}.{n}f}".replace(".", ",")


def angka(posisi):
    r = np.array([p["hasil_r"] for p in posisi], float)
    if not len(r):
        return None
    k = np.cumsum([p["hasil_persen"] for p in sorted(posisi, key=lambda p: p["waktu_keluar"])])
    return {"n": len(r), "menang": float((r > 0).mean() * 100), "rata": float(r.mean()),
            "ralat": float(2 * r.std(ddof=1) / len(r) ** 0.5) if len(r) > 1 else float("nan"),
            "persen": float(k[-1]), "turun": float((np.maximum.accumulate(np.r_[0, k]) - np.r_[0, k]).max())}


def putusan(a):
    if a is None or a["n"] < 30:
        return "DATA TERLALU SEDIKIT (kurang dari 30 posisi)"
    if a["rata"] - a["ralat"] > 0:
        return "ADA TANDA UNTUNG (tetap wajib paper trade dulu)"
    if a["rata"] + a["ralat"] < 0:
        return "RUGI. Jangan dipakai dengan uang asli"
    return "BELUM TERBUKTI UNTUNG. Hasilnya masih bisa karena kebetulan"


def baris(nama, a, persen=True):
    if a is None:
        return f"  {nama:<30}{0:>6}"
    return (f"  {nama:<30}{a['n']:>6}{koma(a['menang'], 0):>8}%{koma(a['rata'], 2, True):>9}R{'±' + koma(a['ralat']):>8}"
            + (f"{koma(a['persen'], 1, True):>9}%" if persen else ""))


KEPALA = f"  {'':<30}{'jumlah':>6}{'menang':>9}{'rata-rata':>10}{'ralat':>8}"


def kelompok(L, judul, posisi, kunci, urut=None):
    L += ["", judul, KEPALA]
    ada = {}
    for p in posisi:
        ada.setdefault(kunci(p), []).append(p)
    for k in (urut or sorted(ada, key=lambda k: -len(ada[k]))):
        if k in ada:
            L.append(baris(str(k), angka(ada[k]), False))


def buat(h):
    """h = hasil dari backtest.hitung()"""
    pos, semua = h["posisi"], h["semua"]
    a, hari = angka(pos), (h["akhir"] - h["mulai"]) / 86_400_000
    L = ["BACKTEST BOT PERPETUAL HYPERLIQUID (H4 / H1 / M15)", "=" * 60,
         f"Periode : {tgl(h['mulai'], False)} sampai {tgl(h['akhir'], False)} ({hari:.0f} hari)",
         f"Koin    : {h['jumlah_koin']} koin Hyperliquid", f"Biaya   : {koma(P.BIAYA * 100)}% buka-tutup, ditambah funding", ""]
    L += [f"KESIMPULAN: {putusan(a)}", ""]
    if a:
        L += [f"  Posisi            : {a['n']} ({koma(a['n'] / hari * 7, 1)} per minggu)",
              f"  Menang            : {koma(a['menang'], 0)}%",
              f"  Rata-rata         : {koma(a['rata'], 3, True)}R per posisi (ralat ±{koma(a['ralat'], 3)})",
              f"  Total             : {koma(a['persen'], 1, True)}% modal",
              f"  Penurunan terdalam: -{koma(a['turun'], 1)}% modal",
              f"  Funding           : {koma(np.mean([p['biaya_funding'] for p in pos]) * 100, 4, True)}% rata-rata per posisi (plus = kamu yang bayar)"]
        alasan = {}
        for p in pos:
            alasan[p["alasan"]] = alasan.get(p["alasan"], 0) + 1
        L.append("  Ditutup karena    : " + ", ".join(f"{k} {v}" for k, v in sorted(alasan.items(), key=lambda x: -x[1])))
    L += ["", "Arti R: 1R = jarak dari harga masuk ke SL. Rata-rata harus di atas 0 DAN lebih besar dari ralatnya.",
          "", "KALAU KEADAANNYA BERBEDA (aturan sama, dihitung ulang)", KEPALA + f"{'total':>10}"]
    L += [baris(n, angka(x)) for n, x in h["variasi"]]
    L += ["", "PER GRADE", KEPALA + f"{'total':>10}"]
    L += [baris("Grade " + g, angka([p for p in pos if p["grade"] == g])) for g in P.GRADE]
    L += ["", "PER BULAN", KEPALA + f"{'total':>10}"]
    bulan = {}
    for p in pos:
        t = dt.datetime.fromtimestamp(p["waktu_masuk"] / 1000, WIB)
        bulan.setdefault((t.year, t.month), []).append(p)
    L += [baris(f"{BULAN[m - 1]} {y}", angka(x)) for (y, m), x in sorted(bulan.items())]
    L += ["", "-" * 60, f"Bagian di bawah memakai SEMUA sinyal yang lolos (tanpa batas {P.POSISI_MAKS} posisi), supaya datanya lebih banyak."]
    kelompok(L, "PER ARAH", semua, lambda p: p["arah"])
    kelompok(L, "PER POLA", semua, lambda p: p["pola"])
    kelompok(L, "PERSIS FOTO ATAU KEBALIKANNYA", semua, lambda p: "Tanpa pola jelas" if p["br"]["pola"] is None else
             "Versi kebalikan" if p["kebalikan"] else "Persis arah di foto")
    kelompok(L, "PER VOLUME HYPERLIQUID", semua, lambda p: "$10-20 juta" if p["volume24"] < P.VOLUME_BATAS_LAPORAN else "Di atas $20 juta")
    kelompok(L, "PER TIMEFRAME TEMBUSAN", semua, lambda p: p["tf"].upper()[::-1])
    kelompok(L, "15 KOIN DENGAN SINYAL TERBANYAK", semua, lambda p: p["koin"],
             [k for k, _ in sorted(_hitung(semua).items(), key=lambda x: -x[1])[:15]])
    L += ["", "-" * 60, "KENAPA TEMBUSAN LAIN TIDAK JADI SINYAL"]
    L += [f"  {k:<34}{v:>8}" for k, v in sorted(h["catat"].items(), key=lambda x: -x[1])]
    L += ["", "YANG TIDAK BISA DIUJI", "  - Berita bahaya per koin dan spread 0,05% tidak punya data masa lalu.",
          "  - Candle dan funding memakai Binance Futures, jadi harga di Hyperliquid bisa sedikit berbeda."] + [f"  - {x}" for x in h["catatan"]]
    if h["tidak_ada"]:
        L.append(f"  - Tidak ada di Binance, jadi tidak ikut diuji: {', '.join(h['tidak_ada'])}")
    return "\n".join(L) + "\n"


def _hitung(semua):
    x = {}
    for p in semua:
        x[p["koin"]] = x.get(p["koin"], 0) + 1
    return x


def simpan_csv(posisi, path):
    """Pemisah titik koma dan angka koma, supaya langsung rapi di Excel Indonesia."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    n = lambda x: f"{x:.8g}".replace(".", ",")
    harga = lambda p, x: n(abs(x))
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow("Waktu sinyal (WIB);Koin;Arah;Grade;Skor;Pola;Timeframe;Masuk;SL;TP1;TP2;Risk/reward;Keluar;Waktu keluar (WIB);Alasan;"
                   "Hasil (R);Hasil (% modal);Volume tembus (x);Volume Hyperliquid (juta $)".split(";"))
        for p in posisi:
            w.writerow([tgl(p["waktu"]), p["koin"], p["arah"], p["grade"], n(p["skor"]), p["pola"], p["tf"].upper()[::-1],
                        *(harga(p, p[k]) for k in ("masuk", "sl", "tp1", "tp2")), koma(p["rr"]), harga(p, p["keluar"]), tgl(p["waktu_keluar"]),
                        p["alasan"], koma(p["hasil_r"]), koma(p["hasil_persen"], 3), koma(p["volume_x"], 1), koma(p["volume24"] / 1e6, 1)])
