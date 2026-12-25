"""
PERP BOT - sinyal long & short perpetual Hyperliquid dan OKX grade A / AA / AAA ke Telegram.

  python bot.py telegram-test   cek Telegram dan cari Chat ID
  python bot.py cek             cek semua sumber data satu per satu
  python bot.py jalan           jalan terus, cek tiap 15 menit (laptop)
  python bot.py sekali          satu kali cek (dipakai GitHub Actions)
  python bot.py laporan         kirim laporan harian sekarang
"""
import argparse
import contextlib
import csv
import json
import os
import sys
import time
import traceback
try:
    for _lib in ("numpy", "requests", "PIL"):
        __import__(_lib)
except ImportError as x:
    sys.exit(f"Library '{x.name}' belum terpasang. Jalankan: python -m pip install -r requirements.txt")
import numpy as np
import agenda as G
import berita as N
import data as D
import gambar as I
import mesin as E
import pengaturan as P
import perintah as Q
import pesan as M
import posisi as X

JAM = 3_600_000
HARI = 86_400_000
RETEST_MS = P.RETEST_MAKS_CANDLE * D.MS[P.TF_ENTRY]                   # 6 jam
KOLOM_JURNAL = ["id", "koin", "arah", "grade", "skor", "pola", "tf", "volume_x", "waktu", "waktu_masuk", "waktu_keluar", "entry", "masuk", "sl_awal", "tp1",
                "tp2", "rr", "tp1_kena", "keluar", "alasan", "risiko_modal", "leverage", "biaya_funding", "hasil_r", "hasil_persen"]


def catat(x):
    print(f"[{M.wib(D.sekarang_ms()):%d/%m %H:%M}] {x}", flush=True)


# ================================================================== penyimpanan
def _path(n):
    return os.path.join(P.FOLDER_DATA, n)


def muat():
    st = {"posisi": [], "tunggu": [], "arah": {}, "btc": None, "scan_h4": 0, "scan_h1": 0, "berita": [], "hampir": [], "tanggal_laporan": "",
          "kalender": [], "kalender_ts": 0, "sumber_mati": {}, "bahaya_terkirim": [], "antrean": [], "gagal_sejak": 0, "gagal_dikabari": False,
          "area": [], "tg_offset": 0, "berhenti_kabar": 0, "minta_laporan": False}
    if os.path.exists(_path("state.json")):
        with open(_path("state.json"), encoding="utf-8") as f:
            st.update(json.load(f))
    return st


def simpan(st):
    """Tulis hanya kalau isinya berubah, lewat file sementara supaya tidak rusak kalau proses terputus."""
    os.makedirs(P.FOLDER_DATA, exist_ok=True)
    teks = json.dumps(st, ensure_ascii=False, sort_keys=True, indent=0, default=float)
    try:
        with open(_path("state.json"), encoding="utf-8") as f:
            if f.read() == teks:
                return False
    except OSError:
        pass
    with open(_path("state.tmp"), "w", encoding="utf-8") as f:
        f.write(teks)
    os.replace(_path("state.tmp"), _path("state.json"))
    return True


