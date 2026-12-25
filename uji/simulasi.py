"""
SIMULASI POSISI. Aturan yang ragu selalu dipilih yang merugikan:
kalau SL dan TP tersentuh di candle yang sama, dianggap kena SL dulu.
"""
import numpy as np
import _jalur  # noqa: F401  (supaya mesin.py dan pengaturan.py di folder utama terbaca)
import agenda
import pengaturan as P
from mesin import T, O, H, Lo, C, JAM, balik, batas_masuk

HARI = 24 * JAM


def jalankan_posisi(s, m5, telat=0, bep=True):
    """Dari sinyal sampai posisi ditutup. m5 sudah dibalik kalau SHORT. None kalau ordernya tidak terisi."""
    j, sl, tp2 = s["j"], s["sl"], s["tp2"]
    batas = batas_masuk(s)
    masuk = None
    for k in range(j + 1, min(len(m5), j + 1 + telat)):               # sudah kena SL atau TP2 sebelum kita masuk: batal
        if m5[k, Lo] <= sl or m5[k, H] >= tp2:
            return None
    for k in range(j + 1 + telat, min(len(m5), j + 1 + P.SINYAL_BERLAKU_CANDLE)):
        if m5[k, O] <= sl or m5[k, O] >= tp2:
            return None
        if m5[k, O] <= batas:
            masuk, langsung = float(m5[k, O]), True
            break
        if m5[k, Lo] <= batas:
            masuk, langsung = float(batas), False
            break
        if m5[k, H] >= tp2:
            return None
    if masuk is None:
        return None
    tp1 = masuk + P.TP1_LETAK * (tp2 - masuk)
    akhir = m5[k, T] + P.TAHAN_MAKS_JAM * JAM
    stop, kena_tp1, i = sl, False, k
    while True:
        if i >= len(m5):
            keluar, alasan, i = float(m5[-1, C]), "Data habis", len(m5) - 1
            break
        c = m5[i]
        if c[T] >= akhir:
            keluar, alasan = float(c[O]), "Waktu habis"
            break
        if c[Lo] <= stop:
            keluar, alasan = float(min(stop, c[O]) if i > k else stop), "SL" if stop == sl else "BEP"
            break
        if (i > k or langsung) and c[H] >= tp2:
            keluar, alasan = float(max(tp2, c[O]) if i > k else tp2), "TP2"
            break
        if not kena_tp1 and (i > k or langsung) and c[H] >= tp1:
            kena_tp1 = True
            if bep:
                stop = masuk                                          # berlaku mulai candle berikutnya
        i += 1
    return {"masuk": masuk, "keluar": keluar, "alasan": alasan, "tp1_kena": kena_tp1, "waktu_masuk": float(m5[k, T]),
            "waktu_keluar": float(m5[i, T]) + (5 * 60_000 if alasan not in ("Waktu habis",) else 0),
            "jarak_sl": (masuk - sl) / abs(masuk), "gerak": (keluar - masuk) / abs(masuk)}


class Funding:
    """Funding per jam dari sudut pandang LONG (positif = long membayar)."""

    def __init__(self, x):
        self.t = x[:, 0] if len(x) else np.zeros(0)
        jeda = np.clip(np.round(np.diff(self.t, prepend=self.t[:1] - 8 * JAM) / JAM), 1, 8) if len(x) else self.t
        self.r = x[:, 1] / jeda if len(x) else self.t

    def saat(self, waktu):
        i = int(np.searchsorted(self.t, waktu, side="right")) - 1
        return float(self.r[i]) if i >= 0 else 0.0

    def biaya(self, a, b):
        """Total funding yang dibayar LONG selama a..b."""
        if not len(self.t):
            return 0.0
        i, total = int(np.searchsorted(self.t, a, side="right")), 0.0
        while a < b:
            batas = min(b, self.t[i]) if i < len(self.t) else b
            total += (batas - a) / JAM * self.r[min(i, len(self.r) - 1)]
            a, i = batas, i + 1
        return total


