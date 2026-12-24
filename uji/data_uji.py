"""
PENGAMBIL DATA. Semua yang sudah diunduh disimpan di folder cache, jadi kalau terputus tinggal dijalankan lagi.
Hyperliquid : daftar koin perp dan volume harian (API resmi, tanpa kunci)
Binance     : candle M5 dan funding perpetual (arsip publik data.binance.vision, tanpa kunci)
"""
import datetime as dt
import io
import os
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import requests
import _jalur  # noqa: F401
import pengaturan as P

HL = "https://api.hyperliquid.xyz/info"
ARSIP = "https://data.binance.vision/data/futures/um"
HARI = 86_400_000
NAMA_LAIN = {"MATIC": "POL", "RNDR": "RENDER", "FTM": "S", "JELLY": "JELLYJELLY"}
_sesi = requests.Session()

COBA = 6                                                              # percobaan ulang kalau jaringan gangguan


class GagalAmbil(Exception):
    pass


def _hl(isi):
    ket = ""
    for n in range(COBA):
        try:
            r = _sesi.post(HL, json=isi, timeout=30)
            if r.status_code == 200:
                return r.json()
            ket = f"HTTP {r.status_code}"
        except requests.RequestException as x:
            ket = type(x).__name__
        time.sleep(15 if "429" in ket else 3 * (n + 1))
    raise GagalAmbil(f"Hyperliquid tidak bisa dihubungi ({ket})")


def _unduh(alamat):
    """Isi file, atau None kalau memang tidak ada (404)."""
    ket = ""
    for n in range(COBA):
        try:
            r = _sesi.get(alamat, timeout=60)
            if r.status_code == 404:
                return None
            if r.status_code == 200:
                return r.content
            ket = f"HTTP {r.status_code}"
        except requests.RequestException as x:
            ket = type(x).__name__
        time.sleep(3 * (n + 1))
    raise GagalAmbil(f"arsip Binance tidak bisa dihubungi ({ket})")


def _simpan(path, x):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "wb") as f:                              # file sementara, supaya tidak rusak kalau terputus
        np.save(f, x)
    os.replace(path + ".tmp", path)


# ------------------------------------------------------------------ Hyperliquid
def daftar_koin():
    """Semua koin perp crypto Hyperliquid, termasuk yang sudah dihapus supaya hasilnya tidak terlalu indah."""
    x = _hl({"type": "meta"})["universe"]
    return [k["name"] for k in x if k["name"] not in P.BUKAN_CRYPTO and ":" not in k["name"]]


def volume_hl(koin, hari_ini):
    """[waktu, volume USD, harga tutup] per hari sejak listing. Disimpan per tanggal."""
    path = os.path.join(P.CACHE, "hyperliquid", f"{_aman(koin)}_{hari_ini // HARI}.npy")
    if os.path.exists(path):
        return np.load(path)
    x = _hl({"type": "candleSnapshot", "req": {"coin": koin, "interval": "1d", "startTime": 0, "endTime": hari_ini}})
    a = np.array([[c["t"], float(c["v"]) * (float(c["h"]) + float(c["l"]) + float(c["c"])) / 3, float(c["c"])] for c in x or []], float)
    a = a.reshape(-1, 3)
    _simpan(path, a[a[:, 0] + HARI <= hari_ini])
    time.sleep(1.3)                                                   # batas kecepatan Hyperliquid
    return np.load(path)


def _aman(nama):
    return re.sub(r"[^A-Za-z0-9]", lambda m: f"_{ord(m.group())}", nama) + ("_k" if nama[:1] == "k" else "")


# ------------------------------------------------------------------ Binance
def _csv(isi, kolom):
    with zipfile.ZipFile(io.BytesIO(isi)) as z:
        teks = z.read(z.namelist()[0])
    if not teks.strip():
        return np.zeros((0, len(kolom)))
    kepala = 0 if teks[:1].isdigit() else 1
    return np.loadtxt(io.BytesIO(teks), delimiter=",", usecols=kolom, skiprows=kepala, ndmin=2)


def _bulan(mulai, akhir):
    a, b = (dt.datetime.fromtimestamp(x / 1000, dt.timezone.utc) for x in (mulai, akhir))
    y, m = a.year, a.month
    while (y, m) <= (b.year, b.month):
        yield y, m
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)


def _bagian(simbol, jenis, nama):
    """Satu file arsip, atau None kalau tidak ada."""
    path = os.path.join(P.CACHE, "binance", simbol, nama + ".npy")
    if os.path.exists(path):
        return np.load(path)
    isi = _unduh(f"{ARSIP}/{jenis}/{simbol}/" + ("5m/" if "klines" in jenis else "") + nama + ".zip")
    if isi is None:
        return None
    x = _csv(isi, (0, 1, 2, 3, 4, 7) if "klines" in jenis else (0, 2))
    if len(x) and x[0, 0] > 1e14:                                     # sebagian arsip memakai mikrodetik
        x[:, 0] //= 1000
    _simpan(path, x)
    return x


