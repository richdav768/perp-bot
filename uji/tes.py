"""Tes otomatis semua aturan: python uji/tes.py (tidak butuh internet, tidak mengirim pesan apa pun)."""
import contextlib
import datetime as dt
import io
import os
import tempfile
import unittest
import zipfile
import _jalur  # noqa: F401
import numpy as np
os.environ.update(TELEGRAM_BOT_TOKEN="123:RAHASIA", TELEGRAM_CHAT_ID="77", MODE="paper", MODAL_USD="0")
import agenda as G
import berita as N
import bot as B
import data as D
import data_uji as U
import laporan as R
import mesin as E
import pengaturan as P
import perintah as Q
import pesan as M
import pola as L
import posisi as X
import simulasi as S

M5, MENIT, JAM, HARI = 300_000, 60_000, 3_600_000, 86_400_000
AWAL = 1_767_225_600_000                                              # 1 Januari 2026


def acak(benih, hari=90, harga=100.0):
    """Harga acak dengan tren dan lonjakan volume, supaya semua bagian mesin terpakai."""
    r = np.random.default_rng(benih)
    n = hari * 288
    tren = np.repeat(r.normal(0, 0.0002, n // 864 + 1), 864)[:n]
    ramai = np.repeat(r.lognormal(0, 0.45, n // 12 + 1), 12)[:n]      # jam yang ramai: gerakannya lebih besar dan volumenya lebih tinggi
    c = harga * np.exp(np.cumsum(tren + r.normal(0, 0.0024, n) * ramai))
    o = np.r_[harga, c[:-1]]
    e = abs(r.normal(0, 0.0007, (2, n))) * c
    return np.c_[AWAL + np.arange(n) * float(M5), o, np.maximum(o, c) + e[0], np.minimum(o, c) - e[1], c,
                 1e6 * r.lognormal(0, 0.3, n) * ramai ** 2]


def garis(titik, lebar=0.6):
    """Candle mengikuti garis patah [(indeks, harga)]."""
    x = np.arange(titik[-1][0] + 1)
    c = np.interp(x, *zip(*titik))
    o = np.r_[c[0], c[:-1]]
    return np.c_[x * 900_000.0, o, np.maximum(o, c) + lebar / 2, np.minimum(o, c) - lebar / 2, c, np.full(len(x), 100.0)]


def sinyal(d, **k):
    return E.sinyal_koin("X", d, E.gabung(d, "4h"), **k)


# ================================================================== mesin sinyal
class Mesin(unittest.TestCase):
    def test_gabung_candle(self):
        d = acak(1, 2)
        for tf, isi in (("15m", 3), ("1h", 12), ("4h", 48)):
            h = E.gabung(d, tf)
            self.assertEqual(len(h), 576 // isi)
            self.assertEqual((h[3, 1], h[3, 4], h[3, 2]), (d[3 * isi, 1], d[4 * isi - 1, 4], d[3 * isi:4 * isi, 2].max()))
        self.assertEqual(len(E.gabung(np.delete(d, 5, 0), "1h")), 47)  # candle bolong dibuang

    def test_short_adalah_cermin_long(self):
        d = acak(21, 150)
        asli, cermin = sinyal(d), sinyal(E.balik(d))
        lawan = {"LONG": "SHORT", "SHORT": "LONG"}
        self.assertGreater(len(asli), 5)
        self.assertEqual(sorted((s["waktu"], s["arah"], s["grade"], round(s["skor"], 6)) for s in asli),
                         sorted((s["waktu"], lawan[s["arah"]], s["grade"], round(s["skor"], 6)) for s in cermin))

    def test_tidak_mengintip_masa_depan(self):
        d = acak(25, 150)
        semua = sinyal(d)
        self.assertGreater(len(semua), 5)
        for s in semua[::max(1, len(semua) // 8)]:
            ulang = sinyal(d[d[:, 0] < s["waktu"]])
            self.assertIn((s["waktu"], s["arah"], s["sl"], s["skor"], s["dua_tf"]), [(x["waktu"], x["arah"], x["sl"], x["skor"], x["dua_tf"]) for x in ulang])

    def test_semua_sinyal_mematuhi_kesepakatan(self):
        n = 0
        for i in range(6, 26):
            d = acak(i, 150)
            h4 = E.gabung(d, "4h")
            for s in sinyal(d):
                n += 1
                g, br = P.GRADE[s["grade"]], s["br"]
                self.assertTrue(0.015 <= s["risiko"] <= 0.05 and s["sl"] < s["entry"] < s["tp1"] < s["tp2"])
                self.assertTrue(s["skor_asli"] >= g["skor"] and s["rr"] >= g["rr"] and s["volume_x"] >= g["volume"] >= 1.5)
                self.assertIn(s["tf"], ("1h", "4h"))
                self.assertTrue(br["tutup"] < s["waktu"] <= br["tutup"] + 6 * JAM)
                self.assertEqual(s["waktu"] % 900_000, 0)
                self.assertAlmostEqual(s["tp2"], s["level"] + br["tinggi"])
                self.assertAlmostEqual(s["tp1"], (s["entry"] + s["tp2"]) / 2)
                self.assertAlmostEqual(s["sl"], s["ujung"] - 0.5 * s["atr_h1"])
                if s["pola"] == L.PERINGATAN:
                    self.assertEqual(s["grade"], "A")
                if s["grade"] == "AAA":
                    self.assertTrue(s["dua_tf"])
                tanda = 1 if s["arah"] == "LONG" else -1
                x = h4[h4[:, 0] + 4 * JAM <= s["waktu"]]
                self.assertGreater(tanda * (x[-1, 4] - E.ema(x[:, 4], 50)[-1]), 0)                    # H4 koin & BTC searah EMA50
                m15 = E.gabung(d, "15m")
                c = m15[m15[:, 0] == s["waktu"] - 900_000][0]
                self.assertTrue(tanda * (c[4] - c[1]) > 0 and tanda * (c[4] - abs(s["level"])) > 0)   # M15 memantul dan ditutup di luar level
        self.assertGreater(n, 25)

    def test_grade_sesuai_kesepakatan(self):
        self.assertEqual({k: (g["skor"], g["rr"], g["volume"], g["risiko"]) for k, g in P.GRADE.items()},
                         {"A": (70, 1.5, 1.5, 0.25), "AA": (80, 2.0, 2.0, 0.35), "AAA": (90, 2.5, 2.5, 0.50)})
        pola, tanpa = {"volume_x": 3.0, "pola": "Pennant"}, {"volume_x": 3.0, "pola": None}
        self.assertEqual([E.tentukan_grade(95, 3, pola, True), E.tentukan_grade(95, 3, pola, False), E.tentukan_grade(95, 3, tanpa, True), E.tentukan_grade(69.9, 3, pola, True),
                          E.tentukan_grade(95, 1.4, pola, True), E.tentukan_grade(95, 1.9, pola, True), E.tentukan_grade(95, 3, {**pola, "volume_x": 1.9}, True)],
                         ["AAA", "AA", "A", None, None, "A", "A"])
        self.assertEqual((P.VOLUME_MIN, P.SPREAD_MAKS, P.UMUR_LISTING_HARI, P.POSISI_MAKS, P.TAHAN_MAKS_JAM, P.LEVERAGE_MAKS, P.SINYAL_BERLAKU_MENIT, P.RETEST_MAKS_CANDLE * 15),
                         (6_000_000, 0.0005, 30, 4, 48, 5, 90, 360))

    def test_nama_pola(self):
        contoh = {"Inverse Head and Shoulders": [(0, 90), (6, 99), (14, 91), (22, 99), (32, 85), (42, 99), (50, 91.2), (58, 99), (59, 98)],
                  "Triple Bottom": [(0, 92), (6, 99), (15, 88), (24, 99), (33, 88.3), (42, 99), (51, 88.1), (58, 98)],
                  "Double Bottom": [(0, 95), (10, 86), (26, 99), (42, 86.4), (56, 98)],
                  "Ascending Triangle": [(0, 97), (6, 99), (16, 86), (26, 99), (36, 90), (46, 99), (53, 94), (58, 98)]}
        for nama, t in contoh.items():
            d = garis(t)
            self.assertEqual(L.bentuk(d, d[:, 2].max(), d[:, 3].min())[0], nama)
        self.assertEqual(L.nama_untuk("Double Bottom", "SHORT"), "Double Top")
        self.assertEqual(L.nama_untuk(None, "LONG"), "TANPA POLA JELAS")
        self.assertEqual([L.kebalikan("Rectangle", "LONG"), L.kebalikan("Pennant", "SHORT"), L.kebalikan("Double Bottom", "SHORT")], [True, True, False])

    def test_agenda(self):
        cpi = dt.datetime(2026, 12, 10, 13, 30, tzinfo=dt.timezone.utc).timestamp() * 1000
        fed = dt.datetime(2026, 7, 29, 18, 0, tzinfo=dt.timezone.utc).timestamp() * 1000
        self.assertTrue({cpi, fed} <= set(G.WAKTU))
        jadwal = G.gabung([{"judul": "CPI Amerika", "ts": cpi + 1000}])
        self.assertEqual(len(jadwal), len(G.DAFTAR))
        for m, y in ((-61, False), (-59, True), (0, True), (59, True), (61, False)):
            self.assertEqual((G.dekat(cpi + m * MENIT), bool(G.menahan(jadwal, cpi + m * MENIT))), (y, y))


# ================================================================== catatan posisi
class Posisi(unittest.TestCase):
    INFO = {"funding": 0.0, "volume": 2e7, "leverage": 10, "harga": 1.0}

    def jalankan(self, s, d, potong):
        """Jalankan satu sinyal lewat posisi.py, dicek tiap beberapa candle seperti bot aslinya."""
        j = s["j"] + 1
        p = X.buat(s, "X", self.INFO, 0.0)
        buka = float(d[j, 1])
        if X.di_area(p, buka):
            X.isi(p, buka, d[j, 0])
        p["sampai"] = int(d[j, 0])
        for a in range(j + potong, j + 700 + potong, potong):
            now = int(d[j, 0]) + (a - j) * M5
            c = d[(d[:, 0] >= p["sampai"]) & (d[:, 0] < now)]
            if p["status"] == "tunggu":
                r = X.proses_tunggu(p, c, now, M5)
                if r and r != "terisi":
                    return None
                if r is None:
                    continue
            if "tutup" in X.proses(p, c, now, M5):
                return p
        return p

    def test_sama_dengan_simulasi_backtest(self):
        n, alasan = 0, set()
        for i in range(1, 30):
            d = acak(i, 150)
            for s in sinyal(d):
                if s["j"] + 1500 > len(d):
                    continue
                r = S.jalankan_posisi(s, d if s["arah"] == "LONG" else E.balik(d))
                for potong in (3, 7):
                    p = self.jalankan(s, d, potong)
                    self.assertEqual(p is None, r is None)
                    if r:
                        n += 1
                        alasan.add(r["alasan"])
                        self.assertEqual((p["alasan"], p["tp1_kena"], p["waktu_masuk"], p["waktu_keluar"]), (r["alasan"], r["tp1_kena"], r["waktu_masuk"], r["waktu_keluar"]))
                        self.assertAlmostEqual(p["masuk"], abs(r["masuk"]))
                        self.assertAlmostEqual(p["keluar"], abs(r["keluar"]))
                        X.hitung_hasil(p, 0.001)
                        g = 1 if s["arah"] == "LONG" else -1
                        self.assertAlmostEqual(p["hasil_r"], (r["gerak"] - P.BIAYA - g * 0.001) / r["jarak_sl"])
        self.assertGreater(n, 60)
        self.assertEqual(alasan, {"SL", "BEP", "TP2", "Waktu habis"})

    def test_leverage(self):
        self.assertEqual([X.leverage(0.05, k)[0] for k in (3, 5, 10, 40)], [3, 5, 5, 5])
        self.assertTrue(all(X.leverage(0.05, k)[1] >= 0.0999 for k in (3, 5, 10, 40)))

    def test_kuota_dan_dua_sl(self):
        pagi = AWAL + 10 * HARI
        p = lambda jam, alasan: {"waktu_keluar": pagi + jam * JAM, "alasan": alasan}
        self.assertTrue(X.boleh_masuk([], [p(1, "SL")], "A", pagi + 5 * JAM)[0])
        self.assertFalse(X.boleh_masuk([], [p(1, "SL"), p(2, "SL")], "A", pagi + 5 * JAM)[0])
        self.assertFalse(X.boleh_masuk([], [p(1, "SL"), p(2, "BEP"), p(3, "SL")], "A", pagi + 5 * JAM)[0])     # BEP bukan kemenangan
        self.assertTrue(X.boleh_masuk([], [p(1, "SL"), p(2, "TP2"), p(3, "SL")], "A", pagi + 5 * JAM)[0])
        self.assertTrue(X.boleh_masuk([], [p(1, "SL"), p(2, "SL")], "A", pagi + HARI + 1)[0])                  # jam 07.00 WIB dibuka lagi
        self.assertFalse(X.boleh_masuk([{"koin": "A"}], [], "A", pagi)[0])
        self.assertTrue(X.boleh_masuk([{"koin": k} for k in "BCD"], [], "A", pagi)[0])
        self.assertEqual(X.boleh_masuk([{"koin": k} for k in "BCDE"], [], "A", pagi), (False, "sudah 4 posisi"))


# ================================================================== bot lengkap dengan bursa & Telegram tiruan
class Bursa:
    """Hyperliquid tiruan dengan format jawaban yang sama: angka berupa teks, dan candle yang masih berjalan ikut dikirim."""

    def __init__(self, koin):
        self.koin, self.now, self.mati, self.volume, self.funding, self.spread, self.leverage = koin, 0, False, 5e7, 0.0000125, 0.0001, 10

    def m5(self, k, sampai=None):
        d = self.koin[k]
        return d[d[:, 0] + M5 <= (sampai or self.now)]

    def harga(self, k):
        d = self.koin[k]
        return float(d[np.searchsorted(d[:, 0], self.now, side="right") - 1, 1])

    def jawab(self, isi, beban=20, coba=4):
        if self.mati:
            raise D.GagalAmbil("Hyperliquid: HTTP 502")
        t = isi["type"]
        if t == "metaAndAssetCtxs":
            nama = list(self.koin) + ["PAXG", "MATI"]
            ctx = [{"dayNtlVlm": str(self.volume), "funding": str(self.funding), "midPx": str(self.harga(k)), "markPx": "1"} for k in self.koin]
            return [{"universe": [{"name": k, "maxLeverage": self.leverage, "szDecimals": 1, **({"isDelisted": True} if k == "MATI" else {})} for k in nama]},
                    ctx + [{"dayNtlVlm": "9e9", "funding": "0", "midPx": "1"}] * 2]
        if t == "l2Book":
            x = self.harga(isi["coin"])
            return {"time": self.now, "levels": [[{"px": str(x * (1 - self.spread / 2))}], [{"px": str(x * (1 + self.spread / 2))}]]}
        if t == "fundingHistory":
            return [{"time": h * JAM, "fundingRate": str(self.funding)} for h in range(isi["startTime"] // JAM, isi["endTime"] // JAM + 1)]
        r = isi["req"]
        d, tf = self.m5(r["coin"]), r["interval"]
        if tf == "1m":
            k = self.koin[r["coin"]]
            out = []
            for c in k[(k[:, 0] + M5 > r["startTime"]) & (k[:, 0] <= self.now)]:
                for m in range(5):
                    if r["startTime"] <= c[0] + m * MENIT <= self.now:
                        out.append([c[0] + m * MENIT, *(c[1:5] if m == 0 else [c[4]] * 4), c[5] / 5])
            d = np.array(out).reshape(-1, 6)
        else:
            w = D.MS[tf]
            kel = d[:, 0] // w
            mulai = np.r_[0, np.flatnonzero(np.diff(kel)) + 1]
            akhir = np.r_[mulai[1:], len(d)] - 1
            d = np.c_[kel[mulai] * w, d[mulai, 1], np.maximum.reduceat(d[:, 2], mulai), np.minimum.reduceat(d[:, 3], mulai), d[akhir, 4], np.add.reduceat(d[:, 5], mulai)]
            d = d[(d[:, 0] >= r["startTime"]) & (d[:, 0] <= r["endTime"])][-5000:]
        return [{"t": int(c[0]), "o": repr(float(c[1])), "h": repr(float(c[2])), "l": repr(float(c[3])), "c": repr(float(c[4])), "v": repr(float(c[5] / (c[2] + c[3] + c[4]) * 3))} for c in d]


class Okx:
    """OKX tiruan dengan format jawaban yang sama: angka berupa teks, candle dari yang terbaru, maksimal 300 sekali minta dan 1.440 di alamat utama."""

    def __init__(self, tes):
        self.tes, self.koin, self.mati, self.volume, self.lain, self.minta, self.rusak = tes, {}, False, 5e7, {}, [], ()

    def bursa(self):
        b = Bursa(self.koin)
        b.now = self.tes.b.now
        return b

    def jawab(self, alamat, jeda=0.06, coba=3, **isi):
        self.minta.append((alamat, isi))
        if self.mati or alamat in self.rusak:
            raise D.GagalAmbil("OKX (tes): HTTP 403")
        b, now = self.bursa(), int(self.tes.b.now)
        if alamat == "public/instruments":
            satu = lambda n, **k: {"instId": n, "instCategory": "1", "ctType": "linear", "settleCcy": "USDT", "state": "live", "ruleType": "normal", "lever": "20", "tickSz": "0.0000001", **k}
            return [satu(f"{k}-USDT-SWAP", **self.lain.get(k, {})) for k in self.koin] + [
                satu("NVDA-USDT-SWAP", instCategory="3"), satu("XAU-USDT-SWAP", instCategory="4"), satu("LAMA-USDT-SWAP", state="suspend"),
                satu("PRA-USDT-SWAP", ruleType="pre_market"), satu("BTC-USD-SWAP", ctType="inverse", settleCcy="BTC")]
        semua = [f"{k}-USDT-SWAP" for k in self.koin] + ["NVDA-USDT-SWAP", "XAU-USDT-SWAP", "LAMA-USDT-SWAP", "PRA-USDT-SWAP", "BTC-USD-SWAP"]
        if alamat == "public/funding-rate":
            return [{"instId": n, "fundingRate": "0.0001", "fundingTime": str(now + JAM), "nextFundingTime": str(now + 5 * JAM)} for n in semua]
        if alamat == "market/tickers":
            h = lambda n: b.harga(n.split("-")[0]) if n.split("-")[0] in self.koin else 10.0
            return [{"instId": n, "last": repr(h(n)), "bidPx": repr(h(n) * 0.9999), "askPx": repr(h(n) * 1.0001), "volCcy24h": repr(self.volume / h(n)), "vol24h": "1"} for n in semua]
        k = isi["instId"].split("-")[0]
        if k not in self.koin:
            return []
        if alamat == "market/books":
            return [{"bids": [[repr(b.harga(k) * 0.99995), "1", "0", "1"]], "asks": [[repr(b.harga(k) * 1.00005), "1", "0", "1"]], "ts": str(now)}]
        if alamat == "public/funding-rate-history":
            return [{"fundingTime": str(h * 4 * JAM), "realizedRate": "0.0001", "fundingRate": "0.0001"} for h in range(now // (4 * JAM), now // (4 * JAM) - isi["limit"], -1)]
        tf = {v: x for x, v in D.BAR_OKX.items()}[isi["bar"]]
        w = D.MS[tf]
        x = b.jawab({"type": "candleSnapshot", "req": {"coin": k, "interval": tf, "startTime": max(0, isi["after"] - 1500 * w), "endTime": isi["after"] - 1}})
        x = [c for c in x if c["t"] < isi["after"] and (alamat.endswith("history-candles") or c["t"] > now - 1440 * w)]
        return [[str(c["t"]), c["o"], c["h"], c["l"], c["c"], "1", c["v"], repr(float(c["v"]) * (float(c["h"]) + float(c["l"]) + float(c["c"])) / 3), "1"] for c in x[::-1][:300]]


class Bot(unittest.TestCase):
    def setUp(self):
        self.lama = (P.FOLDER_DATA, D._hl, D.sekarang_ms, M._api, N.ambil_semua, N.ambil_kalender, B.catat, M.time.sleep)
        self.lama_okx, self.o = D._minta_okx, Okx(self)
        D._minta_okx, D.okx_gagal = self.o.jawab, None
        self.tmp = tempfile.TemporaryDirectory()
        P.FOLDER_DATA = self.tmp.name
        self.btc = acak(21, 150)
        self.b = Bursa({"BTC": self.btc, "X": self.btc})
        self.pesan, self.masuk, self.tg_mati, self.berita, self.log = [], [], False, [], []
        D._hl, D.sekarang_ms = self.b.jawab, lambda: int(self.b.now)
        M._api, M.time.sleep = self.telegram, lambda s: None
        N.ambil_semua, N.ambil_kalender = lambda: ([dict(x) for x in self.berita], ["a", "b", "c"], []), lambda: []
        B.catat = self.log.append

    def tearDown(self):
        P.FOLDER_DATA, D._hl, D.sekarang_ms, M._api, N.ambil_semua, N.ambil_kalender, B.catat, M.time.sleep = self.lama
        D._minta_okx, D.okx_gagal = self.lama_okx, None
        self.tmp.cleanup()

    def telegram(self, metode, isi, tunggu=25, foto=None):
        if self.tg_mati:
            return 0, {"description": "ConnectionError"}
        if metode == "getUpdates":
            x = [u for u in self.masuk if u["update_id"] >= isi["offset"]]
            return 200, {"result": x}
        if foto is not None:
            self.assertTrue(foto.startswith(b"\x89PNG"))
            self.assertLessEqual(M.panjang(isi.get("caption", "")), 1024)
        self.pesan.append((metode, isi.get("text") or isi.get("caption") or ""))
        return 200, {}

    def putar(self, dari, sampai, geser=125_000):
        """Jalankan bot tiap 15 menit, sekitar 2 menit setelah candle ditutup seperti di GitHub."""
        for t in range(int(dari) // 900_000 * 900_000, int(sampai) + 1, 900_000):
            self.b.now = t + geser
            B.putaran()

    def isi_pesan(self, kata):
        return [t for _, t in self.pesan if kata in t]

    def pilih(self, **syarat):
        """Sinyal pertama dari mesin yang cocok, dengan jarak cukup dari awal data."""
        return next(s for s in sinyal(self.btc) if s["waktu"] > AWAL + 70 * HARI and all(s[k] == v for k, v in syarat.items()))

    def mulai(self, s, sebelum=7):
        """Bot dinyalakan beberapa jam sebelum sinyal. Hasil akhirnya: tepat setelah candle konfirmasi ditutup."""
        self.putar(s["waktu"] - sebelum * JAM, s["waktu"])

    def test_sinyal_sama_dengan_mesin_backtest(self):
        """Tiga minggu penuh lewat bot: tidak ada sinyal yang terlewat, dobel, atau berbeda."""
        dari, sampai, dapat = AWAL + 118 * HARI, AWAL + 139 * HARI, []
        asli = B.hitung_sinyal
        try:
            B.hitung_sinyal = lambda *a: (lambda r: (dapat.extend((s["arah"], s["waktu"], s["tf"], s["grade"], round(s["skor"], 6), round(s["rr"], 6)) for k, s, *_ in r if k == "X"), r)[1])(asli(*a))
            self.putar(dari, sampai)
        finally:
            B.hitung_sinyal = asli
        harap = [(s["arah"], s["waktu"], s["tf"], s["grade"], round(s["skor"], 6), round(s["rr"], 6)) for s in sinyal(self.btc) if dari + 6 * JAM < s["waktu"] <= sampai]
        self.assertGreater(len(harap), 2)
        self.assertEqual(sorted(x for x in dapat if x[1] > dari + 6 * JAM), sorted(harap))
        self.assertTrue(self.isi_pesan("LAPORAN HARIAN") and self.isi_pesan("LAPORAN MINGGUAN"))
        self.assertEqual(len(self.isi_pesan("LAPORAN")), 22)                                        # satu laporan per hari

    def test_isi_pesan_sinyal(self):
        s = self.pilih(arah="LONG")
        self.mulai(s)
        foto = [t for m, t in self.pesan if m == "sendPhoto" and "(X)" in t]                       # koin BTC tiruan datanya sama, jadi ikut memberi sinyal
        self.assertEqual(len(foto), 1)
        for x in ("SINYAL LONG PERP · GRADE " + s["grade"], "PAPER TRADE", "Area long:", "Stop loss:", "→ titik cek", "→ tutup semua", "Risk/reward setelah biaya", "x isolated",
                  "Berlaku sampai " + M.jam(s["waktu"] + 90 * MENIT, s["waktu"]), "Bias H4 naik", "Di M15", "Kelemahannya"):
            self.assertIn(x, foto[0])
        lanjut = self.isi_pesan("BATALKAN KALAU")[0]
        for x in ("jangan dikejar", "(SL) atau", "Data lengkap", "BTC H4", "Funding", "likuidasi", "pasang SL dan TP2 di Hyperliquid"):
            self.assertIn(x, lanjut)
        self.assertEqual("PERINGATAN: BREAKOUT INI TANPA POLA JELAS" in foto[0], s["pola"] == L.PERINGATAN)
        self.assertEqual(os.listdir(os.path.join(self.tmp.name, "gambar")), [])                    # gambar yang sudah terkirim dihapus
        n = len(self.pesan)
        self.putar(s["waktu"] + 900_000, s["waktu"] + 2 * JAM)
        self.assertFalse([t for _, t in self.pesan[n:] if "SINYAL" in t and "BATAL" not in t])     # tidak dikirim dua kali

    def test_syarat_wajib_di_luar_chart(self):
        for arah in ("LONG", "SHORT"):
            s, info = {"arah": arah}, {"volume": 2e7, "funding": 0.0, "harga": 1.0, "leverage": 10}
            now = AWAL + 100 * HARI + 5 * JAM
            self.b.koin["SOL"] = self.btc
            self.b.now, db = now, np.array([[now - 40 * HARI, 1, 1, 1, 1, 1.0]])
            st = {**B.muat(), "berita": []}
            tanda = 1 if arah == "LONG" else -1
            uji = lambda info=info, db=db, jadwal=(), hidup=("a", "b"), st=st: B.syarat_lain(st, now, s, "SOL", info, db, jadwal, hidup)[0]
            self.assertIsNone(uji())
            self.assertIn("volume", uji({**info, "volume": 5.9e6}))
            self.assertIn("listing", uji(db=np.array([[now - 29 * HARI, 1, 1, 1, 1, 1.0]])))
            self.assertIn("funding", uji({**info, "funding": tanda * 0.000051}))
            self.assertIsNone(uji({**info, "funding": tanda * 0.000049}))
            self.assertIsNone(uji({**info, "funding": -tanda * 0.001}))                            # kita yang dibayar: boleh
            self.assertIn("CPI", uji(jadwal=[{"judul": "CPI Amerika", "ts": now + 50 * MENIT}]))
            self.assertIsNone(uji(jadwal=[{"judul": "CPI Amerika", "ts": now + 70 * MENIT}]))
            self.b.spread = 0.0006
            self.assertIn("spread", uji())
            self.b.spread = 0.0001
            buruk = {**st, "berita": [{"judul": "Solana network exploited for $20M", "ts": now - HARI}]}
            self.assertEqual(bool(uji(st=buruk)), arah == "LONG")                                  # berita bahaya hanya menahan LONG
            self.assertIsNone(uji(st={**st, "berita": [{"judul": "Solana network exploited for $20M", "ts": now - 8 * HARI}]}))
            self.assertEqual(bool(uji(hidup=("a",))), arah == "LONG")

    def test_berlaku_dipotong_agenda(self):
        s = {**self.pilih(arah="LONG")}
        info = {"volume": 2e7, "funding": 0.0, "leverage": 3}
        a = {"judul": "CPI Amerika", "ts": s["waktu"] + 100 * MENIT}
        p = X.buat(s, "X", info, 0.0, a)
        self.assertEqual((p["berlaku"] - p["waktu"], p["leverage"]), (40 * MENIT, 3))
        self.assertIn("ada CPI Amerika", M.sinyal({**p, "status": "tunggu"}, 1.0)[1])

    def test_harga_di_luar_area_lalu_kembali_atau_batal(self):
        s = self.pilih(arah="LONG")
        p0 = X.buat(s, "X", {"volume": 2e7, "funding": 0.0, "leverage": 10}, 0.0)
        lebih = p0["batas"] * 1.004
        i = s["j"] + 1
        for kasus, kata in (("kembali", "KEMBALI KE AREA"), ("habis", "SINYAL BATAL"), ("tp2", "SINYAL BATAL")):
            d = self.btc.copy()
            d[i:, 1:5] = lebih
            if kasus == "kembali":
                d[i + 5:, 1:5] = p0["entry"]
            if kasus == "tp2":
                d[i + 4:, 1:5] = p0["tp2"] * 1.001
            self.b.koin["X"] = d
            self.tmp.cleanup()
            os.makedirs(self.tmp.name)
            self.pesan.clear()
            self.mulai(s)
            self.assertTrue(self.isi_pesan("sudah di luar area"), kasus)
            self.assertEqual([p["status"] for p in B.muat()["posisi"] if p["koin"] == "X"], ["tunggu"])
            self.putar(s["waktu"] + 900_000, s["waktu"] + 105 * MENIT)
            self.assertEqual(len(self.isi_pesan(kata + " · LONG X")), 1, kasus)
            self.assertEqual([p["status"] for p in B.muat()["posisi"] if p["koin"] == "X"], ["aktif"] if kasus == "kembali" else [])

    def test_bot_terlambat(self):
        s = self.pilih(arah="SHORT")
        for telat, ada in ((40, True), (75, False)):
            self.tmp.cleanup()
            os.makedirs(self.tmp.name)
            self.pesan.clear()
            d = self.btc.copy()
            d[s["j"] + 1:, 1:5] = abs(s["entry"])                     # harga diam di area
            self.b.koin["X"] = d
            self.putar(s["waktu"] - 7 * JAM, s["waktu"] - 900_000)
            self.b.now = s["waktu"] + telat * MENIT
            B.putaran()
            self.assertEqual(bool(self.isi_pesan("SINYAL SHORT PERP")), ada)

    def test_hyperliquid_mati_lalu_pulih(self):
        s = self.pilih(arah="LONG")
        self.putar(s["waktu"] - 7 * JAM, s["waktu"] - 900_000)
        n = len([x for x in B.muat()["tunggu"] if not x.get("selesai")])
        self.assertGreater(n, 0)
        self.b.mati = True
        self.b.now = s["waktu"] + 125_000
        B.putaran()
        self.assertEqual(len([x for x in B.muat()["tunggu"] if not x.get("selesai")]), n)
        self.b.mati = False
        self.b.now = s["waktu"] + 900_000 + 125_000
        B.putaran()
        ada = self.isi_pesan("SINYAL LONG PERP") or [x for x in B.muat()["hampir"] if "SL" in x["alasan"] or "TP2" in x["alasan"]]
        self.assertTrue(ada)                                          # tetap diproses di putaran berikutnya
        self.b.mati = True
        for i in range(2, 8):
            self.b.now = s["waktu"] + i * 900_000 + 125_000
            B.putaran()
        self.assertEqual(len(self.isi_pesan("Bot belum bisa membaca data")), 1)
        self.b.mati = False
        self.b.now += 900_000
        B.putaran()
        self.assertEqual(len(self.isi_pesan("Data pulih")), 1)

    def test_data_setengah_jalan_gagal_tidak_menghilangkan_sinyal(self):
        s = self.pilih(arah="LONG")
        self.putar(s["waktu"] - 7 * JAM, s["waktu"] - 900_000)
        asli = self.b.jawab
        D._hl = lambda isi, beban=20, coba=4: (_ for _ in ()).throw(D.GagalAmbil("x")) if isi["type"] == "candleSnapshot" and isi["req"]["interval"] == "4h" else asli(isi)
        self.b.now = s["waktu"] + 125_000
        B.putaran()
        D._hl = asli
        self.assertFalse(self.isi_pesan("SINYAL LONG PERP"))
        self.b.now = s["waktu"] + 185_000
        B.putaran()
        self.assertTrue(self.isi_pesan("SINYAL LONG PERP"))

    def test_telegram_mati_pesan_tidak_hilang(self):
        s = self.pilih(arah="LONG")
        self.putar(s["waktu"] - 7 * JAM, s["waktu"] - 900_000)
        self.tg_mati = True
        self.putar(s["waktu"], s["waktu"] + 2 * 900_000)
        self.assertFalse(self.isi_pesan("SINYAL LONG"))
        self.tg_mati = False
        self.putar(s["waktu"] + 3 * 900_000, s["waktu"] + 3 * 900_000)
        x = self.isi_pesan("SINYAL LONG")
        self.assertEqual(len(x), len([p for p in ("BTC", "X") if any(p + ")" in t for t in x)]))
        self.assertIn("tertunda", x[0])
        self.assertEqual(B.muat()["antrean"], [])

    def test_posisi_sampai_selesai_dan_jurnal(self):
        s = self.pilih(arah="LONG")
        d = self.btc.copy()
        i = s["j"] + 1
        d[i:, 1:5] = s["entry"]
        d[i + 6:, 1:5] = (s["entry"] + s["tp2"]) / 2 * 1.0005
        d[i + 20:, 1:5] = s["tp2"] * 1.0005
        self.b.koin = {"BTC": d, "X": d}
        self.mulai(s)
        self.putar(s["waktu"] + 900_000, s["waktu"] + 3 * JAM)
        self.assertEqual(len(self.isi_pesan("TP1 TERCAPAI · LONG X")), 1)
        akhir = self.isi_pesan("TP2 TERCAPAI · LONG X")
        self.assertEqual(len(akhir), 1)
        self.assertIn("Hasil setelah biaya", akhir[0])
        j = [p for p in B.baca_jurnal() if p["koin"] == "X"]
        self.assertEqual((len(j), j[0]["alasan"], j[0]["tp1_kena"]), (1, "TP2", "True"))
        self.assertGreater(j[0]["hasil_r"], 1)
        jam = int(j[0]["waktu_keluar"]) // JAM - int(j[0]["waktu_masuk"]) // JAM
        self.assertAlmostEqual(float(j[0]["biaya_funding"]), jam * 0.0000125, places=7)            # Hyperliquid menagih tiap pergantian jam

    def test_dua_sl_berhenti_sampai_besok(self):
        st = B.muat()
        self.b.now = AWAL + 100 * HARI + 5 * JAM
        for k in ("X", "BTC"):
            px = self.b.harga(k)
            p = {"id": k, "koin": k, "arah": "LONG", "grade": "A", "skor": 75.0, "pola": "Pennant", "tf": "1h", "volume_x": 2.0, "waktu": self.b.now - 5 * JAM, "tembus": 0, "level": px,
                 "entry": px * 1.1, "batas": px * 1.1, "sl": px * 1.05, "sl_awal": px * 1.05, "tp1": px * 1.2, "tp2": px * 1.3, "rr": 2.0, "risiko": 0.045, "risiko_modal": 0.25,
                 "berlaku": self.b.now - 3 * JAM, "funding": 0.0, "status": "tunggu", "tp1_kena": False, "leverage": 5}
            X.isi(p, px * 1.1, self.b.now - JAM)
            st["posisi"].append(p)
        B.simpan(st)
        B.putaran()
        self.assertEqual((len(self.isi_pesan("SL KENA")), len(self.isi_pesan("BERHENTI DULU HARI INI"))), (2, 1))
        self.assertIn("besok jam 07.00", self.isi_pesan("BERHENTI DULU")[0])
        self.assertTrue(X.berhenti_hari_ini(B.baca_jurnal(), self.b.now))
        self.b.now += 900_000
        B.putaran()
        self.assertEqual(len(self.isi_pesan("BERHENTI DULU HARI INI")), 1)

    def kirim_perintah(self, teks, chat=77):
        self.masuk.append({"update_id": len(self.masuk) + 1, "message": {"chat": {"id": chat}, "date": self.b.now // 1000, "text": teks}})
        n = len(self.pesan)
        st = B.muat()
        Q.jalankan(st, self.b.now, B.kabari, B.selesaikan)
        B.simpan(st)
        return "\n".join(t for _, t in self.pesan[n:])

    def test_perintah(self):
        self.b.koin = {"BTC": self.btc, "kPEPE": self.btc}
        self.b.now = AWAL + 100 * HARI
        px = self.b.harga("kPEPE")
        self.assertIn("PERINTAH BOT", self.kirim_perintah("/bantuan"))
        self.assertEqual(self.kirim_perintah("/posisi", chat=99), "")                              # orang lain diabaikan
        self.assertIn("Dipantau", self.kirim_perintah(f"/pantau pepe {px * 1.01:.4f}-{px * 1.02:.4f}".replace(".", ",")))
        self.assertIn("kPEPE", self.kirim_perintah("/daftar"))
        self.assertIn("tidak ada di perp Hyperliquid", self.kirim_perintah("/pantau NGASAL 1 2"))
        self.assertIn("Formatnya", self.kirim_perintah("/pantau SOL"))
        d = self.btc.copy()
        d[d[:, 0] >= self.b.now, 1:5] = px * 1.015
        self.b.koin["kPEPE"] = d
        self.b.now += 2 * 900_000
        st = B.muat()
        Q.pantau_area(st, self.b.now, B.kabari)
        self.assertEqual(len(self.isi_pesan("MASUK AREA PANTAUANMU")), 1)
        B.simpan(st)
        self.assertIn("1 area", self.kirim_perintah("/hapus PEPEUSDT"))
        self.assertIn("Tidak ada posisi aktif", self.kirim_perintah("/posisi"))
        st = B.muat()
        h = self.b.harga("kPEPE")
        p = {"id": "a", "koin": "kPEPE", "arah": "SHORT", "grade": "AA", "skor": 85.0, "pola": "Pennant", "tf": "4h", "volume_x": 2.5, "waktu": self.b.now, "level": h * 1.02, "entry": h * 1.01,
             "batas": h, "sl": h * 1.04, "sl_awal": h * 1.04, "tp1": h * 0.95, "tp2": h * 0.9, "rr": 3.0, "risiko": 0.03, "risiko_modal": 0.35, "berlaku": self.b.now + 90 * MENIT, "funding": 0.0,
             "status": "tunggu", "tp1_kena": False, "leverage": 5}
        X.isi(p, h * 1.01, self.b.now)
        st["posisi"].append(p)
        B.simpan(st)
        self.assertIn("SHORT kPEPE", self.kirim_perintah("/posisi"))
        self.assertIn("SL di catatan bot sekarang", self.kirim_perintah("/bep PEPE"))
        self.assertAlmostEqual(B.muat()["posisi"][0]["sl"], h * 1.01)
        self.assertIn("memang sudah di harga masuk", self.kirim_perintah("/bep PEPE"))
        self.assertIn("POSISI DITUTUP · SHORT kPEPE", self.kirim_perintah("/tutup pepe"))
        self.assertEqual((B.muat()["posisi"], len(B.baca_jurnal())), ([], 1))
        self.kirim_perintah("/laporan")
        B.putaran()
        self.assertTrue(self.isi_pesan("LAPORAN HARIAN"))

    def test_berita_bahaya_untuk_posisi_aktif(self):
        self.b.koin["SOL"] = self.btc
        self.b.now = AWAL + 100 * HARI + 5 * JAM
        st = B.muat()
        px = self.b.harga("SOL")
        p = {"koin": "SOL", "arah": "LONG", "grade": "A", "waktu": self.b.now, "level": px, "entry": px, "batas": px * 1.01, "sl": px * 0.5, "sl_awal": px * 0.5, "tp2": px * 2, "risiko": 0.03,
             "risiko_modal": 0.25, "berlaku": self.b.now, "status": "tunggu", "tp1_kena": False}
        X.isi(p, px, self.b.now)
        st["posisi"].append(p)
        self.berita = [{"judul": "Solana network halted for hours", "link": "https://x.com/a?b=1&c=<2>", "ts": self.b.now - JAM, "id": "1", "sumber": "Tes"},
                       {"judul": "Hacker steals 500 ETH from a wallet", "link": "", "ts": self.b.now - JAM, "id": "2", "sumber": "Tes"}]
        B.cek_berita(st, self.b.now)
        B.cek_berita(st, self.b.now)
        self.assertEqual(len(self.isi_pesan("BERITA BAHAYA · SOL")), 1)
        self.assertNotIn("<2>", self.pesan[0][1])
        self.assertTrue(N.bahaya_untuk("SOL", "Solana", st["berita"], self.b.now))
        self.assertFalse(N.bahaya_untuk("ETH", "Ethereum", st["berita"], self.b.now))

    def test_cek_dan_telegram_test(self):
        self.b.now = AWAL + 100 * HARI
        N.ambil_semua = lambda: ([], ["a", "b"], ["c"])
        with contextlib.redirect_stdout(io.StringIO()) as f:
            self.assertTrue(B.cek())
        self.assertIn("Semua sumber wajib berfungsi", f.getvalue())
        self.assertIn("GAGAL  OKX daftar koin", f.getvalue())         # OKX tidak wajib, jadi bot tetap siap
        self.o.koin = {"ETH": self.btc, "ZIL": self.btc}
        with contextlib.redirect_stdout(io.StringIO()) as f:
            self.assertTrue(B.cek())
        for x in ("OK     OKX daftar koin: 2 koin crypto, 2 koin tambahan", "OK     OKX candle", "OK     OKX order book", "OK     OKX funding"):
            self.assertIn(x, f.getvalue())
        asli = M._api
        M._api = lambda m, isi, **k: (200, {"result": {"username": "tes_bot"}}) if m == "getMe" else asli(m, isi, **k)
        with contextlib.redirect_stdout(io.StringIO()) as f:
            self.assertTrue(B.telegram_test())
        self.assertNotIn("RAHASIA", f.getvalue())
        self.assertEqual(sum(m == "sendPhoto" for m, _ in self.pesan), 2)

    def test_koin_dihapus_dari_bursa(self):
        self.b.koin["Y"] = self.btc[self.btc[:, 0] < AWAL + 100 * HARI]
        self.b.now = AWAL + 100 * HARI - 5 * JAM
        px = self.b.harga("Y")
        p = {"koin": "Y", "arah": "SHORT", "grade": "A", "waktu": self.b.now, "level": px, "entry": px, "batas": px * 0.99, "sl": px * 2, "sl_awal": px * 2, "tp2": px / 2, "risiko": 0.03,
             "risiko_modal": 0.25, "berlaku": self.b.now, "status": "tunggu", "tp1_kena": False, "funding": 0.0, "rr": 2.0, "volume_x": 2.0}
        X.isi(p, px, self.b.now)
        st = {**B.muat(), "posisi": [p]}
        self.b.now += 50 * JAM
        self.assertTrue(B.pantau_posisi(st, self.b.now))
        self.assertEqual((st["posisi"], len(self.isi_pesan("48 JAM HABIS · SHORT Y"))), ([], 1))

    # -------------------------------------------------------------- OKX
    def test_okx_daftar_koin(self):
        self.b.now = AWAL + 100 * HARI
        self.b.koin["kPEPE"] = self.btc * [1, 1000, 1000, 1000, 1000, 1]
        self.b.koin["LIT"] = self.btc * [1, 9, 9, 9, 9, 1]
        self.o.koin = {k: self.btc for k in ("ZIL", "X", "PEPE", "LIT", "BTC")}
        x = D.pasar()
        self.assertEqual({k for k in x if D.dari_okx(k)}, {"ZIL@OKX", "X@OKX", "PEPE@OKX", "LIT@OKX", "BTC@OKX"})      # saham, emas, pra-listing, dan perp berjaminan BTC tidak ikut
        z = x["ZIL@OKX"]
        self.assertAlmostEqual(z["volume"], 5e7)
        self.assertAlmostEqual(z["funding"], 0.0001 / 4)              # ditagih tiap 4 jam, dihitung per jam
        self.assertAlmostEqual(z["harga"], self.b.harga("BTC"))
        self.assertEqual((z["leverage"], z["tick"], "hl" in z, D.dipakai(z)), (20, 1e-7, False, True))
        self.assertEqual((x["PEPE@OKX"]["hl"]["koin"], D.dipakai(x["PEPE@OKX"]), D.dipakai(x["X@OKX"])), ("kPEPE", False, False))     # volumenya di Hyperliquid cukup
        self.assertNotIn("hl", x["LIT@OKX"])                          # simbol sama, harga jauh berbeda: koin lain
        self.b.volume = 5.9e6
        y = D.pasar()
        self.assertEqual((D.dipakai(y["X@OKX"]), D.dipakai(y["PEPE@OKX"])), (True, True))
        self.assertEqual([D.cari_nama(t, y) for t in ("zil", "ZILUSDT", "pepe", "X", "$zil", "ngasal")], ["ZIL@OKX", "ZIL@OKX", "kPEPE", "X", "ZIL@OKX", None])
        P.OKX_AKTIF = False
        try:
            self.assertFalse([k for k in D.pasar() if D.dari_okx(k)])
        finally:
            P.OKX_AKTIF = True
        self.assertEqual([D.dasar(k) for k in ("kPEPE", "PEPE@OKX", "ZIL@OKX", "SOL")], ["PEPE", "PEPE", "ZIL", "SOL"])
        self.assertEqual(M.info_koin("ZIL@OKX"), ("ZIL", "Zilliqa", "Layer 1"))

    def test_okx_candle_sama_dengan_hyperliquid(self):
        """Data yang sama lewat dua bursa harus menghasilkan candle yang sama, termasuk saat harus diambil beberapa kali."""
        self.b.now = AWAL + 120 * HARI + 7 * MENIT
        self.o.koin = {"X": self.btc, "BARU": self.btc[self.btc[:, 0] >= AWAL + 110 * HARI]}
        for tf, k in (("4h", {"jumlah": 400}), ("1h", {"jumlah": 300}), ("15m", {"jumlah": 260}), ("1m", {"mulai": self.b.now - 2 * JAM, "berjalan": True}),
                      ("15m", {"mulai": self.b.now - 20 * HARI}), ("1h", {"jumlah": 50, "akhir": self.b.now - 80 * HARI})):
            a, b = D.candle("X", tf, **k), D.candle("X@OKX", tf, **k)
            self.assertGreater(len(a), 40)
            np.testing.assert_allclose(a, b, rtol=1e-9)
        self.assertEqual(len(D.candle("BARU@OKX", "4h", 400)), 60)    # baru listing 10 hari
        self.assertEqual(len(D.candle("HILANG@OKX", "4h", 60)), 0)    # sudah dihapus dari OKX

    def test_okx_sinyal_sama_dengan_mesin_backtest(self):
        self.b.koin = {"BTC": self.btc}
        self.o.koin = {"ZIL": self.btc}
        dari, sampai, dapat = AWAL + 118 * HARI, AWAL + 139 * HARI, []
        asli = B.hitung_sinyal
        try:
            B.hitung_sinyal = lambda *a: (lambda r: (dapat.extend((s["arah"], s["waktu"], s["tf"], s["grade"], round(s["skor"], 6), round(s["rr"], 6)) for k, s, *_ in r if k == "ZIL@OKX"), r)[1])(asli(*a))
            self.putar(dari, sampai)
        finally:
            B.hitung_sinyal = asli
        harap = [(s["arah"], s["waktu"], s["tf"], s["grade"], round(s["skor"], 6), round(s["rr"], 6)) for s in sinyal(self.btc) if dari + 6 * JAM < s["waktu"] <= sampai]
        self.assertGreater(len(harap), 2)
        self.assertEqual(sorted(x for x in dapat if x[1] > dari + 6 * JAM), sorted(harap))

    def test_okx_isi_pesan(self):
        for hl in (None, 3e6):
            self.pesan.clear()
            for f in ("state.json", "jurnal.csv"):
                with contextlib.suppress(OSError):
                    os.remove(os.path.join(self.tmp.name, f))
            s = self.pilih(arah="LONG")
            self.b.koin = {"BTC": self.btc}
            self.o.koin = {"ZIL": self.btc}
            if hl:
                self.b.koin["ZIL"] = self.btc
                asli = self.b.jawab

                def sepi(isi, beban=20, coba=4):
                    x = asli(isi)
                    if isi["type"] == "metaAndAssetCtxs":
                        x[1][1]["dayNtlVlm"] = str(hl)
                    return x
                D._hl = sepi
            self.mulai(s)
            foto = [t for m, t in self.pesan if m == "sendPhoto" and "Zilliqa (ZIL)" in t]
            self.assertEqual(len(foto), 1)
            self.assertIn(f"SINYAL LONG PERP · GRADE {s['grade']} · OKX", foto[0])
            lanjut = next(t for t in self.isi_pesan("BATALKAN KALAU") if "OKX" in t)
            for x in ("pasang SL dan TP2 di OKX", "Volume 24 jam di OKX", "juga ada di Hyperliquid, tapi volumenya di sana hanya $3,0 juta" if hl else "tidak ada di Hyperliquid"):
                self.assertIn(x, lanjut)
            self.assertNotIn("@OKX", "".join(t for _, t in self.pesan))
            for t in self.isi_pesan("Bitcoin (BTC)"):                 # pesan koin Hyperliquid tidak ikut berubah
                self.assertNotIn("OKX", t)
            self.assertEqual([p["koin"] for p in B.muat()["posisi"] if "ZIL" in p["koin"]], ["ZIL@OKX"])

    def test_okx_mati_tidak_mengganggu_hyperliquid(self):
        s = self.pilih(arah="LONG")
        hasil = []
        for keadaan in ("tanpa", "mati", "candle rusak"):
            self.pesan.clear()
            for f in ("state.json", "jurnal.csv"):
                with contextlib.suppress(OSError):
                    os.remove(os.path.join(self.tmp.name, f))
            P.OKX_AKTIF, self.o.mati, self.o.rusak = keadaan != "tanpa", keadaan == "mati", ("market/candles", "market/history-candles") if keadaan == "candle rusak" else ()
            self.o.koin = {k: self.btc for k in ("ZIL", "ARB", "SUI", "UNI", "ADA")}
            try:
                self.putar(s["waktu"] - 7 * JAM, s["waktu"] + 6 * JAM)
            finally:
                P.OKX_AKTIF = True
            hasil.append([t for _, t in self.pesan if "OKX belum bisa dibaca" not in t and "LAPORAN" not in t])
            self.assertEqual(len(self.isi_pesan("OKX belum bisa dibaca")), keadaan == "mati")            # dikabari sekali saja
            self.assertFalse(self.isi_pesan("Bot belum bisa membaca data"))
        self.assertTrue(any("SINYAL LONG PERP" in t for t in hasil[0]))
        self.assertEqual(hasil[0], hasil[1])
        self.assertEqual(hasil[0], hasil[2])
        self.o.rusak, self.o.mati = (), True
        self.b.now += 900_000
        B.putaran()
        self.assertIn("OKX", B.muat()["sumber_mati"])
        self.b.now += 2 * JAM
        B.putaran()
        self.o.mati = False
        self.b.now += 900_000
        B.putaran()
        self.assertEqual(len(self.isi_pesan("OKX sudah bisa dibaca lagi")), 1)
        self.assertNotIn("OKX", B.muat()["sumber_mati"])

    def test_okx_berhenti_dicoba_kalau_mati(self):
        """Setelah 3 kali gagal, OKX tidak diminta lagi, supaya bot tidak lambat. Koin yang hilang dianggap tidak punya candle."""
        n, asli = [], D._sesi.get

        class Jawab:
            def __init__(self, kode, isi):
                self.status_code, self.isi = kode, isi

            def json(self):
                return self.isi
        try:
            D._okx.update(gagal=0, sampai=0.0)
            D._sesi.get = lambda url, **k: n.append(url) or Jawab(403, {})
            for _ in range(10):
                with self.assertRaises(D.GagalAmbil):
                    self.lama_okx("market/tickers", instType="SWAP")
            self.assertEqual(len(n), 3)
            D._okx.update(gagal=0, sampai=0.0)
            D._sesi.get = lambda url, **k: Jawab(200, {"code": "51001", "data": [], "msg": "tidak ada"})
            self.assertEqual(self.lama_okx("market/candles", instId="A-USDT-SWAP"), [])
            D._sesi.get = lambda url, **k: Jawab(200, {"code": "0", "data": [[1]], "msg": ""})
            self.assertEqual(self.lama_okx("market/candles", instId="A-USDT-SWAP"), [[1]])
        finally:
            D._sesi.get = asli
            D._okx.update(gagal=0, sampai=0.0)

    def test_okx_posisi_dan_perintah(self):
        self.o.koin = {"ZIL": self.btc, "X": self.btc}
        self.b.now = AWAL + 100 * HARI
        h = self.b.harga("X")
        self.assertIn("Dipantau: <b>ZIL (OKX)</b>", self.kirim_perintah(f"/pantau zil {h * 1.05:.4f}"))
        self.assertIn("ZIL (OKX)", self.kirim_perintah("/daftar"))
        self.assertIn("maupun OKX", self.kirim_perintah("/pantau NGASAL 1 2"))
        self.assertIn("1 area", self.kirim_perintah("/hapus ZIL"))
        p = {"id": "a", "koin": "ZIL@OKX", "arah": "SHORT", "grade": "AA", "skor": 85.0, "pola": "Pennant", "tf": "4h", "volume_x": 2.5, "waktu": self.b.now, "level": h * 1.02, "entry": h * 1.01,
             "batas": h, "sl": h * 1.5, "sl_awal": h * 1.5, "tp1": h * 0.7, "tp2": h * 0.5, "rr": 3.0, "risiko": 0.03, "risiko_modal": 0.35, "berlaku": self.b.now + 90 * MENIT, "funding": 0.0,
             "status": "tunggu", "tp1_kena": False, "leverage": 5, "tick": 1e-4}
        X.isi(p, h * 1.01, self.b.now)
        st = B.muat()
        st["posisi"].append(p)
        B.simpan(st)
        self.assertEqual(X.boleh_masuk([p], [], "ZIL", self.b.now), (False, "koin sedang dipegang"))   # koin yang sama di Hyperliquid juga ditahan
        self.assertEqual(X.boleh_masuk([{"koin": "kPEPE"}], [], "PEPE@OKX", self.b.now)[0], False)
        self.assertTrue(X.boleh_masuk([p], [], "X", self.b.now)[0])
        self.assertIn("SHORT ZIL (OKX)", self.kirim_perintah("/posisi"))
        self.assertIn("Pindahkan juga di OKX", self.kirim_perintah("/bep zil"))
        self.b.now += 3 * HARI                                        # posisi OKX dipantau sampai selesai, lalu dicatat
        self.assertTrue(B.pantau_posisi(st := B.muat(), self.b.now))
        self.assertEqual((st["posisi"], [j["koin"] for j in B.baca_jurnal()]), ([], ["ZIL@OKX"]))
        d = B.susun_laporan(st, self.b.now, D.pasar(), [], True)
        self.assertEqual((d["koin"]["jumlah"], d["koin"]["okx"]), (3, 1))                              # X dinilai dari Hyperliquid saja
        t = M.laporan(d, True)
        self.assertIn("(2 di Hyperliquid, 1 di OKX)", t)
        self.assertIn("<b>OKX</b>: 1 posisi", t)
        a = D.funding_dibayar("ZIL@OKX", self.b.now - HARI, self.b.now)
        self.assertAlmostEqual(a, 6 * 0.0001)

    def test_okx_harga_dibulatkan(self):
        self.assertEqual([X.bulat({"tick": 0.001}, 1.48734), X.bulat({"tick": 1e-7}, 0.00106311), X.bulat({}, 1.48734), X.bulat({"tick": 0.1}, 1.5)], [1.487, 0.0010631, 1.48734, 1.5])

    def test_sumber_berita(self):
        rss = "<rss><channel><item><title><![CDATA[Fed &amp; Bitcoin]]></title><link>https://a.com/1</link><pubDate>Thu, 01 Jan 2026 00:00:00 GMT</pubDate></item></channel></rss>"
        tg = ('x tgme_widget_message_wrap <div data-post="WatcherGuru/1"><div class="tgme_widget_message_text js">JUST IN: <b>SEC</b> sues</div>'
              '<time datetime="2026-01-01T00:00:00+00:00"></time>')
        asli, D.ambil = D.ambil, lambda url, **k: rss if "coindesk" in url or "decrypt" in url else tg if "t.me" in url else "<rusak"
        try:
            semua, hidup, mati = self.lama[4]()
        finally:
            D.ambil = asli
        self.assertEqual(sorted(hidup), ["Binance", "CoinDesk", "Decrypt", "Watcher Guru"])
        self.assertEqual(sorted(mati), ["Cointelegraph", "Federal Reserve", "The Block"])
        self.assertEqual({b["judul"] for b in semua}, {"Fed &amp; Bitcoin".replace("&amp;", "&"), "JUST IN: SEC sues"})

    def test_kalender(self):
        asli, D.ambil_json = D.ambil_json, lambda *a, **k: [
            {"title": "Core CPI m/m", "country": "USD", "date": "2026-04-10T08:30:00-04:00"}, {"title": "CPI y/y", "country": "USD", "date": "2026-04-10T08:30:00-04:00"},
            {"title": "CPI m/m", "country": "GBP", "date": "2026-04-12T08:30:00-04:00"}, {"title": "Federal Funds Rate", "country": "USD", "date": "2026-04-11T14:00:00-04:00"},
            {"title": "Unemployment Claims", "country": "USD", "date": "2026-04-11T08:30:00-04:00"}]
        try:
            x = self.lama[5]()
        finally:
            D.ambil_json = asli
        self.assertEqual([y["judul"] for y in x], ["CPI Amerika", "keputusan The Fed"])

    def test_koin_yang_dinilai(self):
        self.b.now = AWAL + 100 * HARI
        self.assertEqual(set(D.pasar()), {"BTC", "X"})                # PAXG dan koin yang sudah delisting tidak ikut
        self.assertEqual([D.cari_nama(x, ["kPEPE", "SOL"]) for x in ("pepe", "KPEPE", "$sol", "SOLUSDT", "ada")], ["kPEPE", "kPEPE", "SOL", "SOL", None])
        self.assertEqual(M.info_koin("kPEPE"), ("PEPE", "Pepe", "Meme"))
        self.assertEqual(M.info_koin("KOINBARU"), ("KOINBARU", "KOINBARU", "Crypto"))


class Pesan(unittest.TestCase):
    def test_angka(self):
        self.assertEqual([M.harga(x) for x in (104523.4, 1234.56, 104.4234, 0.0123456)], ["104523", "1234.6", "104.42", "0.012346"])
        self.assertEqual([M.persen(x) for x in (1.94, -0.52, -0.01)], ["+1,9%", "-0,5%", "0,0%"])
        t = AWAL + 10 * JAM
        self.assertEqual([M.jam(t), M.jam(t + 8 * JAM, t), M.jam(t + 3 * HARI, t)], ["17.00", "besok 01.00", "4 Jan 17.00"])
        self.assertEqual([Q.angka(x) for x in ("1.250,5", "1,250.5", "0,45", "1.25", "$120")], [1250.5, 1250.5, 0.45, 1.25, 120.0])


# ================================================================== backtest
class Backtest(unittest.TestCase):
    """Server tiruan dengan format file yang sama seperti arsip Binance dan API Hyperliquid."""

    def setUp(self):
        self.lama = (P.CACHE, U._unduh, U._hl, U.time.sleep, U.time.time)
        self.tmp = tempfile.TemporaryDirectory()
        P.CACHE, U.time.sleep = self.tmp.name, lambda s: None
        self.d = acak(20, 90, 0.01)
        U.time.time = lambda: (AWAL + 78 * HARI + 5_000_000) / 1000
        U._unduh, U._hl = self.arsip, self.hl

    def tearDown(self):
        P.CACHE, U._unduh, U._hl, U.time.sleep, U.time.time = self.lama
        self.tmp.cleanup()

    def arsip(self, alamat):
        nama = alamat.split("/")[-1][:-4]
        if not nama.startswith(("BTCUSDT", "1000PEPEUSDT", "SAMAUSDT")):
            return None
        t = [dt.datetime.fromtimestamp(x / 1000, dt.timezone.utc) for x in self.d[::288, 0]]
        if "fundingRate" in nama:
            isi = "calc_time,funding_interval_hours,last_funding_rate\n" + f"{AWAL},8,0.0001\n{AWAL + 8 * JAM},8,0.0002\n"
        else:
            sisa = nama.split("-5m-")[1]
            if len(sisa) == 7 and sisa == "2026-03":
                return None                                           # bulan berjalan belum ada
            pilih = np.repeat([f"{x:%Y-%m-%d}".startswith(sisa) for x in t], 288)
            if not pilih.any():
                return None
            kepala = "" if sisa == "2026-01" else "open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,taker_buy_quote_volume,ignore\n"
            isi = kepala + "".join(f"{int(x[0])},{x[1]:.9f},{x[2]:.9f},{x[3]:.9f},{x[4]:.9f},1,{int(x[0]) + M5 - 1},{x[5]:.2f},5,1,1,0\n" for x in self.d[pilih])
        f = io.BytesIO()
        with zipfile.ZipFile(f, "w") as z:
            z.writestr(nama + ".csv", isi)
        return f.getvalue()

    def hl(self, isi):
        if isi["type"] == "meta":
            return {"universe": [{"name": k} for k in ("BTC", "kPEPE", "SAMA", "SEPI", "HILANG", "PAXG")]}
        k, skala = isi["req"]["coin"], {"SAMA": 0.37}.get(isi["req"]["coin"], 1.0)
        vol = 1e3 if k == "SEPI" else 2e7
        return [{"t": AWAL + i * HARI, "o": "1", "h": str(x), "l": str(x), "c": str(x), "v": str(vol / x), "n": 1} for i, x in enumerate(self.d[287::288, 4] * skala)]

    def test_dari_unduh_sampai_laporan(self):
        import backtest as K
        bahan, mulai, akhir, gagal = U.siapkan(40, None, lambda t: None)
        self.assertEqual({k: x["simbol"] for k, x in bahan.items()}, {"BTC": "BTCUSDT", "kPEPE": "1000PEPEUSDT"})
        self.assertEqual(gagal, ["HILANG", "SAMA"])                   # SAMA: namanya sama, harganya beda jauh
        self.assertEqual((akhir - mulai) / HARI, 40)
        K.catat = lambda t: None
        teks = K.simpan_hasil(K.hitung(bahan, mulai, akhir, gagal), self.tmp.name)
        for x in ("KESIMPULAN", "PER POLA", "Tidak ada di Binance", "HILANG", "H4 / H1 / M15"):
            self.assertIn(x, teks)

    def test_simulasi_kuota(self):
        candle = lambda baris: np.array([[AWAL + i * M5, *b, 1.0] for i, b in enumerate(baris)], float)
        s = {"arah": "LONG", "grade": "A", "skor": 75.0, "entry": 100.0, "sl": 99.0, "tp2": 103.0, "tf": "1h", "risiko": 0.01}
        d = {k: candle([(100, 100.2, 99.9, 100)] + [(100, 100.2, 98, 99)] * 40) for k in "ABCDEFG"}
        semua = [{**s, "koin": k, "waktu": AWAL + float(M5) * w, "j": w - 1} for k, w in (("A", 1), ("B", 1), ("C", 1), ("D", 1), ("E", 1), ("F", 5), ("G", 6))]
        catat = {}
        x = S.simulasi(semua, lambda k, a: d[k], {k: S.Funding(np.zeros((0, 2))) for k in d}, catat=catat)
        self.assertEqual([p["koin"] for p in x], ["A", "B", "C", "D"])
        self.assertEqual(catat, {"sudah 4 posisi": 1, "sudah 2 SL berturut-turut": 2})
        self.assertAlmostEqual(x[0]["hasil_r"], -1.15)

    def test_putusan_jujur(self):
        p = lambda r: [{"hasil_r": x, "hasil_persen": x, "waktu_keluar": i} for i, x in enumerate(r)]
        self.assertIn("TERLALU SEDIKIT", R.putusan(R.angka(p([3.0] * 10))))
        self.assertIn("BELUM TERBUKTI", R.putusan(R.angka(p([3.0, -1, -1, -0.9] * 20))))
        self.assertIn("RUGI", R.putusan(R.angka(p([-1.0, 0.1] * 50))))


if __name__ == "__main__":
    print("Menjalankan semua tes. Biasanya selesai dalam 1 menit...")
    unittest.main()