class VolumeHarian:
    """Volume 1 hari penuh terakhir yang sudah selesai, jadi tidak mengintip hari berjalan."""

    def __init__(self, x):
        self.t, self.v = x[:, 0], x[:, 1]

    def saat(self, waktu):
        i = int(np.searchsorted(self.t, np.floor(waktu / HARI) * HARI - HARI, side="right")) - 1
        return float(self.v[i]) if i >= 0 and self.t[i] >= np.floor(waktu / HARI) * HARI - HARI else 0.0

    def umur_hari(self, waktu):
        return (waktu - self.t[0]) / HARI if len(self.t) else 0


def saring(sinyal, funding, volume, catat):
    """Syarat yang tidak tergantung posisi lain: volume Hyperliquid, umur listing, funding, agenda."""
    hasil = []
    for s in sinyal:
        k, arah = s["koin"], 1 if s["arah"] == "LONG" else -1
        s["volume24"] = volume[k].saat(s["waktu"])
        s["funding"] = arah * funding[k].saat(s["waktu"])
        alasan = (f"volume di bawah {P.TEKS_VOLUME}" if s["volume24"] < P.VOLUME_MIN else
                  "listing kurang dari 30 hari" if volume[k].umur_hari(s["waktu"]) < P.UMUR_LISTING_HARI else
                  "funding terlalu mahal" if s["funding"] > P.FUNDING_MAKS_PER_JAM else
                  "dekat jadwal Fed/CPI" if agenda.dekat(s["waktu"]) else None)
        if alasan:
            catat[alasan] = catat.get(alasan, 0) + 1
        else:
            hasil.append(s)
    return hasil


def simulasi(sinyal, candle, funding, telat=0, bep=True, biaya=P.BIAYA, catat=None, _simpan=None):
    """Maksimal P.POSISI_MAKS posisi, satu koin satu posisi, berhenti sampai besok setelah 2 SL berturut-turut."""
    simpan = {} if _simpan is None else _simpan
    urut = sorted(sinyal, key=lambda s: (s["waktu"], -list(P.GRADE).index(s["grade"]), -s["skor"], s["koin"], s["arah"]))
    selesai, aktif = [], []

    def tolak(nama):
        if catat is not None:
            catat[nama] = catat.get(nama, 0) + 1
    for s in urut:
        t = s["waktu"]
        selesai += [p for p in aktif if p["waktu_keluar"] <= t]
        aktif = [p for p in aktif if p["waktu_keluar"] > t]
        if any(p["koin"] == s["koin"] for p in aktif):
            tolak("koin sedang dipegang")
            continue
        if len(aktif) >= P.POSISI_MAKS:
            tolak(f"sudah {P.POSISI_MAKS} posisi")
            continue
        awal, beruntun, berhenti = np.floor(t / HARI) * HARI, 0, False   # hari berganti jam 07.00 WIB = 00.00 UTC
        for p in sorted((p for p in selesai[-60:] if p["waktu_keluar"] > awal), key=lambda p: p["waktu_keluar"]):
            beruntun = beruntun + 1 if p["alasan"] == "SL" else beruntun if p["alasan"] == "BEP" else 0
            berhenti |= beruntun >= P.SL_BERUNTUN_MAKS
        if berhenti:
            tolak("sudah 2 SL berturut-turut")
            continue
        kunci = (s["koin"], s["arah"], s["waktu"], s["tf"], s["grade"], telat, bep)
        if kunci not in simpan:
            simpan[kunci] = jalankan_posisi(s, candle(s["koin"], s["arah"]), telat, bep)
        r = simpan[kunci]
        if r is None:
            tolak("order tidak terisi")
            continue
        arah = 1 if s["arah"] == "LONG" else -1
        f = arah * funding[s["koin"]].biaya(r["waktu_masuk"], r["waktu_keluar"])
        hasil_r = (r["gerak"] - biaya - f) / r["jarak_sl"]
        aktif.append({**s, **r, "biaya_funding": f, "hasil_r": hasil_r, "hasil_persen": hasil_r * P.GRADE[s["grade"]]["risiko"]})
    return sorted(selesai + aktif, key=lambda p: p["waktu_masuk"])


class Candle:
    """Menyimpan candle M5 per koin, dan versi terbaliknya untuk SHORT."""

    def __init__(self, ambil):
        self.ambil, self.simpan = ambil, {}

    def __call__(self, koin, arah):
        if (koin, arah) not in self.simpan:
            d = self.ambil(koin)
            self.simpan[koin, arah] = d if arah == "LONG" else balik(d)
        return self.simpan[koin, arah]
