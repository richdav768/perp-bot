"""Pengambil data live: Hyperliquid dan OKX (API resmi, tanpa kunci), serta halaman berita."""
import json
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import requests
import pengaturan as P

HL = "https://api.hyperliquid.xyz/info"
MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}
_sesi = requests.Session()
_sesi.headers["User-Agent"] = "Mozilla/5.0 (compatible; perp-signal-bot/1.0)"


class GagalAmbil(Exception):
    pass


def sekarang_ms():
    return int(time.time() * 1000)


def ambil(url, coba=3, tunggu=20):
    akhir = "?"
    for n in range(coba):
        try:
            r = _sesi.get(url, timeout=tunggu)
            if r.status_code == 200:
                return r.text
            akhir = f"HTTP {r.status_code}"
            if r.status_code in (400, 401, 403, 404, 451):
                break
        except requests.RequestException as e:
            akhir = type(e).__name__
        time.sleep(1.5 * (n + 1))
    raise GagalAmbil(f"{url.split('?')[0]}: {akhir}")


def ambil_json(url, **k):
    try:
        return json.loads(ambil(url, **k))
    except ValueError:
        raise GagalAmbil(f"{url.split('?')[0]}: isi bukan JSON")


def banyak(f, daftar, pekerja=4):
    """Jalankan f untuk tiap isi daftar secara bersamaan. Yang gagal tidak ikut di hasil."""
    def satu(x):
        try:
            return x, f(x)
        except GagalAmbil:
            return x, None
    with ThreadPoolExecutor(pekerja) as kolam:
        return {x: h for x, h in kolam.map(satu, daftar) if h is not None}


# ================================================================== Hyperliquid
BATAS_BEBAN = 1000                                                     # batas resminya 1200 per menit per IP
_beban, _kunci = deque(), threading.Lock()


def _antre(beban):
    """Menahan permintaan supaya tidak melewati batas kecepatan Hyperliquid."""
    while True:
        with _kunci:
            kini = time.monotonic()
            while _beban and kini - _beban[0][0] > 60:
                _beban.popleft()
            if sum(b for _, b in _beban) + beban <= BATAS_BEBAN:
                _beban.append((kini, beban))
                return
        time.sleep(0.5)


def _hl(isi, beban=20, coba=4):
    akhir = "?"
    for n in range(coba):
        _antre(beban)
        try:
            r = _sesi.post(HL, json=isi, timeout=20)
            if r.status_code == 200:
                return r.json()
            akhir = f"HTTP {r.status_code}"
            if r.status_code in (400, 403, 404, 422):
                break
        except requests.RequestException as e:
            akhir = type(e).__name__
        except ValueError:
            akhir = "isi bukan JSON"
        if n < coba - 1:
            time.sleep(10 if "429" in akhir else 1.5 * (n + 1))
    raise GagalAmbil(f"Hyperliquid ({isi.get('type')}): {akhir}")


def pasar():
    """Semua perp crypto yang aktif: koin -> {volume, funding per jam, harga, leverage}."""
    x = _hl({"type": "metaAndAssetCtxs"})
    try:
        meta, isi = x[0]["universe"], x[1]
    except (KeyError, IndexError, TypeError):
        raise GagalAmbil("Hyperliquid: jawaban tidak dikenal")
    hasil = {}
    for m, c in zip(meta, isi):
        px = c.get("midPx") or c.get("markPx")
        if m.get("isDelisted") or not px or m["name"] in P.BUKAN_CRYPTO or ":" in m["name"]:
            continue
        hasil[m["name"]] = {"volume": float(c.get("dayNtlVlm") or 0), "funding": float(c.get("funding") or 0), "harga": float(px),
                            "leverage": int(m.get("maxLeverage") or 1)}
    if "BTC" not in hasil:
        raise GagalAmbil("Hyperliquid: data BTC tidak ada")
    global okx_gagal
    okx_gagal = None
    if P.OKX_AKTIF:                                                   # tambahan: kalau OKX bermasalah, koin Hyperliquid tetap dipakai
        try:
            hasil.update(_pasar_okx(hasil))
        except GagalAmbil as g:
            okx_gagal = str(g)
    return hasil