def candle_m5(simbol, mulai, akhir):
    """Candle M5 [waktu, open, high, low, close, volume USD]. File bulanan, dan harian untuk bulan yang belum lengkap."""
    potong, kosong = [], np.zeros((0, 6))
    for y, m in _bulan(mulai, akhir):
        awal = dt.datetime(y, m, 1, tzinfo=dt.timezone.utc)
        berikut = dt.datetime(y + m // 12, m % 12 + 1, 1, tzinfo=dt.timezone.utc)
        lengkap = berikut.timestamp() * 1000 <= akhir
        x = _bagian(simbol, "monthly/klines", f"{simbol}-5m-{y}-{m:02d}") if lengkap else None
        if x is not None:
            potong.append(x)
        elif potong and berikut.timestamp() * 1000 > akhir - 12 * HARI:  # bulan berjalan atau arsip bulanannya belum terbit
            h = awal
            while h < berikut and h.timestamp() * 1000 + HARI <= akhir:
                x = _bagian(simbol, "daily/klines", f"{simbol}-5m-{h:%Y-%m-%d}")
                if x is not None:
                    potong.append(x)
                h += dt.timedelta(days=1)
    d = np.concatenate(potong or [kosong])
    d = d[np.isfinite(d).all(axis=1) & (d[:, 3] > 0) & (d[:, 0] >= mulai) & (d[:, 0] < akhir)]
    return d[np.unique(d[:, 0], return_index=True)[1]]


def funding(simbol, mulai, akhir):
    """[waktu, rate]. Bulan berjalan belum ada di arsip, jadi memakai rate terakhir."""
    x = [_bagian(simbol, "monthly/fundingRate", f"{simbol}-fundingRate-{y}-{m:02d}") for y, m in _bulan(mulai, akhir)]
    x = np.concatenate([a for a in x if a is not None] or [np.zeros((0, 2))])
    return x[np.argsort(x[:, 0])]


def cari_simbol(koin, hl, mulai, akhir):
    """
    Nama koin yang sama di Binance: (simbol, candle). Harga penutupannya dicocokkan dengan Hyperliquid,
    supaya koin yang kebetulan bernama sama tidak ikut terpakai.
    """
    inti = koin[1:] if koin[:1] == "k" and koin[1:].isupper() else koin
    calon = [inti, "1000" + inti, "1000000" + inti, "1M" + inti] + ([NAMA_LAIN[inti]] if inti in NAMA_LAIN else [])
    for c in calon:
        d = candle_m5(c + "USDT", mulai, akhir)
        if len(d) < 288 * 10:
            continue
        hari = d[:, 0] // HARI
        ujung = np.r_[np.flatnonzero(np.diff(hari)), len(d) - 1]
        _, a, b = np.intersect1d(hari[ujung], hl[:, 0] // HARI, return_indices=True)
        if len(a) < 5:
            continue
        skala = np.log10(d[ujung[a], 4] / hl[b, 2])
        if np.median(abs(skala - np.round(np.median(skala)))) < 0.01:  # sama persis atau berbeda 1.000x (misalnya kPEPE)
            return c + "USDT", d
    return None, None


# ------------------------------------------------------------------ semuanya
def siapkan(hari, koin_pilihan=None, catat=print):
    """Unduh semua yang dibutuhkan. Hasil: dict koin -> {simbol, m5, funding, volume}, awal & akhir periode."""
    kini = int(time.time() * 1000) // HARI * HARI                      # sampai kemarin (hari UTC yang sudah lengkap)
    mulai = kini - hari * HARI
    panas = mulai - 30 * HARI                                          # pemanasan EMA50 H4
    catat("1/3 Mengambil daftar koin dan volume Hyperliquid...")
    nama = daftar_koin()
    if koin_pilihan:
        nama = [k for k in nama if k.upper() in koin_pilihan or k == "BTC"]
    vol, gagal = {}, []
    for n, k in enumerate(nama):
        v = volume_hl(k, kini)
        if len(v) and (v[v[:, 0] >= mulai - HARI, 1] >= P.VOLUME_MIN).any() or k == "BTC":
            vol[k] = v
        if (n + 1) % 25 == 0:
            catat(f"    {n + 1}/{len(nama)} koin dicek")
    catat(f"    {len(vol)} koin pernah bervolume minimal ${P.VOLUME_MIN / 1e6:.0f} juta per hari dalam {hari} hari terakhir")
    catat("2/3 Mengunduh candle M5 Binance Futures. Pertama kali bisa lama, silakan ditinggal...")
    hasil, selesai = {}, [0]

    def satu(k):
        try:
            simbol, d = cari_simbol(k, vol[k], panas, kini)
            if simbol:
                hasil[k] = {"simbol": simbol, "m5": d, "funding": funding(simbol, panas, kini), "volume": vol[k]}
            else:
                gagal.append(k)
        finally:
            selesai[0] += 1
            catat(f"    {selesai[0]}/{len(vol)} {k}")
    with ThreadPoolExecutor(4) as kolam:
        list(kolam.map(satu, vol))
    if "BTC" not in hasil:
        raise GagalAmbil("candle BTC tidak lengkap")
    if gagal:
        catat(f"    Tidak ada di Binance Futures, jadi tidak ikut diuji: {', '.join(sorted(gagal))}")
    return hasil, mulai, kini, sorted(gagal)


def cek_koneksi():
    """Tes cepat: kedua sumber harus OK."""
    global COBA
    COBA, ok = 2, True
    for nama, f in (("Hyperliquid", lambda: f"{len(daftar_koin())} koin perp"),
                    ("Binance (arsip)", lambda: f"{len(_csv(_unduh(ARSIP + '/monthly/klines/BTCUSDT/5m/BTCUSDT-5m-2026-01.zip'), (0, 4)))} candle contoh")):
        try:
            print(f"  OK     {nama}: {f()}")
        except Exception as x:
            ok = False
            print(f"  GAGAL  {nama}: {x if isinstance(x, GagalAmbil) else type(x).__name__}")
    return ok
