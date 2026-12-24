"""Pengambil data live: Hyperliquid (API resmi, tanpa kunci) dan halaman berita."""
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
    return hasil


def candle(koin, tf, jumlah=None, mulai=None, akhir=None, berjalan=False):
    """Candle [waktu, open, high, low, close, volume USD]. Candle yang belum ditutup hanya ikut kalau berjalan=True."""
    kini = sekarang_ms()
    akhir = akhir or kini
    if mulai is None:
        mulai = akhir - (jumlah + 1) * MS[tf]
    n = max(1, (akhir - mulai) // MS[tf])
    x = _hl({"type": "candleSnapshot", "req": {"coin": koin, "interval": tf, "startTime": int(mulai), "endTime": int(akhir)}}, 20 + n // 60)
    d = np.array([[c["t"], *(float(c[k]) for k in "ohlc"), float(c["v"]) * (float(c["h"]) + float(c["l"]) + float(c["c"])) / 3] for c in x or []], float)
    d = d.reshape(-1, 6)
    if not berjalan:
        d = d[d[:, 0] + MS[tf] <= kini]
    return d[np.unique(d[:, 0], return_index=True)[1]] if len(d) else d


def buku(koin):
    """(harga beli terbaik, harga jual terbaik, jam server) saat ini."""
    x = _hl({"type": "l2Book", "coin": koin}, 2)
    try:
        return float(x["levels"][0][0]["px"]), float(x["levels"][1][0]["px"]), int(x.get("time") or 0)
    except (KeyError, IndexError, TypeError):
        raise GagalAmbil(f"Hyperliquid: order book {koin} kosong")


def funding_dibayar(koin, mulai, akhir):
    """Total funding (pecahan) yang dibayar LONG selama mulai..akhir. Hyperliquid menagih tiap jam."""
    x = _hl({"type": "fundingHistory", "coin": koin, "startTime": int(mulai), "endTime": int(akhir)}, 25)
    return float(sum(float(c["fundingRate"]) for c in x or [] if mulai < c["time"] <= akhir))


def cari_nama(teks, daftar):
    """'pepe' atau 'PEPE' -> 'kPEPE' (nama persis di Hyperliquid), atau None."""
    besar = {k.upper(): k for k in daftar}
    t = teks.upper().lstrip("$")
    for akhiran in ("", "-PERP", "PERP", "USDT", "USDC", "USD"):
        inti = t[:len(t) - len(akhiran)] if akhiran and t.endswith(akhiran) else t if not akhiran else ""
        for c in (inti, "K" + inti):
            if inti and c in besar:
                return besar[c]
    return None