def tulis_jurnal(p):
    os.makedirs(P.FOLDER_DATA, exist_ok=True)
    baru = not os.path.exists(_path("jurnal.csv"))
    with open(_path("jurnal.csv"), "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, KOLOM_JURNAL, extrasaction="ignore")
        if baru:
            w.writeheader()
        w.writerow({**p, "hasil_r": round(p["hasil_r"], 4), "hasil_persen": round(p["hasil_persen"], 5), "biaya_funding": round(p["biaya_funding"], 7),
                    "rr": round(p["rr"], 2), "volume_x": round(p["volume_x"], 2)})


def baca_jurnal():
    try:
        with open(_path("jurnal.csv"), encoding="utf-8") as f:
            out = list(csv.DictReader(f))
    except OSError:
        return []
    for p in out:
        p.update(hasil_r=float(p["hasil_r"]), hasil_persen=float(p["hasil_persen"]), waktu_keluar=int(p["waktu_keluar"]))
    return out


# ================================================================== antrean pesan
def kabari(st, teks, foto=None, lanjutan=None):
    """Pesan masuk antrean dulu, jadi tidak hilang walaupun Telegram sedang gangguan."""
    now = D.sekarang_ms()
    st["antrean"].append({"teks": teks, "ts": now, **({"foto": foto} if foto else {})})
    if lanjutan:
        st["antrean"].append({"teks": lanjutan, "ts": now, "lanjutan": True})
    kirim_antrean(st)


def kirim_antrean(st):
    while st["antrean"]:
        x = st["antrean"][0]
        telat = D.sekarang_ms() - x["ts"]
        teks = x["teks"] if telat < JAM // 2 or x.get("lanjutan") else f"⏰ <i>Pesan ini tertunda {telat // 60_000} menit karena gangguan Telegram. Cek harga terbaru dulu.</i>\n{x['teks']}"
        foto = _path(os.path.join("gambar", x["foto"])) if x.get("foto") else None
        try:
            M.kirim(teks, foto)
        except M.GagalKirim as z:
            catat(f"Telegram gagal ({z}). {len(st['antrean'])} pesan disimpan untuk dicoba lagi.")
            return False
        st["antrean"].pop(0)
        if foto:
            _hapus_gambar(foto)
        simpan(st)
    return True


def _hapus_gambar(path):
    try:
        os.remove(path)
    except OSError:
        pass


def bersihkan_gambar(st):
    """Hapus gambar yang tidak lagi ditunggu antrean, supaya catatan bot tetap kecil."""
    folder, perlu = os.path.join(P.FOLDER_DATA, "gambar"), {x.get("foto") for x in st["antrean"]}
    if os.path.isdir(folder):
        for f in os.listdir(folder):
            if f not in perlu:
                _hapus_gambar(os.path.join(folder, f))


def buat_gambar(p, br, d, me):
    """
    Hasil: nama file, atau None. Gambar yang gagal dibuat tidak boleh menahan sinyalnya.
    d = candle H1/H4 tempat tembusan terjadi. Candle yang masih berjalan ditambahkan dari M15 supaya retest-nya kelihatan.
    """
    try:
        x = I.bentuk_gambar(br, d if p["arah"] == "LONG" else E.balik(d), p["arah"])
        sisa = me[me[:, E.T] >= d[-1, E.T] + D.MS[p["tf"]]]
        if len(sisa):
            d = np.vstack([d, [d[-1, E.T] + D.MS[p["tf"]], sisa[0, E.O], sisa[:, E.H].max(), sisa[:, E.Lo].min(), sisa[-1, E.C], sisa[:, E.V].sum()]])
        nama = "".join(k if k.isalnum() else "-" for k in p["id"]) + ".png"
        I.sinyal(p, x, d, _path(os.path.join("gambar", nama)))
        return nama
    except Exception as z:
        catat(f"Gambar {p['koin']} gagal dibuat ({type(z).__name__}: {z}). Sinyal dikirim tanpa gambar.")
        return None


# ================================================================== berita tiap 15 menit
def cek_berita(st, now):
    semua, hidup, mati = N.ambil_semua()
    for s in hidup:
        st["sumber_mati"].pop(s, None)
    for s in mati:
        st["sumber_mati"].setdefault(s, now)
    ada = {b["id"] for b in st["berita"]}
    pertama = not ada
    for b in sorted(semua, key=lambda b: b["ts"]):
        if b["id"] in ada or b["ts"] < now - 8 * HARI:
            continue
        ada.add(b["id"])
        b["poin"], b["ikon"] = N.nilai_penting(b)
        gawat = bool(N.BAHAYA.search(b["judul"]) or any(rx.search(b["judul"]) for rx in N.JARINGAN.values()))
        if b["poin"] < 4 and not gawat:
            continue
        st["berita"].append(b)
        if gawat and b["ts"] >= now - (6 * JAM if pertama else 24 * JAM):
            if N.DARURAT.search(b["judul"]) and not N.OPINI.search(b["judul"]):
                kabari(st, M.darurat(b))
            for p in st["posisi"]:
                simbol, nama, _ = M.info_koin(p["koin"])
                tanda = f"{p['koin']}:{b['id']}"
                if tanda not in st["bahaya_terkirim"] and N.judul_koin(b["judul"], simbol, nama, N.BAHAYA):
                    st["bahaya_terkirim"].append(tanda)
                    kabari(st, M.bahaya_posisi(p, b))
    st["berita"] = [b for b in st["berita"] if b["ts"] >= now - 14 * HARI][-700:]
    st["bahaya_terkirim"] = st["bahaya_terkirim"][-100:]
    return hidup


def perbarui_agenda(st, now):
    if now - st["kalender_ts"] >= 6 * JAM:
        try:
            st["kalender"], st["kalender_ts"] = N.ambil_kalender(), now
            st["sumber_mati"].pop("Kalender ekonomi", None)
        except (D.GagalAmbil, ValueError, TypeError, AttributeError):
            st["sumber_mati"].setdefault("Kalender ekonomi", now)
    return G.gabung(st["kalender"])


# ================================================================== posisi tiap 15 menit
def selesaikan(p):
    """Hitung hasil bersih posisi yang ditutup, lalu tulis ke jurnal."""
    try:
        f = D.funding_dibayar(p["koin"], p["waktu_masuk"], p["waktu_keluar"])
    except D.GagalAmbil:                                              # perkiraan dari funding saat sinyal
        f = X.arah(p) * p["funding"] * (p["waktu_keluar"] - p["waktu_masuk"]) / JAM
    X.hitung_hasil(p, f)
    tulis_jurnal(p)


def _tutup_di_bot(st, p):
    st["posisi"].remove(p)
    selesaikan(p)


def pantau_posisi(st, now):
    """Hasil: False kalau ada posisi yang harganya tidak bisa dibaca."""
    lengkap = True
    for p in st["posisi"][:]:
        tf = P.TF_PANTAU if now - p["sampai"] < 3 * HARI else "15m"   # Hyperliquid hanya menyimpan 5.000 candle terakhir
        try:
            c = D.candle(p["koin"], tf, mulai=p["sampai"], berjalan=True)
        except D.GagalAmbil as x:
            catat(f"Harga {p['koin']} belum bisa diambil: {x}")
            lengkap = False
            continue
        if p["status"] == "tunggu":
            r = X.proses_tunggu(p, c, now, D.MS[tf])
            if r and r != "terisi":
                st["posisi"].remove(p)
                kabari(st, M.batal(p, r.split(": ", 1)[1]))
                continue
            if r is None:
                continue
        else:
            r = None
        kejadian = X.proses(p, c, now, D.MS[tf])
        if p["status"] == "aktif" and now >= p["habis"] + JAM:        # candle-nya berhenti, misalnya koinnya dihapus dari Hyperliquid
            try:
                d = D.candle(p["koin"], "4h", 60)
            except D.GagalAmbil:
                d = c
            X._tutup(p, float(d[-1, E.C]) if len(d) else p["masuk"], p["habis"], "Waktu habis")
            kejadian.append("tutup")
        if r == "terisi":
            kabari(st, M.masuk_area(p, float(c[-1, E.C])))
        if "tutup" in kejadian:
            _tutup_di_bot(st, p)
            kabari(st, M.tutup(p))
        elif "tp1" in kejadian:
            kabari(st, M.tp1(p))
    awal = now // HARI * HARI                                         # jam 07.00 WIB
    if st["berhenti_kabar"] < awal and X.berhenti_hari_ini(baca_jurnal(), now):
        st["berhenti_kabar"] = now
        kabari(st, M.berhenti(now))
    return lengkap


# ================================================================== cari sinyal
def _tutup_terakhir(tf, now):
    """Waktu tutup candle terakhir, dengan jeda 20 detik supaya datanya sudah final."""
    return (now - 20_000) // D.MS[tf] * D.MS[tf]


def _candle_segar(koin, tf, jumlah, batas):
    d = D.candle(koin, tf, jumlah)
    if not len(d) or d[-1, E.T] + D.MS[tf] < batas:
        raise D.GagalAmbil(f"candle {M.TF[tf]} {koin} belum lengkap")
    return d


def perbarui_breakout(st, now, pasar):
    """Arah H4 tiap 4 jam dan breakout baru tiap 1 jam. Breakout yang ketemu disimpan untuk ditunggu retest-nya."""
    h4, h1 = _tutup_terakhir(P.TF_BESAR, now), _tutup_terakhir(P.TF_KECIL, now)
    if st["scan_h1"] >= h1:
        return
    ramai = sorted(k for k, x in pasar.items() if (x["volume"] >= P.VOLUME_PINDAI * P.VOLUME_MIN or k == "BTC") and D.dipakai(x))
    utama = lambda daftar: [k for k in daftar if not D.dari_okx(k)]   # koin OKX yang gagal dibaca tidak boleh menahan koin Hyperliquid
    semua = st["scan_h4"] < h4
    if semua:
        st["arah"] = {}
    perlu = [k for k in ramai if k not in st["arah"]]                 # koin yang baru ramai ikut dinilai tanpa menunggu candle H4 berikutnya
    empat, btc = {}, None
    if perlu:
        btc = _candle_segar("BTC", P.TF_BESAR, P.CANDLE_H4, h4)
        empat = D.banyak(lambda k: _candle_segar(k, P.TF_BESAR, P.CANDLE_H4, h4), perlu)
        if semua and len(utama(empat)) < 0.8 * len(utama(perlu)):
            raise D.GagalAmbil(f"candle H4 tidak lengkap ({len(utama(empat))}/{len(utama(perlu))} koin)")
        for k, d in empat.items():
            st["arah"][k] = E.arah_koin(d, btc)
        e = float(E.ema(btc[:, E.C], P.EMA_BIAS)[-1])
        st["btc"] = {"harga": float(btc[-1, E.C]), "jarak": float(btc[-1, E.C] / e - 1), "naik": bool(btc[-1, E.C] > e)}
        st["scan_h4"] = h4
    cocok = [k for k in ramai if st["arah"].get(k)]
    satu = D.banyak(lambda k: _candle_segar(k, P.TF_KECIL, P.CANDLE_H1, h1), cocok)
    if len(utama(satu)) < 0.8 * len(utama(cocok)):
        raise D.GagalAmbil(f"candle H1 tidak lengkap ({len(utama(satu))}/{len(utama(cocok))} koin)")
    ada = {(x["koin"], x["arah"], x["tf"], x["tutup"]) for x in st["tunggu"]}
    for k, d in satu.items():
        for x in E.tembusan_terbaru(d, empat.get(k), st["arah"][k], now - RETEST_MS):
            if (k, x["arah"], x["tf"], x["tutup"]) not in ada:
                st["tunggu"].append({"koin": k, **x})
    st["scan_h1"] = h1
    catat(f"Breakout diperbarui: {len(ramai)} koin, {len(cocok)} searah dengan BTC, {len(menunggu(st))} breakout menunggu retest.")


def menunggu(st):
    """Breakout yang masih menunggu retest. Yang sudah selesai tetap dicatat 6 jam supaya tidak dihitung dua kali."""
    return [x for x in st["tunggu"] if not x.get("selesai")]


def cari_konfirmasi(st, now):
    """Tiap 15 menit: breakout mana yang baru saja retest dan memantul di M15?"""
    lebar, m15 = D.MS[P.TF_ENTRY], _tutup_terakhir(P.TF_ENTRY, now)
    st["tunggu"] = [x for x in st["tunggu"] if now < x["tutup"] + RETEST_MS + P.SINYAL_TELAT_MENIT * 60_000]
    cek = [x for x in menunggu(st) if st["arah"].get(x["koin"]) == x["arah"] and x["tutup"] < m15]
    awal = {}
    for x in cek:
        awal[x["koin"]] = min(awal.get(x["koin"], x["tutup"]), x["tutup"])
    candle = D.banyak(lambda k: D.candle(k, P.TF_ENTRY, mulai=int(awal[k] - 3 * lebar)), list(awal))
    calon = []
    for x in cek:
        me = candle.get(x["koin"])
        if me is None or len(me) < 4 or me[-1, E.T] + lebar < m15:
            continue                                                  # candle belum lengkap: dicoba lagi di putaran berikutnya
        r = E.cari_entry(me if x["arah"] == "LONG" else E.balik(me), x, x["atr_h1"])
        if isinstance(r, str):
            x["selesai"] = r == "tembusan gagal" or m15 >= x["tutup"] + RETEST_MS
            continue
        x["selesai"] = True                                           # satu breakout hanya punya satu konfirmasi, yaitu yang pertama
        waktu = me[r[0], E.T] + lebar
        if now - waktu <= P.SINYAL_TELAT_MENIT * 60_000:
            calon.append(x)
    return calon


def hitung_sinyal(st, calon, now):
    """
    Hitung ulang dari awal dengan fungsi yang sama persis dengan backtest.
    Hasil: daftar (koin, sinyal, candle H1, H4, M15). Yang datanya gagal diambil dikembalikan ke daftar tunggu.
    """
    if not calon:
        return []
    try:
        btc = D.candle("BTC", P.TF_BESAR, P.CANDLE_H4)
    except D.GagalAmbil:
        for x in calon:
            x["selesai"] = False
        raise
    hasil = []
    for x in calon:
        k = x["koin"]
        try:
            dk, db, me = D.candle(k, P.TF_KECIL, P.CANDLE_H1), D.candle(k, P.TF_BESAR, P.CANDLE_H4), D.candle(k, P.TF_ENTRY, 260)
        except D.GagalAmbil as z:
            catat(f"{x['arah']} {k} belum bisa dihitung: {z}")
            x["selesai"] = False
            continue
        alasan = {}
        c = [y for y in E.calon_dari(dk, db, me, btc, x["arah"], mulai=now - (P.DUA_TF_JAM + 7) * JAM) if y["tf"] == x["tf"] and y["br"]["tutup"] == x["tutup"]]
        s = E.jadikan_sinyal(c[0], alasan) if c else None
        if s:
            hasil.append((k, s, dk, db, me))
        else:
            catat(f"{x['arah']} {k}: retest terkonfirmasi, tapi {next(iter(alasan), 'arah H4 atau BTC tidak mendukung')}.")
    return hasil


def _hampir(st, now, koin, arah, alasan):
    st["hampir"] = [x for x in st["hampir"] if x["ts"] >= now - HARI and (x["koin"], x["arah"]) != (koin, arah)]
    st["hampir"].append({"koin": koin, "arah": arah, "alasan": alasan, "ts": now})
    catat(f"{arah} {koin} tidak dikirim: {alasan}")


PINDAH = "koin ini sekarang dinilai dari Hyperliquid, karena volumenya di sana sudah cukup"


def syarat_lain(st, now, s, k, info, db, jadwal, hidup):
    """Syarat wajib di luar chart. Hasil: (alasan ditolak atau None, spread, harga tengah)."""
    if info is None:
        return f"koinnya tidak aktif lagi di {D.bursa(k)}" if not (D.dari_okx(k) and D.okx_gagal) else "OKX sedang tidak bisa dibaca", 0, 0
    if not D.dipakai(info):
        return PINDAH, 0, 0
    if info["volume"] < P.VOLUME_MIN:
        return f"volume 24 jam baru ${M.angka(info['volume'] / 1e6)} juta", 0, 0
    if db[0, E.T] > now - P.UMUR_LISTING_HARI * HARI:
        return f"listing belum {P.UMUR_LISTING_HARI} hari", 0, 0
    if info["funding"] * (1 if s["arah"] == "LONG" else -1) > P.FUNDING_MAKS_PER_JAM:
        return f"funding terlalu mahal ({M.persen(abs(info['funding']) * 100, 4, False)} per jam)", 0, 0
    a = G.menahan(jadwal, now)
    if a:
        return f"dekat jadwal {a['judul']} jam {M.jam(a['ts'])}", 0, 0
    if s["arah"] == "LONG":
        simbol, nama, _ = M.info_koin(k)
        b = N.bahaya_untuk(simbol, nama, st["berita"], now)
        if b:
            return f"ada berita bahaya: {b[-1]['judul'][:90]}", 0, 0
        if len(hidup) < P.SUMBER_BERITA_MIN:
            return "berita tidak bisa dicek, karena sumber yang hidup kurang dari 2", 0, 0
    beli, jual, _ = D.buku(k)
    tengah = (beli + jual) / 2
    if (jual - beli) / tengah > P.SPREAD_MAKS:
        return f"spread {M.persen((jual - beli) / tengah * 100, 3, False)}, di atas 0,05%", 0, 0
    return None, (jual - beli) / tengah, tengah


def cari_sinyal(st, now, pasar, jadwal, hidup):
    perbarui_breakout(st, now, pasar)
    lolos = hitung_sinyal(st, cari_konfirmasi(st, now), now)
    lolos.sort(key=lambda z: (z[1]["waktu"], -list(P.GRADE).index(z[1]["grade"]), -z[1]["skor"], z[0], z[1]["arah"]))
    for k, s, dk, db, me in lolos:
        try:
            _kirim_sinyal(st, now, k, s, dk, db, me, pasar.get(k), jadwal, hidup)
        except D.GagalAmbil as z:
            _hampir(st, now, k, s["arah"], f"grade {s['grade']}, tapi data terakhirnya gagal diambil ({z})")


def _kirim_sinyal(st, now, k, s, dk, db, me, info, jadwal, hidup):
    alasan, spread, harga = syarat_lain(st, now, s, k, info, db, jadwal, hidup)
    if not alasan:
        boleh, kenapa = X.boleh_masuk(st["posisi"], baca_jurnal(), k, now)
        alasan = None if boleh else kenapa
    if not alasan:
        habis = int(s["waktu"]) + P.SINYAL_BERLAKU_MENIT * 60_000
        p = X.buat(s, k, info, spread, G.berikutnya(jadwal, now, habis + P.AGENDA_JAM * JAM))
        alasan = X.sudah_lewat(p, D.candle(k, P.TF_PANTAU, mulai=p["waktu"], berjalan=True))
    if alasan in ("koin sedang dipegang", PINDAH):
        return catat(f"{s['arah']} {k} grade {s['grade']} dilewati: {alasan}.")
    if alasan:
        return _hampir(st, now, k, s["arah"], f"grade {s['grade']} skor {M.angka(s['skor'])}, tapi {alasan}")
    if X.di_area(p, harga):
        X.isi(p, harga, now)
    else:
        p["sampai"] = now // X.MENIT * X.MENIT + X.MENIT
    st["posisi"].append(p)
    foto = buat_gambar(p, s["br"], dk if s["tf"] == P.TF_KECIL else db, me)
    teks, lanjutan = M.sinyal(p, harga)
    kabari(st, teks, foto, lanjutan)
    catat(f"SINYAL {p['arah']} {k} grade {p['grade']} dikirim ({p['status']}).")


# ================================================================== laporan
def susun_laporan(st, now, pasar, jadwal, mingguan):
    rentang = 7 * HARI if mingguan else HARI
    berita = sorted([b for b in st["berita"] if b["ts"] >= now - rentang and b.get("poin", 0) >= 4], key=lambda b: (-b["poin"], -b["ts"]))
    ramai = [k for k, x in pasar.items() if x["volume"] >= P.VOLUME_MIN and D.dipakai(x)]
    jurnal = baca_jurnal()
    return {"now": now, "btc": st["btc"], "aktif": st["posisi"], "harga": {k: x["harga"] for k, x in pasar.items()}, "jurnal": jurnal,
            "koin": {"jumlah": len(ramai), "searah": sum(bool(st["arah"].get(k)) for k in ramai), "tunggu": len(menunggu(st)),
                     "okx": sum(map(D.dari_okx, ramai))},
            "berhenti": X.berhenti_hari_ini(jurnal, now), "area": st["area"], "hampir": [x for x in st["hampir"] if x["ts"] >= now - HARI],
            "berita": berita[:10 if mingguan else 7], "agenda": [a for a in jadwal if now <= a["ts"] <= now + (7 if mingguan else 2) * HARI],
            "masalah": [s for s, t in st["sumber_mati"].items() if now - t >= 12 * JAM]}


# ================================================================== tambahan: kabar kalau OKX bermasalah
def cek_okx(st, now):
    """OKX yang mati tidak menghentikan bot. Pengguna dikabari sekali setelah 1 jam, dan sekali lagi saat pulih."""
    if D.okx_gagal:
        st["okx_sejak"] = st.get("okx_sejak") or now
        st["sumber_mati"].setdefault("OKX", st["okx_sejak"])
        catat(f"OKX dilewati di putaran ini: {D.okx_gagal}")
        if now - st["okx_sejak"] >= P.GAGAL_KABARI_JAM * JAM and not st.get("okx_dikabari"):
            st["okx_dikabari"] = True
            kabari(st, f"🔧 <b>OKX belum bisa dibaca sejak {M.tgl(st['okx_sejak'], jam=True)}</b>\n{M.e(D.okx_gagal)}\n"
                       "Bot tetap jalan seperti biasa untuk koin Hyperliquid. Sinyal dari OKX menyusul kalau sudah pulih.")
        return
    if st.pop("okx_dikabari", False):
        kabari(st, "✅ <b>OKX sudah bisa dibaca lagi.</b>")
    st.pop("okx_sejak", None)
    st["sumber_mati"].pop("OKX", None)


# ================================================================== satu putaran (tiap 15 menit)
def _aman(nama, f, *a):
    """Bagian tambahan yang error tidak boleh menghentikan pencarian sinyal dan pemantauan posisi."""
    try:
        return f(*a)
    except Exception as x:
        catat(f"{nama} dilewati: {type(x).__name__}")
        traceback.print_exc()
        return None


def putaran(paksa_laporan=False):
    now, st, masalah = D.sekarang_ms(), muat(), None
    try:
        kirim_antrean(st)
        bersihkan_gambar(st)
        _aman("Perintah Telegram", Q.jalankan, st, now, kabari, selesaikan)
        lengkap = pantau_posisi(st, now)                              # posisi didahulukan supaya kabar TP/SL tidak tertahan
        _aman("Area pantauan", Q.pantau_area, st, now, kabari)
        hidup = _aman("Berita", cek_berita, st, now) or []
        jadwal = perbarui_agenda(st, now)
        pasar = D.pasar()
        _aman("Kabar OKX", cek_okx, st, now)
        cari_sinyal(st, now, pasar, jadwal, hidup)
        w = M.wib(now)
        hari_ini = f"{w:%Y-%m-%d}"
        waktunya = w.hour >= P.JAM_LAPORAN_WIB and st["tanggal_laporan"] != hari_ini
        if waktunya or paksa_laporan or st["minta_laporan"]:
            mingguan = waktunya and w.weekday() == P.HARI_LAPORAN_MINGGUAN
            if waktunya:
                st["tanggal_laporan"] = hari_ini
            st["minta_laporan"] = False
            kabari(st, M.laporan(susun_laporan(st, now, pasar, jadwal, mingguan), mingguan))
        if not lengkap:
            raise D.GagalAmbil("harga posisi aktif tidak bisa dibaca")
    except D.GagalAmbil as x:
        masalah = str(x)
        catat(f"Data belum lengkap, dicoba lagi di putaran berikutnya. {x}")
        st["gagal_sejak"] = st["gagal_sejak"] or now
        if now - st["gagal_sejak"] >= P.GAGAL_KABARI_JAM * JAM and not st["gagal_dikabari"]:
            st["gagal_dikabari"] = True
            aktif = f" Pantau sendiri posisimu di {' dan '.join(sorted({D.bursa(p['koin']) for p in st['posisi']}))}, karena TP dan SL-nya juga tidak bisa dicek bot." if st["posisi"] else ""
            kabari(st, f"🔧 <b>Bot belum bisa membaca data sejak {M.tgl(st['gagal_sejak'], jam=True)}</b>\n{M.e(x)}\nTidak ada sinyal baru sampai pulih.{aktif}")
    else:
        if st["gagal_dikabari"]:
            kabari(st, "✅ <b>Data pulih.</b> Bot kembali bekerja.")
        st["gagal_sejak"], st["gagal_dikabari"] = 0, False
    finally:
        simpan(st)
    catat(f"Selesai. Posisi: {len(st['posisi'])}, breakout menunggu retest: {len(menunggu(st))}, "
          f"BTC {'di atas EMA50 (cari long)' if st['btc'] and st['btc']['naik'] else 'di bawah EMA50 (cari short)' if st['btc'] else 'belum dicek'}.")
    return not masalah


def jalan():
    catat(f"Bot berjalan, cek tiap {P.INTERVAL_MENIT} menit. Tekan Ctrl+C untuk berhenti.")
    while True:
        try:
            putaran()
        except Exception as x:                                        # satu putaran gagal tidak boleh mematikan bot
            catat(f"Putaran gagal: {type(x).__name__}")
            traceback.print_exc()
        langkah = P.INTERVAL_MENIT * 60
        berikut = time.time() + langkah - (time.time() - 60) % langkah    # 1 menit setelah candle M15 ditutup
        while (sisa := berikut - time.time()) > 1:                        # sambil menunggu, perintah Telegram dijawab langsung
            hidup = False
            try:
                st = muat()
                hidup = Q.jalankan(st, D.sekarang_ms(), kabari, selesaikan, tunggu=int(min(25, sisa)))
                simpan(st)
                if st["minta_laporan"]:
                    break
            except Exception as x:
                catat(f"Perintah Telegram gagal diproses: {type(x).__name__}")
            if not hidup:
                time.sleep(min(15, max(1, berikut - time.time())))


# ================================================================== perintah bantu
def telegram_test():
    if not P.TELEGRAM_BOT_TOKEN:
        print("TELEGRAM_BOT_TOKEN belum diisi. Buka config.env dengan Notepad, lalu tempel tokennya.")
        return False
    kode, x = M._api("getMe", {})
    if kode != 200:
        print(f"Token ditolak Telegram ({x.get('description')}). Salin ulang token dari @BotFather." if kode else
              "Telegram tidak bisa dihubungi. Cek internetmu, lalu coba lagi.")
        return False
    print(f"Token benar. Nama bot: @{x['result']['username']}")
    if P.TELEGRAM_CHAT_ID:
        M._api("setMyCommands", {"commands": [{"command": k, "description": v} for k, v in (
            ("posisi", "Lihat posisi aktif"), ("laporan", "Kirim laporan sekarang"), ("pantau", "Pantau area harga, contoh: /pantau SOL 120 125"),
            ("daftar", "Lihat area pantauan"), ("hapus", "Hapus area, contoh: /hapus SOL"), ("bep", "SL ke harga masuk, contoh: /bep SOL"),
            ("tutup", "Tutup catatan posisi, contoh: /tutup SOL"), ("bantuan", "Cara memakai bot"))]})
        M.kirim("✅ <b>Perp Bot terhubung.</b>\nSinyal dan laporan akan dikirim ke chat ini. Ketik /bantuan untuk melihat perintahnya.")
        for arah in ("LONG", "SHORT"):
            foto = _path(f"gambar/contoh-{arah.lower()}.png")
            I.contoh(foto, arah)
            M.kirim(f"🖼 <b>Contoh gambar {arah}.</b> Harganya buatan. Ini hanya tes, bukan sinyal.", foto)
            _hapus_gambar(foto)
        print("Pesan tes dan dua contoh gambar terkirim. Cek Telegram-mu.")
        return True
    _, x = M._api("getUpdates", {})
    chat = {}
    for u in x.get("result") or []:
        c = (u.get("message") or u.get("channel_post") or u.get("my_chat_member") or {}).get("chat")
        if c:
            chat[c["id"]] = c.get("title") or c.get("first_name") or ""
    if chat:
        print("Salin salah satu Chat ID ini ke TELEGRAM_CHAT_ID di config.env:")
        for i, n in chat.items():
            print(f"  {i}   ({n})")
    else:
        print("Belum ada chat. Buka bot barumu di Telegram, tekan START, kirim 'halo', lalu jalankan perintah ini lagi.")
    return bool(chat)


def cek():
    """Uji semua sumber data sungguhan. Yang bertanda WAJIB harus OK."""
    buruk = []

    def uji(nama, wajib, f):
        try:
            print(f"  OK     {nama}: {f()}", flush=True)
        except Exception as x:
            print(f"  GAGAL  {nama}{' (WAJIB)' if wajib else ''}: {x if isinstance(x, D.GagalAmbil) else type(x).__name__}", flush=True)
            if wajib:
                buruk.append(nama)
    print("Mengecek sumber data...")

    def gambar():
        for arah in ("LONG", "SHORT"):
            _hapus_gambar(I.contoh(_path("gambar/contoh.png"), arah))
        return "contoh long dan short bisa dibuat"

    def pasar():
        x = {k: y for k, y in D.pasar().items() if not D.dari_okx(k)}
        ramai = sorted((k for k in x if x[k]["volume"] >= P.VOLUME_MIN), key=lambda k: -x[k]["volume"])
        return f"{len(x)} koin crypto, {len(ramai)} di antaranya bervolume minimal {P.TEKS_VOLUME}: {', '.join(ramai[:12])}{', ...' if len(ramai) > 12 else ''}"

    def candle():
        d = {tf: D.candle("BTC", tf, 100) for tf in (P.TF_BESAR, P.TF_KECIL, P.TF_ENTRY, P.TF_PANTAU)}
        if min(map(len, d.values())) < 90:
            raise D.GagalAmbil("candle BTC tidak lengkap")
        return f"H4, H1, M15 lengkap. BTC {M.harga(d[P.TF_PANTAU][-1, E.C])}"

    def buku():
        beli, jual, server = D.buku("BTC")
        beda = abs(D.sekarang_ms() - server) / 1000
        if server and beda > 30:
            raise D.GagalAmbil(f"jam komputermu meleset {beda:.0f} detik. Nyalakan 'Set time automatically' di pengaturan Windows")
        return f"spread BTC {M.persen((jual - beli) / beli * 100, 4, False)}, jam komputer tepat"
    uji("Gambar sinyal", True, gambar)
    uji("Hyperliquid daftar koin", True, pasar)
    uji("Hyperliquid candle", True, candle)
    uji("Hyperliquid order book", True, buku)
    uji("Hyperliquid funding", True, lambda: f"BTC 24 jam {M.persen(D.funding_dibayar('BTC', D.sekarang_ms() - HARI, D.sekarang_ms()) * 100, 4)}")
    if P.OKX_AKTIF:
        def okx():
            x = D.pasar()
            if D.okx_gagal:
                raise D.GagalAmbil(D.okx_gagal)
            x = {k: y for k, y in x.items() if D.dari_okx(k)}
            tambah = sorted((k for k in x if x[k]["volume"] >= P.VOLUME_MIN and D.dipakai(x[k])), key=lambda k: -x[k]["volume"])
            return (f"{len(x)} koin crypto, {len(tambah)} koin tambahan bervolume minimal {P.TEKS_VOLUME}: {', '.join(map(D.tanpa_bursa, tambah[:12]))}"
                    f"{', ...' if len(tambah) > 12 else ''}")

        def candle_okx():
            d = {tf: D.candle("ETH@OKX", tf, n) for tf, n in ((P.TF_BESAR, P.CANDLE_H4), (P.TF_KECIL, P.CANDLE_H1), (P.TF_ENTRY, 260), (P.TF_PANTAU, 100))}
            if min(map(len, d.values())) < 90:
                raise D.GagalAmbil("candle ETH di OKX tidak lengkap")
            return f"H4, H1, M15 lengkap. ETH {M.harga(d[P.TF_PANTAU][-1, E.C])}"
        uji("OKX daftar koin", False, okx)
        uji("OKX candle", False, candle_okx)
        uji("OKX order book", False, lambda: f"spread ETH {M.persen((lambda b: (b[1] - b[0]) / b[0])(D.buku('ETH@OKX')) * 100, 4, False)}")
        uji("OKX funding", False, lambda: f"ETH 24 jam {M.persen(D.funding_dibayar('ETH@OKX', D.sekarang_ms() - HARI, D.sekarang_ms()) * 100, 4)}")
    uji("Kalender ekonomi", False, lambda: f"terbaca, {len(N.ambil_kalender())} jadwal Fed/CPI minggu ini")
    _, hidup, mati = N.ambil_semua()
    print(f"  {'OK    ' if len(hidup) >= P.SUMBER_BERITA_MIN else 'GAGAL '} Berita: hidup {', '.join(hidup) or '-'}" + (f" | mati {', '.join(mati)}" if mati else ""))
    if len(hidup) < P.SUMBER_BERITA_MIN:
        buruk.append("Berita")
    print("\nSemua sumber wajib berfungsi. Bot siap dijalankan." if not buruk else
          f"\nBelum siap. Yang gagal: {', '.join(buruk)}. Lihat bagian 'Kalau ada masalah' di PANDUAN.md.")
    return not buruk


def main():
    if len(sys.argv) == 1:                                            # bot.py diklik dua kali
        print(__doc__ + "\nUntuk menyalakan bot, klik dua kali jalankan_bot. Perintah lain diketik di CMD, lihat PANDUAN.md.")
        with contextlib.suppress(EOFError):
            input("\nTekan Enter untuk menutup.")
        return 0
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("perintah", choices=["telegram-test", "cek", "jalan", "sekali", "laporan"])
    x = a.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if x.perintah in ("jalan", "sekali", "laporan") and not (P.TELEGRAM_BOT_TOKEN and P.TELEGRAM_CHAT_ID):
        print("TELEGRAM_BOT_TOKEN atau TELEGRAM_CHAT_ID belum diisi. Lihat PANDUAN.md bagian Telegram.")
        return 1
    try:
        ok = {"telegram-test": telegram_test, "cek": cek, "jalan": jalan, "sekali": lambda: putaran() or True, "laporan": lambda: putaran(True)}[x.perintah]()
    except KeyboardInterrupt:
        print("\nBot dihentikan.")
        return 0
    except (M.GagalKirim, D.GagalAmbil) as z:
        print(f"Gagal: {z}")
        return 1
    return 0 if ok is not False else 1


if __name__ == "__main__":
    sys.exit(main())
