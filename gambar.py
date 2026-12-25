"""
GAMBAR SINYAL: chart candle, bentuk pola, kotak hijau (TP), kotak merah (SL), harga, persentase, dan risk/reward.
Tampilannya mengikuti contoh yang sudah disetujui. Memakai Pillow saja, tanpa browser atau internet.
"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import data as D
import mesin as E
import pengaturan as P
import pesan as M
import pola as L

T, O, H, Lo, C = range(5)
S, W, HT = 2, 1200, 1200                                              # digambar 2x lalu diperkecil supaya halus
NAIK, TURUN, BIRU, HITAM, ABU = (38, 166, 154), (239, 83, 80), (41, 98, 255), (19, 23, 34), (107, 114, 128)
HIJAU, MERAH, MERAH_TEBAL, GARIS = (8, 153, 129), (229, 57, 53), (220, 0, 0), (209, 213, 219)
WARNA_ARAH = {"LONG": (22, 163, 74), "SHORT": (220, 38, 38)}
X0, X1, Y0, Y1 = 44, 1070, 190, 1090                                  # area chart
_font = {}


def F(ukuran, tebal="Medium"):
    if (ukuran, tebal) not in _font:
        _font[ukuran, tebal] = ImageFont.truetype(os.path.join(P.FOLDER, "font", f"Inter-{tebal}.otf"), int(ukuran * S))
    return _font[ukuran, tebal]


class Kanvas:
    def __init__(s, d, mulai, kanan, bawah, atas):
        s.d, s.a0, s.n, s.kanan = d, mulai, len(d) - mulai, kanan
        m = (atas - bawah) * 0.10
        s.lo, s.hi = bawah - m, atas + m
        s.im = Image.new("RGB", (W * S, HT * S), "white")
        s.dr = ImageDraw.Draw(s.im, "RGBA")

    def X(s, i):
        return (X0 + (i - s.a0 + 0.5) / (s.n + s.kanan) * (X1 - X0)) * S

    def Y(s, y):
        return (Y1 - (y - s.lo) / (s.hi - s.lo) * (Y1 - Y0)) * S

    def I(s, ms):
        return float(np.interp(ms, s.d[:, T], np.arange(len(s.d))))

    def teks(s, x, y, t, f, warna=HITAM, jangkar="ls"):
        s.dr.text((x * S, y * S), t, font=f, fill=warna, anchor=jangkar)

    def garis(s, titik, warna, w):
        s.dr.line(titik, fill=warna, width=int(w * S), joint="curve")

    def label(s, x, y, t, warna=BIRU, jangkar="lm", f=None):
        """Tulisan dengan tepi putih supaya terbaca di atas candle, digeser kalau keluar dari chart."""
        f = f or F(24, "SemiBold")
        b = s.dr.textbbox((x, y), t, font=f, anchor=jangkar)
        x += min(0, (X1 - 2) * S - b[2]) + max(0, 26 * S - b[0])
        y = min(max(y, (Y0 - 6) * S), (Y1 - 14) * S)
        s.dr.text((x, y), t, font=f, fill=warna, anchor=jangkar, stroke_width=int(3.5 * S), stroke_fill="white")

    def candle(s):
        lebar = (X1 - X0) / (s.n + s.kanan)
        bw = max(1.5, lebar * 0.66) * S
        for i in range(s.a0, len(s.d)):
            o, h, l, c = s.d[i, 1:5]
            warna, x = NAIK if c >= o else TURUN, s.X(i)
            s.dr.line([(x, s.Y(h)), (x, s.Y(l))], fill=warna, width=max(S, int(1.6 * S)))
            ya, yb = s.Y(max(o, c)), s.Y(min(o, c))
            s.dr.rectangle([x - bw / 2, ya, x + bw / 2, max(yb, ya + 1.5 * S)], fill=warna)

    def tanggal(s):
        """Tanggal ditulis di candle pertama tiap hari (WIB). Kalau harinya terlalu sedikit, jam ikut ditulis."""
        s.garis([(24 * S, Y1 * S), (X1 * S, Y1 * S)], GARIS, 1)
        hari = [i for i in range(s.a0 + 1, len(s.d)) if M.wib(s.d[i, T]).date() != M.wib(s.d[i - 1, T]).date()]
        jam = len(hari) < 3
        pilih, jarak, akhir = range(s.a0, len(s.d)) if jam else hari, 150 if jam else 100, -999
        for i in pilih:
            t, x = M.wib(s.d[i, T]), s.X(i) / S
            if x - akhir >= jarak and x > X0 + 40 and (not jam or t.hour % 4 == 0):
                s.dr.text((x * S, (Y1 + 10) * S), f"{t:%d/%m}" + (f" {t:%H.%M}" if jam else ""), font=F(19), fill=ABU, anchor="ma")
                akhir = x

    def tanda_harga(s, daftar):
        """Kotak harga berwarna di kanan. Kalau terlalu rapat, digeser supaya tidak bertumpuk."""
        daftar = sorted(((s.Y(h), h, w) for h, w in daftar), key=lambda t: t[0])
        ys = [t[0] for t in daftar]
        for k in range(1, len(ys)):
            ys[k] = max(ys[k], ys[k - 1] + 38 * S)
        for y, (_, h, warna) in zip(ys, daftar):
            t, u = M.harga(h), 22
            while s.dr.textlength(t, font=F(u, "SemiBold")) > 100 * S and u > 12:
                u -= 1
            s.dr.rounded_rectangle([1078 * S, y - 17 * S, 1190 * S, y + 17 * S], 4 * S, fill=warna)
            s.dr.text((1134 * S, y), t, font=F(u, "SemiBold"), fill="white", anchor="mm")


def bentuk_gambar(br, d, arah):
    """Titik pola dari mesin (SHORT masih terbalik) -> garis dengan waktu dan harga asli, supaya bisa disimpan di catatan bot."""
    g, i, w = 1 if arah == "LONG" else -1, br["i"], br["panjang"]
    a = i - w
    ms = lambda j: float(d[max(0, min(len(d) - 1, int(j))), T])
    seg, level = d[a:i], br["level"]
    x = {"tembus": ms(i), "mulai": ms(a), "level": float(g * level), "miring": bool(br["miring"]), "titik": [], "bawah": None, "atas": None, "bahu": []}
    nama, titik = br["pola"], br["titik"]
    if br["miring"]:
        x["atas"] = [[ms(a), float(g * seg[0, H])], [ms(i), float(g * level)]]
        if titik:
            k0, y, m = titik
            x["bawah"] = [[ms(a + k0), float(g * y)], [ms(i), float(g * (y + m * (w - k0)))]]
        return x
    if titik:
        puncak = [t[0] for t in titik if t[2] == "H"]
    else:                                                              # tanpa pola: garis dimulai dari pertama kali level itu diuji
        puncak = [q for q in E.pivot(seg[:, H], 2) if seg[q, H] >= level - P.TOLERANSI_SENTUHAN_ATR * br["atr"]] or [int(seg[:, H].argmax())]
    x["atas"] = [[ms(a + max(0, min(puncak or [titik[0][0]]) - max(3, w // 14))), float(g * level)], [ms(i), float(g * level)]]
    if titik:
        lembah = [t for t in titik if t[2] == "L"]
        if nama == "Ascending Triangle":
            j, y = lembah[0][0], lembah[0][1]
            m = min((t[1] - y) / (t[0] - j) for t in lembah[1:])
            z = lembah[-1][0]                                          # garis berhenti di titik harga mulai jatuh ke bawahnya
            while z < w - 1 and y + m * (z + 1 - j) <= seg[z + 1, Lo] + 0.3 * br["atr"]:
                z += 1
            z = w if z == w - 1 else z
            x["bawah"] = [[ms(a + j), float(g * y)], [ms(a + z), float(g * (y + m * (z - j)))]]
        elif nama in ("Double Bottom", "Triple Bottom", "Rectangle"):
            y = min(t[1] for t in lembah)
            x["bawah"] = [[ms(a + max(0, lembah[0][0] - max(3, w // 14))), float(g * y)], [ms(min(i, a + lembah[-1][0] + max(3, w // 9))), float(g * y)]]
        elif nama == "Inverse Head and Shoulders":
            x["bahu"] = [[ms(a + t[0]), float(g * t[1]), n] for t, n in zip(lembah, ("Bahu kiri", "Kepala", "Bahu kanan"))]
        if titik[0][2] == "L" and titik[0][0] > 2:                     # jalur dimulai dari puncak sebelum lembah pertama
            j = max(0, titik[0][0] - max(6, w // 5))
            k = j + int(seg[j:titik[0][0], H].argmax())
            titik = [(k, seg[k, H], "H")] + list(titik)
        x["titik"] = [[ms(a + t[0]), float(g * t[1])] for t in titik]
    return x


def sinyal(p, x, d, path):
    """p = catatan posisi, x = bentuk_gambar(), d = candle timeframe breakout-nya (harga asli) yang sudah ditutup."""
    g = 1 if p["arah"] == "LONG" else -1
    i = int(np.searchsorted(d[:, T], x["tembus"]))
    mulai = max(0, int(np.searchsorted(d[:, T], x["mulai"])) - 8)
    v = d[mulai:]
    kunci = [p["tp2"], p["sl"]] + [t[1] for k in ("atas", "bawah") for t in x[k] or []]
    k = Kanvas(d, mulai, max(12, int(len(v) * 0.42)), min(v[:, Lo].min(), *kunci), max(v[:, H].max(), *kunci))
    tf = M.TF[p["tf"]]
    k.teks(28, 66, f"{D.tanpa_bursa(p['koin'])}/USDT PERP", F(46, "Bold"))
    k.teks(30, 108, ("OKX · " if D.dari_okx(p["koin"]) else "") + f"{tf} · Entry M15 · {M.tgl(p['waktu'], jam=True, tahun=True)}", F(24), ABU)
    tanpa = p["pola"] == L.PERINGATAN
    k.teks(30, 154, "TANPA POLA JELAS" if tanpa else "Pola: " + p["pola"], F(35, "Bold"), MERAH_TEBAL if tanpa or g < 0 else BIRU)
    pil = f"{p['arah']} · GRADE {p['grade']}"
    lebar = k.dr.textlength(pil, font=F(32, "Bold")) / S + 44
    k.dr.rounded_rectangle([(1176 - lebar) * S, 24 * S, 1176 * S, 86 * S], 8 * S, fill=WARNA_ARAH[p["arah"]])
    k.dr.text(((1176 - lebar / 2) * S, 55 * S), pil, font=F(32, "Bold"), fill="white", anchor="mm")
    k.teks(30, 1176, ("" if P.MODE == "live" else "PAPER TRADE  ·  ") + "Alat bantu analisis, bukan nasihat keuangan", F(22), ABU)
    k.tanggal()
    xa, xb = k.X(len(d) - 1) + (X1 - X0) / (k.n + k.kanan) * S * 0.7, X1 * S
    ya = {j: k.Y(p[j]) for j in ("tp2", "tp1", "entry", "sl")}
    for j, warna in (("tp2", NAIK), ("sl", TURUN)):
        k.dr.rectangle([xa, min(ya[j], ya["entry"]), xb, max(ya[j], ya["entry"])], fill=(*warna, 58))
    k.candle()
    # garis pola
    utama, lawan = ("Resistance", "Support") if g > 0 else ("Support", "Resistance")
    xy = lambda t: (k.X(k.I(t[0])), k.Y(t[1]))
    (ax, ay), (bx, by) = map(xy, x["atas"])
    k.garis([(ax, ay), (xa, by) if not x["miring"] else (bx, by)], BIRU, 5)
    if x["bawah"]:
        k.garis([xy(t) for t in x["bawah"]], BIRU, 5)
    if x["titik"]:
        k.garis([xy(t) for t in x["titik"]] + [(k.X(i), k.Y(x["level"]))], HITAM, 3.5)
    f = F(24, "SemiBold")

    def di_garis(titik, x0, x1):
        """Tinggi garis di antara x0 dan x1, yang paling dekat ke sisi luar pola."""
        (p0, q0), (p1, q1) = titik
        return [q0 + (q1 - q0) * (min(max(z, p0), p1) - p0) / max(1, p1 - p0) for z in (x0, x1)]

    luar = min if g > 0 else max
    if k.X(i) - ax > k.dr.textlength(utama + "Breakdown", font=f) + 60 * S:
        k.label(ax + 4 * S, luar(di_garis([(ax, ay), (bx, by)], ax, ax + k.dr.textlength(utama, font=f))) - g * 24 * S, utama)
    else:                                                              # garisnya pendek: tulisan ditaruh di kirinya supaya tidak menimpa "Breakout"
        k.label(ax - 8 * S, ay, utama, BIRU, "rm")
    if x["bawah"]:
        q = [xy(t) for t in x["bawah"]]
        dalam = max if g > 0 else min
        k.label(q[0][0] + 4 * S, dalam(di_garis(q, q[0][0], q[0][0] + k.dr.textlength(lawan, font=f))) + g * 28 * S, lawan)
    for t, y, nama in x["bahu"]:
        k.label(k.X(k.I(t)), k.Y(y) + g * 28 * S, nama, HITAM, "mm")
    cx, cy, r = k.X(i), k.Y(x["level"]), 18 * S
    k.dr.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 0, 0), width=5 * S)
    nama = "Breakout" if g > 0 else "Breakdown"
    y = cy - g * 52 * S
    if x["miring"]:                                                    # garisnya miring: tulisan ditaruh di luar garis supaya tidak tertimpa
        z = luar(di_garis([(ax, ay), (bx, by)], cx - 30 * S - k.dr.textlength(nama, font=f), cx - 30 * S)) - g * 26 * S
        y = luar(y, max(cy - 150 * S, min(cy + 150 * S, z)))
    k.label(cx - 30 * S, y, nama, MERAH_TEBAL, "rm")
    # kotak TP dan SL
    ubah = lambda j: M.persen((p[j] / p["entry"] - 1) * 100)
    tengah = (xa + xb) / 2
    for j, warna, nama, geser in (("tp2", HIJAU, "TP2", -g), ("tp1", HIJAU, "TP1", -g), ("sl", MERAH, "SL", g)):
        if j == "tp1":
            z = xa
            while z < xb:
                k.garis([(z, ya[j]), (min(z + 10 * S, xb), ya[j])], warna, 3)
                z += 17 * S
        else:
            k.garis([(xa, ya[j]), (xb, ya[j])], warna, 3)
        k.label(tengah, ya[j] + geser * 22 * S, f"{nama} {ubah(j)}", warna, "mm", f)
    k.garis([(xa, ya["entry"]), (xb, ya["entry"])], HITAM, 3)
    if abs(ya["entry"] - ya["tp1"]) > 78 * S:
        k.label(tengah, ya["entry"] - g * 24 * S, f"Entry · R/R 1 : {M.angka(p['rr'])}", HITAM, "mm", f)
    k.tanda_harga([(p["tp2"], HIJAU), (p["tp1"], HIJAU), (p["entry"], HITAM), (p["sl"], MERAH)])
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    k.im.resize((W, HT), Image.LANCZOS).save(path)
    return path


def contoh(path, arah="LONG"):
    """Gambar tes dengan harga buatan, untuk memastikan gambar bisa dibuat dan dikirim."""
    n = 62
    t = np.arange(n)
    c = np.interp(t, [0, 6, 16, 27, 40, 60, 61], [97, 99, 90, 99, 94, 98.8, 100.4]) + 0.25 * np.sin(t * 1.7)
    o = np.r_[c[0], c[:-1]]
    d = np.c_[1_767_225_600_000 + t * 3_600_000.0, o, np.maximum(o, c) + 0.3, np.minimum(o, c) - 0.3, c, np.ones(n)]
    seg = d[1:61]
    level, rendah = seg[:, H].max(), seg[:, Lo].min()
    nama, titik = L.bentuk(seg, level, rendah)
    br = {"i": 61, "panjang": 60, "level": level, "pola": nama, "titik": titik, "miring": False, "atr": 1.0}
    g = 1 if arah == "LONG" else -1
    x = bentuk_gambar(br, d, arah)
    if g < 0:                                                         # contoh short: chart dibalik di sekitar harga 97
        cermin = lambda y: 194 - abs(y)
        d[:, 1:5] = 194 - d[:, [1, 3, 2, 4]]
        for k in ("atas", "bawah", "titik"):
            x[k] = [[a, cermin(y)] for a, y in x[k] or []]
        x["level"] = cermin(x["level"])
    masuk = float(d[-1, C])
    p = {"koin": "CONTOH", "arah": arah, "grade": "A", "pola": L.nama_untuk(nama, arah), "tf": "1h", "waktu": int(d[-1, T] + 3_600_000), "entry": masuk,
         "sl": masuk - g * 2.0, "tp1": masuk + g * 3.5, "tp2": masuk + g * 7.0, "rr": 3.1}
    return sinyal(p, x, d, path)