def candle(koin, tf, jumlah=None, mulai=None, akhir=None, berjalan=False):
    """Candle [waktu, open, high, low, close, volume USD]. Candle yang belum ditutup hanya ikut kalau berjalan=True."""
    kini = sekarang_ms()
    akhir = akhir or kini
    if mulai is None:
        mulai = akhir - (jumlah + 1) * MS[tf]
    if dari_okx(koin):
        return _candle_okx(koin, tf, int(mulai), int(akhir), kini, berjalan)
    n = max(1, (akhir - mulai) // MS[tf])
    x = _hl({"type": "candleSnapshot", "req": {"coin": koin, "interval": tf, "startTime": int(mulai), "endTime": int(akhir)}}, 20 + n // 60)
    d = np.array([[c["t"], *(float(c[k]) for k in "ohlc"), float(c["v"]) * (float(c["h"]) + float(c["l"]) + float(c["c"])) / 3] for c in x or []], float)
    d = d.reshape(-1, 6)
    if not berjalan:
        d = d[d[:, 0] + MS[tf] <= kini]
    return d[np.unique(d[:, 0], return_index=True)[1]] if len(d) else d


def buku(koin):
    """(harga beli terbaik, harga jual terbaik, jam server) saat ini."""
    if dari_okx(koin):
        return _buku_okx(koin)
    x = _hl({"type": "l2Book", "coin": koin}, 2)
    try:
        return float(x["levels"][0][0]["px"]), float(x["levels"][1][0]["px"]), int(x.get("time") or 0)
    except (KeyError, IndexError, TypeError):
        raise GagalAmbil(f"Hyperliquid: order book {koin} kosong")


def funding_dibayar(koin, mulai, akhir):
    """Total funding (pecahan) yang dibayar LONG selama mulai..akhir. Hyperliquid menagih tiap jam."""
    if dari_okx(koin):
        return _funding_okx(koin, mulai, akhir)
    x = _hl({"type": "fundingHistory", "coin": koin, "startTime": int(mulai), "endTime": int(akhir)}, 25)
    return float(sum(float(c["fundingRate"]) for c in x or [] if mulai < c["time"] <= akhir))


def cari_nama(teks, daftar):
    """'pepe' atau 'PEPE' -> 'kPEPE' (nama persis di Hyperliquid), atau None. Koin yang hanya ada di OKX: 'zil' -> 'ZIL@OKX'."""
    besar = {k.upper(): k for k in daftar}
    t = teks.upper().lstrip("$")
    for akhiran in ("", "-PERP", "PERP", "USDT", "USDC", "USD"):
        inti = t[:len(t) - len(akhiran)] if akhiran and t.endswith(akhiran) else t if not akhiran else ""
        for c in (inti, "K" + inti, inti + EKOR):
            if inti and c in besar:
                return besar[c]
    return None


# ================================================================== OKX (tambahan)
# Koin dari OKX diberi tanda di belakang namanya, misalnya "ZIL@OKX". Koin tanpa tanda = Hyperliquid.
OKX, EKOR = "https://www.okx.com/api/v5/", "@OKX"
BAR_OKX = {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "1H", "4h": "4H", "1d": "1Dutc"}
ISTIRAHAT_OKX = 600                                                    # detik: setelah 3 kali gagal berturut-turut, OKX tidak dicoba dulu
okx_gagal = None                                                       # alasan OKX tidak bisa dibaca di putaran terakhir, atau None
_okx = {"giliran": 0.0, "gagal": 0, "sampai": 0.0}
_kunci_okx = threading.Lock()


def dari_okx(koin):
    return koin.endswith(EKOR)


def bursa(koin):
    return "OKX" if dari_okx(koin) else "Hyperliquid"


def tanpa_bursa(koin):
    """'ZIL@OKX' -> 'ZIL'. Koin Hyperliquid tidak berubah."""
    return koin[:-len(EKOR)] if dari_okx(koin) else koin


def dasar(koin):
    """Simbol umum, untuk mengenali koin yang sama di dua bursa: 'kPEPE' dan 'PEPE@OKX' -> 'PEPE'."""
    k = tanpa_bursa(koin)
    return k[1:] if k[:1] == "k" and k[1:].isupper() else k


def dipakai(info):
    """False untuk koin OKX yang volumenya di Hyperliquid sudah cukup: koin itu dinilai dari Hyperliquid saja."""
    return not info.get("cadangan")


def _minta_okx(alamat, jeda=0.06, coba=3, **isi):
    """Satu permintaan ke OKX. Batas resminya 20-40 permintaan per 2 detik per IP."""
    if time.monotonic() < _okx["sampai"]:
        raise GagalAmbil("OKX: tidak merespons")
    akhir = "?"
    for n in range(coba):
        with _kunci_okx:
            tunggu = _okx["giliran"] - time.monotonic()
            _okx["giliran"] = max(time.monotonic(), _okx["giliran"]) + jeda
        if tunggu > 0:
            time.sleep(tunggu)
        try:
            r = _sesi.get(OKX + alamat, params=isi, timeout=12)
            if r.status_code == 200:
                x = r.json()
                if str(x.get("code")) == "0":
                    _okx["gagal"] = 0
                    return x.get("data") or []
                if str(x.get("code")) == "51001":                     # koinnya sudah tidak ada di OKX
                    return []
                akhir = f"kode {x.get('code')}"
            else:
                akhir = f"HTTP {r.status_code}"
                if r.status_code in (400, 401, 403, 404, 451):
                    break
        except requests.RequestException as e:
            akhir = type(e).__name__
        except (ValueError, AttributeError):
            akhir = "isi bukan JSON"
        if n < coba - 1:
            time.sleep(2 if "429" in akhir or "50011" in akhir else 1 * (n + 1))
    with _kunci_okx:
        _okx["gagal"] += 1
        if _okx["gagal"] >= 3:                                        # jangan sampai OKX yang mati memperlambat sinyal Hyperliquid
            _okx["gagal"], _okx["sampai"] = 0, time.monotonic() + ISTIRAHAT_OKX
    raise GagalAmbil(f"OKX ({alamat.split('/')[-1]}): {akhir}")


def _instrumen(koin):
    return f"{tanpa_bursa(koin)}-USDT-SWAP"


def _pasar_okx(hl):
    """
    Perp crypto USDT yang aktif di OKX, bentuknya sama dengan pasar(). Saham, emas, dan perp pra-listing tidak ikut.
    hl = pasar Hyperliquid, untuk menandai koin yang sama.
    """
    def angka(x):
        return float(x or 0)
    try:
        aktif = {i["instId"]: i for i in _minta_okx("public/instruments", instType="SWAP")
                 if str(i.get("instCategory")) == "1" and i.get("ctType") == "linear" and i.get("settleCcy") == "USDT" and i.get("state") == "live"
                 and i.get("ruleType", "normal") == "normal"}
        dana = {f["instId"]: f for f in _minta_okx("public/funding-rate", instId="ANY")}
        harga = _minta_okx("market/tickers", instType="SWAP")
        di_hl, hasil = {dasar(k): (k, x) for k, x in hl.items()}, {}
        for t in harga:
            i, f = aktif.get(t["instId"]), dana.get(t["instId"])
            nama, beli, jual, akhir = t["instId"].split("-")[0], angka(t.get("bidPx")), angka(t.get("askPx")), angka(t.get("last"))
            px = (beli + jual) / 2 if beli and jual else akhir
            if not i or not f or not px or nama in P.BUKAN_CRYPTO:
                continue
            jam = (angka(f.get("nextFundingTime")) - angka(f.get("fundingTime"))) / 3_600_000    # OKX menagih tiap 1-8 jam, dihitung jadi per jam
            x = {"volume": angka(t.get("volCcy24h")) * akhir, "funding": angka(f.get("fundingRate")) / (jam if 1 <= jam <= 24 else 8), "harga": px,
                 "leverage": max(1, int(angka(i.get("lever")))), "tick": angka(i.get("tickSz"))}
            if nama in di_hl:
                k, y = di_hl[nama]
                if 0.8 < y["harga"] / (px * (1000 if k != nama else 1)) < 1.25:    # simbolnya sama tapi harganya jauh berbeda = koin lain
                    x["hl"] = {"koin": k, "volume": y["volume"]}
                    x["cadangan"] = y["volume"] >= P.VOLUME_MIN
            hasil[nama + EKOR] = x
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        raise GagalAmbil("OKX: jawaban tidak dikenal")
    if not hasil:
        raise GagalAmbil("OKX: daftar koin kosong")
    return hasil


def _candle_okx(koin, tf, mulai, akhir, kini, berjalan):
    """OKX mengirim maksimal 300 candle sekali minta, dari yang terbaru. Yang lebih lama dari 1.440 candle ada di alamat 'history'."""
    baris, batas, lama = [], akhir + 1, kini - akhir > 1400 * MS[tf]
    while batas > mulai:
        x = _minta_okx("market/" + ("history-candles" if lama else "candles"), 0.12 if lama else 0.06, instId=_instrumen(koin), bar=BAR_OKX[tf], after=batas, limit=300)
        if x:
            baris += x
            batas = min(batas - 1, *(int(c[0]) for c in x))
        elif lama:
            break                                                     # memang belum ada data yang lebih lama
        else:
            lama = True
    try:
        d = np.array([[float(c[0]), *map(float, c[1:5]), float(c[7])] for c in baris], float).reshape(-1, 6)
    except (IndexError, TypeError, ValueError):
        raise GagalAmbil(f"OKX: candle {tanpa_bursa(koin)} tidak dikenal")
    d = d[(d[:, 0] >= mulai) & (d[:, 0] <= akhir)]
    if not berjalan:
        d = d[d[:, 0] + MS[tf] <= kini]
    return d[np.unique(d[:, 0], return_index=True)[1]] if len(d) else d


def _buku_okx(koin):
    x = _minta_okx("market/books", instId=_instrumen(koin), sz=1)
    try:
        return float(x[0]["bids"][0][0]), float(x[0]["asks"][0][0]), int(x[0].get("ts") or 0)
    except (KeyError, IndexError, TypeError, ValueError):
        raise GagalAmbil(f"OKX: order book {tanpa_bursa(koin)} kosong")


def _funding_okx(koin, mulai, akhir):
    x = _minta_okx("public/funding-rate-history", 0.12, instId=_instrumen(koin), limit=100)
    return float(sum(float(c.get("realizedRate") or c.get("fundingRate") or 0) for c in x if mulai < int(c["fundingTime"]) <= akhir))
