"""
MESIN SINYAL. Hanya memakai candle yang SUDAH DITUTUP.
SHORT dihitung dengan membalik chart atas-bawah, jadi rumus long dan short pasti sama.
Format candle: numpy array kolom [waktu_buka_ms, open, high, low, close, volume_usd]
"""
import numpy as np
import pengaturan as P
import pola as L

T, O, H, Lo, C, V = range(6)
MS = {"5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000}
JAM = 3_600_000


# ------------------------------------------------------------------ dasar
def gabung(m5, tf):
    """Candle M5 -> M15/H1/H4. Candle yang bagiannya tidak lengkap dibuang."""
    n, k = MS[tf] // MS["5m"], (m5[:, T] // MS[tf]).astype(np.int64)
    mulai = np.r_[0, np.flatnonzero(np.diff(k)) + 1]
    akhir = np.r_[mulai[1:], len(m5)] - 1
    x = np.c_[k[mulai] * float(MS[tf]), m5[mulai, O], np.maximum.reduceat(m5[:, H], mulai), np.minimum.reduceat(m5[:, Lo], mulai),
              m5[akhir, C], np.add.reduceat(m5[:, V], mulai)]
    return x[akhir - mulai + 1 == n]


def balik(d):
    m = d.copy()
    m[:, O], m[:, H], m[:, Lo], m[:, C] = -d[:, O], -d[:, Lo], -d[:, H], -d[:, C]
    return m


def ema(x, n):
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        a, e = 2.0 / (n + 1), float(np.mean(x[:n]))
        out[n - 1] = e
        for i in range(n, len(x)):
            e += a * (x[i] - e)
            out[i] = e
    return out


def atr(d, n=P.ATR_PERIODE):
    out = np.full(len(d), np.nan)
    if len(d) > n:
        pc = np.r_[d[0, C], d[:-1, C]]
        tr = np.maximum(d[:, H] - d[:, Lo], np.maximum(abs(d[:, H] - pc), abs(d[:, Lo] - pc)))
        e = float(tr[1:n + 1].mean())
        out[n] = e
        for i in range(n + 1, len(d)):
            e += (tr[i] - e) / n
            out[i] = e
    return out


def rasio_volume(d, n=P.VOLUME_RATA_CANDLE):
    out = np.full(len(d), np.nan)
    if len(d) > n:
        cs = np.r_[0.0, np.cumsum(d[:, V])]
        out[n:] = d[n:, V] / np.maximum((cs[n:-1] - cs[:-n - 1]) / n, 1e-9)
    return out


def pivot(x, k, atas=True):
    """Indeks puncak/lembah lokal (k candle kiri-kanan) di dalam potongan x."""
    y = x if atas else -x
    b = np.r_[np.full(k, -np.inf), y, np.full(k, -np.inf)]
    hasil = []
    for i in np.flatnonzero(y >= np.lib.stride_tricks.sliding_window_view(b, 2 * k + 1).max(axis=1)):
        if not hasil or i - hasil[-1] >= k + 1:
            hasil.append(int(i))
    return hasil


# ------------------------------------------------------------------ arah H4
def arah_besar(d):
    """Untuk tiap candle H4 yang sudah ditutup: apakah bias-nya naik, beserta bahan skornya."""
    c, k = d[:, C], P.PIVOT_ARAH
    e, a, n = ema(c, P.EMA_BIAS), atr(d), len(d)
    dasar = np.full((n, 2), np.nan)                                   # dua low terakhir yang sudah sah: [terbaru, sebelumnya]
    puncak = np.full((n, 2), np.nan)
    for kolom, sumbu, atas in ((dasar, Lo, False), (puncak, H, True)):
        akhir = [np.nan, np.nan]
        tanda = {p + k: d[p, sumbu] for p in pivot(d[:, sumbu], k, atas) if p + k < n}
        for i in range(n):
            if i in tanda:
                akhir = [tanda[i], akhir[0]]
            kolom[i] = akhir
    low_naik = (dasar[:, 0] > dasar[:, 1]) & (c > dasar[:, 0])
    lalu = np.r_[np.full(10, np.nan), e[:-10]] if n > 10 else np.full(n, np.nan)
    with np.errstate(invalid="ignore"):
        return {"t": d[:, T] + MS[P.TF_BESAR], "c": c, "naik": (c > e) & low_naik, "di_atas": c > e, "ema_naik": e > lalu,
                "ema": e, "high_naik": puncak[:, 0] > puncak[:, 1], "jarak": (c - e) / a}


# ------------------------------------------------------------------ tembus level
def cari_tembus(d, tf, boleh):
    """
    Candle yang DITUTUP melewati level dengan volume >= 1,5x. boleh[i] = arah H4 mendukung (mempercepat hitungan saja).
    Dari beberapa panjang pola, yang bentuknya jelas didahulukan.
    """
    A, rv, jendela = atr(d), rasio_volume(d), P.JENDELA[tf]
    w0, hasil = jendela[0], []
    if len(d) < w0 + 30:
        return []
    puncak = np.r_[np.full(w0, np.nan), np.lib.stride_tricks.sliding_window_view(d[:, H], w0).max(axis=1)[:-1]]
    with np.errstate(invalid="ignore"):
        kuat = (rv >= P.VOLUME_TEMBUS_MIN) & (d[:, C] > d[:, O]) & boleh & np.isfinite(A)
        datar = kuat & (d[:, C] > puncak)
    for i in np.flatnonzero(kuat):
        i, a = int(i), A[i - 1]
        if not np.isfinite(a) or a <= 0:
            continue
        x = _datar(d, tf, i, a, jendela) if datar[i] else None
        x = x or _miring(d, tf, i, a)
        if x:
            rentang = d[i, H] - d[i, Lo]
            x.update(i=i, tf=tf, tutup=float(d[i, T] + MS[tf]), close=float(d[i, C]), volume_x=float(rv[i]), atr=float(a),
                     posisi_close=float((d[i, C] - d[i, Lo]) / rentang) if rentang > 0 else 1.0,
                     jauh=float((d[i, C] - x["level"]) / a))
            hasil.append(x)
    return hasil


def _datar(d, tf, i, a, jendela):
    terbaik = None
    for w in jendela:
        if i - w < 0:
            break
        seg = d[i - w:i]
        level, rendah = seg[:, H].max(), seg[:, Lo].min()
        if d[i, C] <= level + P.TEMBUS_MIN_ATR * a:
            break
        tinggi = level - rendah
        if d[i - 1, C] > level or tinggi < P.TINGGI_MIN_ATR * a or tinggi / abs(level) > P.KEDALAMAN_MAKS[tf]:
            continue
        sentuh = sum(seg[p, H] >= level - P.TOLERANSI_SENTUHAN_ATR * a for p in pivot(seg[:, H], 2))
        if sentuh < P.SENTUHAN_MIN:
            continue
        nama, titik = L.bentuk(seg, level, rendah, d[max(0, i - w - 20):i - w])
        mutu = (nama is not None, min(sentuh, 4) + jendela.index(w) * 0.5)
        if terbaik is None or mutu > terbaik["mutu"]:
            terbaik = {"mutu": mutu, "level": float(level), "rendah": float(rendah), "tinggi": float(tinggi), "panjang": w,
                       "sentuhan": int(sentuh), "pola": nama, "titik": titik, "miring": False}
    return terbaik


def _miring(d, tf, i, a):
    """Resistance menurun dengan minimal 3 puncak di satu garis: Wedge, Channel, atau Pennant."""
    terbaik = None
    for w in P.JENDELA_MIRING[tf]:
        if i - w < 0:
            break
        hi = d[i - w:i, H]
        pv = [p for p in pivot(hi, 3) if p <= w - 3]
        if len(pv) < 3:
            continue
        p0 = max(pv[:max(1, len(pv) // 2)], key=lambda p: hi[p])
        for p1 in reversed(pv):
            if p1 - p0 < w * 0.35:
                break
            m = (hi[p1] - hi[p0]) / (p1 - p0)
            if m >= 0 or (hi[p0:] - (hi[p0] + m * np.arange(w - p0))).max() > 0.35 * a:
                continue
            sentuh = sum(abs(hi[p] - (hi[p0] + m * (p - p0))) <= 0.5 * a for p in pv if p >= p0)
            level, rendah = float(hi[p0] + m * (w - p0)), float(d[i - w + p0:i, Lo].min())
            if sentuh >= 3 and -m * (w - p0) >= 1.5 * a and d[i - 1, C] <= level < d[i, C] - P.TEMBUS_MIN_ATR * a \
                    and level - rendah >= a and (terbaik is None or sentuh > terbaik["sentuhan"]):
                nama, garis = L.bentuk_miring(d[i - (w - p0):i], level, a)
                terbaik = {"level": level, "rendah": rendah, "tinggi": float(max(level - rendah, (hi[p0:].max() - rendah) * 0.618)),
                           "panjang": int(w - p0), "sentuhan": int(sentuh), "pola": nama, "titik": garis, "miring": True}
                break
    return terbaik


# ------------------------------------------------------------------ entry M15
def cari_entry(me, br, atr_h1):
    """Tunggu retest maksimal 6 jam, lalu candle M15 yang memantul. Hasil: (indeks candle konfirmasi, ujung retest) atau alasan gagal."""
    a, level = atr_h1, br["level"]
    j0 = int(np.searchsorted(me[:, T], br["tutup"]))
    sentuh, ujung, vol = False, np.inf, []
    for j in range(j0, min(len(me), j0 + P.RETEST_MAKS_CANDLE)):
        c = me[j]
        if c[C] < level - P.RETEST_GAGAL_ATR * a:
            return "tembusan gagal"
        sentuh = sentuh or c[Lo] <= level + P.RETEST_DEKAT_ATR * a
        if sentuh:
            ujung = min(ujung, c[Lo])
            vol.append(c[V])
            if c[C] > c[O] and c[C] > level and c[C] > me[j - 1, H]:
                return j, float(ujung), float(np.mean(vol[:-1])) if len(vol) > 1 else float(c[V])
    return "tidak ada konfirmasi" if sentuh else "tidak ada retest"


# ------------------------------------------------------------------ skor 0-100
def hitung_skor(br, h, ih, b, ib, kuat24, konfirmasi, ujung, atr_h1, vol_retest, vol_tembus):
    """Arah H4 25, BTC 15, tembusan 25, pola 15, retest & konfirmasi 20."""
    s = {}
    jarak = h["jarak"][ih]
    s["arah"] = 8 * bool(h["ema_naik"][ih]) + 9 * bool(h["high_naik"][ih]) + (8 if 0.5 <= jarak <= 4 else 4 if jarak <= 6 else 0)
    s["btc"] = 4 * bool(b["ema_naik"][ib]) + 4 * bool(b["naik"][ib]) + 7 * bool(kuat24 > 0)
    v = br["volume_x"]
    s["tembusan"] = float(np.interp(v, [1.5, 2.0, 2.5, 3.5], [5, 9, 12, 15])) + 5 * (br["posisi_close"] >= 0.7) + 5 * (br["jauh"] <= 1.0)
    s["pola"] = 15 if br["pola"] else 5 if br["sentuhan"] >= 3 else 0
    rentang = konfirmasi[H] - konfirmasi[Lo]
    badan = (konfirmasi[C] - konfirmasi[O]) / rentang if rentang > 0 else 0
    s["retest"] = 6 * (vol_retest < vol_tembus) + 7 * (badan >= 0.6) + 7 * (ujung >= br["level"] - 0.25 * atr_h1)
    return sum(s.values()), s


def tentukan_grade(skor, rr, br, dua_tf):
    hasil = None
    for nama, g in P.GRADE.items():
        if skor >= g["skor"] and rr >= g["rr"] and br["volume_x"] >= g["volume"] and (br["pola"] or not g["pola"]) \
                and (dua_tf or not g["dua_tf"]):
            hasil = nama
    return hasil


# ------------------------------------------------------------------ semua sinyal satu koin
def saat(h, waktu):
    """Indeks candle arah (H4) terakhir yang sudah ditutup pada saat itu."""
    return np.searchsorted(h["t"], waktu, side="right") - 1


def nilai_entry(br, me, h, b, arah, dua_tf):
    """
    Satu tembusan -> calon sinyal, atau alasan kenapa belum/tidak jadi. Dipakai bot live DAN backtest.
    br: tembusan (dengan "atr_h1" = ATR H1 saat itu), me: candle entry, h/b: arah koin/BTC. SHORT: semuanya sudah dibalik.
    """
    r = cari_entry(me, br, br["atr_h1"])
    if isinstance(r, str):
        return r
    j, ujung, vol_retest = r
    waktu = float(me[j, T] + MS[P.TF_ENTRY])
    ih, ib = int(saat(h, waktu)), int(saat(b, waktu))
    if ib < 1 or ih < 1 or not h["naik"][ih]:
        return "arah H4 tidak mendukung"
    if not b["di_atas"][ib]:
        return "BTC berlawanan arah"
    sehari = 24 * JAM // MS[P.TF_BESAR]
    tanda = 1 if arah == "LONG" else -1
    kuat24 = tanda * (h["c"][ih] / h["c"][max(0, ih - sehari)] - b["c"][ib] / b["c"][max(0, ib - sehari)])
    jt = int(np.searchsorted(me[:, T], br["tutup"]))
    vol_tembus = float(me[max(0, jt - MS[br["tf"]] // MS[P.TF_ENTRY]):jt, V].mean())
    skor, rinci = hitung_skor(br, h, ih, b, ib, kuat24, me[j], ujung, br["atr_h1"], vol_retest, vol_tembus)
    return {"arah": arah, "waktu": waktu, "skor": round(float(skor), 1), "skor_asli": float(skor), "rinci": rinci,
            "pola": L.nama_untuk(br["pola"], arah), "kebalikan": L.kebalikan(br["pola"], arah), "tf": br["tf"], "volume_x": br["volume_x"],
            "dua_tf": dua_tf, "level": br["level"], "harga": float(me[j, C]), "ujung": ujung, "atr_h1": br["atr_h1"], "br": br,
            "kuat24": float(kuat24), "jarak_arah": float(tanda * (h["c"][ih] / h["ema"][ih] - 1)), "jarak_btc": float(tanda * (b["c"][ib] / b["ema"][ib] - 1))}


def ada_tembus_lain(waktu_lain, waktu):
    """H4 dan H1 sama-sama menembus dalam 48 jam terakhir."""
    return bool(((waktu_lain <= waktu) & (waktu_lain > waktu - P.DUA_TF_JAM * JAM)).any())


def boleh_tembus(h, b):
    """
    Candle H4 mana yang tembusannya layak dicatat: arah koin DAN BTC mendukung di candle itu atau dua candle H4 berikutnya
    (retest boleh ditunggu 6 jam, jadi arahnya boleh baru sah saat menunggu). Arahnya dicek lagi saat entry.
    """
    baik = h["naik"] & b["di_atas"][np.clip(saat(b, h["t"]), 0, None)]
    return baik | np.r_[baik[1:], False] | np.r_[baik[2:], False, False]


def calon_dari(dk, db, me, btc, arah, catat=None, mulai=0):
    """
    Semua tembusan yang sudah retest & terkonfirmasi. INI SATU-SATUNYA PINTU SINYAL, dipakai bot live dan backtest.
    dk/db/me: candle H1/H4/M15 koin, btc: candle H4 BTC, semuanya harga asli dan sudah ditutup. mulai: tembusan yang lebih lama diabaikan.
    """
    semua, kecil, besar = [], P.TF_KECIL, P.TF_BESAR
    if len(db) < 80 or len(dk) < 80 or len(btc) < 80:
        return semua
    if arah == "SHORT":
        dk, db, me, btc = balik(dk), balik(db), balik(me), balik(btc)
    h, b, A = arah_besar(db), arah_besar(btc), atr(dk)
    baik = boleh_tembus(h, b)
    tembus = []
    for tf, d in ((kecil, dk), (besar, db)):
        tutup = d[:, T] + MS[tf]
        k = saat(h, tutup)
        tembus += cari_tembus(d, tf, (k >= 0) & baik[np.clip(k, 0, None)] & (tutup >= mulai))
    waktu_tf = {tf: np.array(sorted(x["tutup"] for x in tembus if x["tf"] == tf)) for tf in (kecil, besar)}
    for br in tembus:
        br["atr_h1"] = float(A[int(np.searchsorted(dk[:, T] + MS[kecil], br["tutup"], side="right")) - 1])
        if not br["atr_h1"] > 0:
            continue
        _hitung(catat, "tembusan sah")
        c = nilai_entry(br, me, h, b, arah, False)
        if isinstance(c, str):
            _hitung(catat, c)
            continue
        c["dua_tf"] = ada_tembus_lain(waktu_tf[besar if br["tf"] == kecil else kecil], c["waktu"])
        semua.append(c)
    return semua


def tembusan_terbaru(dk, db, arah, sejak):
    """
    Untuk bot live: tembusan H1 (dan H4 kalau db diisi) yang candle-nya ditutup sejak waktu itu. Hanya untuk tahu koin mana
    yang perlu ditunggu retest-nya; keputusan akhirnya tetap dihitung ulang oleh calon_dari().
    """
    hasil = []
    if arah == "SHORT":
        dk, db = balik(dk), None if db is None else balik(db)
    if len(dk) < 80:
        return hasil
    A, tutup_h1 = atr(dk), dk[:, T] + MS[P.TF_KECIL]
    for tf, d in ((P.TF_KECIL, dk), (P.TF_BESAR, db)):
        if d is None or len(d) < 80:
            continue
        for br in cari_tembus(d, tf, d[:, T] + MS[tf] >= sejak):
            a = float(A[int(np.searchsorted(tutup_h1, br["tutup"], side="right")) - 1])
            if a > 0:
                hasil.append({"arah": arah, "tf": tf, "tutup": br["tutup"], "level": br["level"], "atr_h1": a})
    return hasil


def arah_koin(db, btc):
    """'LONG', 'SHORT', atau '' : arah yang boleh dicari di koin ini, menurut candle H4 koin dan BTC yang terakhir ditutup."""
    if len(db) < 80 or len(btc) < 80:
        return ""
    for arah in ("LONG", "SHORT"):
        h, b = (arah_besar(d if arah == "LONG" else balik(d)) for d in (db, btc))
        if h["naik"][-1] and b["di_atas"][int(saat(b, h["t"][-1]))]:
            return arah
    return ""


def calon_koin(koin, m5, besar_btc, catat=None, mulai=0):
    """Untuk backtest: candle M5 -> calon sinyal long & short satu koin."""
    dk, db, me = (gabung(m5, tf) for tf in (P.TF_KECIL, P.TF_BESAR, P.TF_ENTRY))
    return [{**c, "koin": koin, "j": int(np.searchsorted(m5[:, T], c["waktu"])) - 1}
            for arah in ("LONG", "SHORT") for c in calon_dari(dk, db, me, besar_btc, arah, catat, mulai)]


def jadikan_sinyal(calon, catat=None):
    """SL, TP, risk/reward, dan grade untuk satu calon. None kalau tidak lolos."""
    br = calon["br"]
    if br["tf"] not in P.TF_TEMBUS:
        return _hitung(catat, "timeframe tidak dipakai")
    entry = calon["harga"]
    sl, tp2 = calon["ujung"] - P.SL_ATR * calon["atr_h1"], br["level"] + br["tinggi"]
    risiko = (entry - sl) / abs(entry)
    if not P.SL_MIN <= risiko <= P.SL_MAKS:
        return _hitung(catat, "SL terlalu dekat" if risiko < P.SL_MIN else "SL terlalu jauh")
    untung = (tp2 - entry) / abs(entry)
    rr = (untung - P.BIAYA) / (risiko + P.BIAYA)
    if rr < P.GRADE["A"]["rr"]:
        return _hitung(catat, "risk/reward kurang")
    grade = tentukan_grade(calon["skor_asli"], rr, br, calon["dua_tf"])
    if not grade:
        return _hitung(catat, "skor di bawah 70")
    return {**calon, "grade": grade, "entry": entry, "sl": float(sl), "tp1": entry + P.TP1_LETAK * (tp2 - entry), "tp2": float(tp2),
            "rr": float(rr), "risiko": float(risiko)}


def batas_masuk(s):
    """Harga masuk paling jauh: 0,25x jarak SL dari harga sinyal, dan risk/reward grade-nya masih terpenuhi."""
    rr, q = P.GRADE[s["grade"]]["rr"], abs(s["entry"])
    x = min(s["entry"] + P.KEJAR_MAKS * (s["entry"] - s["sl"]), (s["tp2"] + rr * s["sl"] - P.BIAYA * q * (1 + rr)) / (1 + rr))
    return max(x, s["entry"])


def sinyal_koin(koin, m5, besar_btc, catat=None, mulai=0):
    """Daftar sinyal long & short satu koin. Kuota posisi, funding, agenda, dan volume diperiksa terpisah di simulasi."""
    x = [jadikan_sinyal(c, catat) for c in calon_koin(koin, m5, besar_btc, catat, mulai)]
    return [s for s in x if s]


def _hitung(catat, nama):
    if catat is not None:
        catat[nama] = catat.get(nama, 0) + 1
