"""
12 POLA DARI FOTO, ditambah versi kebalikannya (sudah disetujui).
Nama hanya diberikan kalau titik-titiknya memang bisa digambar di chart. Kalau tidak jelas, hasilnya None.
Rumusnya ditulis untuk arah NAIK. Untuk short, chart dibalik dulu di mesin.py, lalu namanya diterjemahkan di bawah ini.
"""
import numpy as np

T, O, H, L, C = range(5)
PERINGATAN = "TANPA POLA JELAS"
SHORT = {"Inverse Head and Shoulders": "Head and Shoulders", "Triple Bottom": "Triple Top", "Double Bottom": "Double Top",
         "Ascending Triangle": "Descending Triangle", "Falling Wedge": "Rising Wedge"}
ARAH_DI_FOTO = {"Rectangle": "SHORT", "Falling Wedge": "LONG", "Channel": "LONG", "Pennant": "LONG"}


def nama_untuk(pola, arah):
    if pola is None:
        return PERINGATAN
    return SHORT.get(pola, pola) if arah == "SHORT" else pola


def kebalikan(pola, arah):
    """True kalau arah tembusnya berlawanan dengan contoh di foto."""
    return ARAH_DI_FOTO.get(pola, arah) != arah


def zigzag(seg, amb):
    """Titik ayunan bergantian [(indeks, harga, 'H'/'L')]; ayunan yang lebih kecil dari amb diabaikan."""
    out, hi, lo, arah = [], 0, 0, 0
    for i in range(1, len(seg)):
        if seg[i, H] > seg[hi, H]:
            hi = i
        if seg[i, L] < seg[lo, L]:
            lo = i
        if arah >= 0 and seg[hi, H] - seg[i, L] >= amb and i > hi:
            out.append((hi, seg[hi, H], "H"))
            arah, lo = -1, i
        elif arah <= 0 and seg[i, H] - seg[lo, L] >= amb and i > lo:
            out.append((lo, seg[lo, L], "L"))
            arah, hi = 1, i
        if arah == 1 and seg[i, H] >= seg[hi, H]:
            hi = i
        if arah == -1 and seg[i, L] <= seg[lo, L]:
            lo = i
    return out


def bentuk(seg, level, rendah, sebelum=None):
    """(nama, titik) untuk base di bawah resistance datar, atau (None, None) kalau bentuknya tidak jelas."""
    h, n = level - rendah, len(seg)
    atas = lambda y: y >= level - 0.22 * h                            # puncak yang menempel di resistance
    sama = lambda x, y: abs(x - y) <= 0.14 * h
    dari_bawah = sebelum is not None and len(sebelum) >= 5 and sebelum[:, L].min() < rendah - 0.3 * h
    for amb in (0.6, 0.5, 0.4, 0.32, 0.25):
        z = zigzag(seg, amb * h)
        if z and z[-1][2] == "H":
            j = z[-1][0] + int(seg[z[-1][0]:, L].argmin())
            if j > z[-1][0]:
                z = z + [(j, seg[j, L], "L")]
        if len(z) < 3 or z[-1][2] != "L":
            continue
        if len(z) >= 5:
            l1, h1, l2, h2, l3 = z[-5:]
            jarak = min(l2[0] - l1[0], l3[0] - l2[0]) >= n * 0.1
            imbang = 0.4 < (l2[0] - l1[0]) / max(1, l3[0] - l2[0]) < 2.5
            if jarak and imbang and min(l1[1], l3[1]) >= l2[1] + 0.18 * h and sama(l1[1], l3[1]) \
                    and min(h1[1], h2[1]) >= level - 0.35 * h and l2[1] <= rendah + 0.08 * h:
                return "Inverse Head and Shoulders", z[-5:]
            if jarak and atas(h1[1]) and atas(h2[1]) and sama(l1[1], l2[1]) and sama(l2[1], l3[1]) and sama(l1[1], l3[1]):
                return "Triple Bottom", z[-5:]
            if jarak and atas(h1[1]) and atas(h2[1]) and l2[1] >= l1[1] + 0.1 * h and l3[1] >= l2[1] + 0.1 * h:
                return "Ascending Triangle", z[-5:]
        if len(z) >= 4:
            h1, l1, h2, l2 = z[-4:]
            if atas(h1[1]) and atas(h2[1]):
                if l2[1] >= l1[1] + 0.18 * h and l2[0] - l1[0] >= n * 0.12:
                    return "Ascending Triangle", z[-4:]
                if dari_bawah and sama(l1[1], l2[1]) and l2[0] - l1[0] >= n * 0.12:
                    return "Rectangle", z[-4:]
        l1, h1, l2 = z[-3:]
        if atas(h1[1]) and sama(l1[1], l2[1]) and min(l1[1], l2[1]) <= rendah + 0.1 * h and l2[0] - l1[0] >= n * 0.2 \
                and 0.35 < (h1[0] - l1[0]) / max(1, l2[0] - h1[0]) < 2.8:
            return "Double Bottom", z[-3:]
    return None, None


def _lembah(x, k):
    n, hasil = len(x), []
    for i in range(1, n):
        if x[i] <= x[max(0, i - k):i + k + 1].min() and (not hasil or i - hasil[-1] >= k + 1):
            hasil.append(i)
    return hasil


def bentuk_miring(seg, level, a):
    """seg = candle sejak puncak pertama garis turun. Garis bawahnya menentukan nama: Falling Wedge, Channel, atau Pennant."""
    hi, lo, n = seg[:, H], seg[:, L], len(seg)
    m = (level - hi[0]) / n
    bawah, terbaik = None, 0
    lembah = _lembah(lo, 3)
    for x in lembah:
        for y in lembah:
            if y - x < 0.35 * n:
                continue
            k = (lo[y] - lo[x]) / (y - x)
            garis = lo[x] + k * (np.arange(n) - x)
            if (lo[x:] - garis[x:]).min() < -0.35 * a:
                continue
            sentuh = sum(abs(lo[p] - garis[p]) <= 0.5 * a for p in lembah if p >= x)
            if sentuh > terbaik and garis[-1] < level - 0.3 * a:
                terbaik, bawah = sentuh, (x, float(lo[x]), float(k))
    if not bawah:
        return None, None
    r = bawah[2] / m                                                  # kemiringan garis bawah dibanding garis atas
    nama = "Channel" if 0.75 <= r <= 1.35 else "Falling Wedge" if 0.12 <= r < 0.75 else "Pennant" if r <= -0.12 else None
    return (nama, bawah) if nama else (None, None)
