"""
CATATAN POSISI (paper trade). Aturannya sama dengan uji/simulasi.py: kalau SL dan TP tersentuh di candle yang sama, dianggap kena SL.
Semua harga di sini harga asli, bukan yang dibalik.
"""
import data as D
import pengaturan as P
from mesin import T, O, H, Lo, C, JAM, batas_masuk

MENIT = 60_000


def arah(p):
    return 1 if p["arah"] == "LONG" else -1


def buat(s, koin, info, spread, agenda=None):
    """Sinyal dari mesin (SHORT masih terbalik) -> catatan posisi dengan harga asli. Statusnya 'tunggu' sampai harga masuk area."""
    g = 1 if s["arah"] == "LONG" else -1
    nyata = lambda x: float(abs(x))
    br = s["br"]
    p = {"id": f"{koin}-{s['arah']}-{int(s['waktu'])}", "koin": koin, "arah": s["arah"], "grade": s["grade"], "skor": s["skor"], "rinci": s["rinci"],
         "pola": s["pola"], "kebalikan": bool(s["kebalikan"]), "tf": s["tf"], "volume_x": float(s["volume_x"]), "dua_tf": bool(s["dua_tf"]),
         "waktu": int(s["waktu"]), "tembus": int(br["tutup"]), "level": nyata(s["level"]), "entry": nyata(s["entry"]), "batas": nyata(batas_masuk(s)),
         "sl": nyata(s["sl"]), "sl_awal": nyata(s["sl"]), "tp1": nyata(s["tp1"]), "tp2": nyata(s["tp2"]), "rr": s["rr"], "risiko": float(s["risiko"]),
         "risiko_modal": P.GRADE[s["grade"]]["risiko"], "berlaku": int(s["waktu"]) + P.SINYAL_BERLAKU_MENIT * MENIT,
         "jarak_arah": s["jarak_arah"], "jarak_btc": s["jarak_btc"], "kuat24": s["kuat24"], "sentuhan": br["sentuhan"],
         "funding": info["funding"] * g, "volume24": info["volume"], "spread": spread, "status": "tunggu", "tp1_kena": False, "sampai": int(s["waktu"]), "agenda": agenda}
    if agenda:                                                         # ada Fed/CPI sebelum sinyalnya habis: berhenti berlaku 1 jam sebelumnya
        p["berlaku"] = min(p["berlaku"], int(agenda["ts"] - P.AGENDA_JAM * JAM))
    p["leverage"], p["likuidasi"] = leverage(p["risiko"], info["leverage"])
    if D.dari_okx(koin):
        p.update(tick=info.get("tick") or 0, hl=info.get("hl"))
        for j in ("level", "entry", "batas", "sl", "sl_awal", "tp1", "tp2"):
            p[j] = bulat(p, p[j])
    return p


def bulat(p, x):
    """Harga koin OKX dibulatkan ke kelipatan yang diterima OKX. Koin Hyperliquid tidak diubah."""
    t = p.get("tick")
    return float(f"{round(x / t) * t:.12g}") if t and x > 500 * t else x


def leverage(risiko, maks_koin):
    """(leverage, perkiraan jarak likuidasi). Diturunkan sampai likuidasi minimal 2x lebih jauh dari SL."""
    for lev in range(min(P.LEVERAGE_MAKS, max(1, maks_koin)), 0, -1):
        jarak = 1 / lev - 1 / (2 * max(1, maks_koin))                  # margin pemeliharaan Hyperliquid = setengah margin awal di leverage maksimal
        if jarak >= 2 * risiko:
            return lev, jarak
    return 1, 1 - 1 / (2 * max(1, maks_koin))


def isi(p, harga, now):
    """Order dianggap terisi di harga ini."""
    p.update(status="aktif", masuk=float(harga), waktu_masuk=int(now), jarak_sl=abs(harga - p["sl_awal"]) / harga,
             tp1=bulat(p, float(harga + P.TP1_LETAK * (p["tp2"] - harga))), habis=int(now) + P.TAHAN_MAKS_JAM * JAM, sampai=int(now) // MENIT * MENIT + MENIT)


def di_area(p, harga):
    """Harga sekarang masih boleh dimasuki: tidak lewat batas, dan belum kena SL atau TP2."""
    g = arah(p)
    return g * p["sl"] < g * harga <= g * p["batas"] and g * harga < g * p["tp2"]


def proses_tunggu(p, candle, now, lebar):
    """Menunggu harga kembali ke area. Hasil: 'terisi', 'batal: ...', atau None."""
    g = arah(p)
    for c in candle:
        if c[T] < p["sampai"]:
            continue
        if c[T] >= p["berlaku"]:
            break
        jelek, bagus = (c[Lo], c[H]) if g > 0 else (c[H], c[Lo])
        if g * c[O] <= g * p["sl"]:
            return "batal: harga sudah melewati SL"
        if g * c[O] >= g * p["tp2"]:
            return "batal: harga sudah sampai TP2 tanpa kembali ke area"
        if g * jelek <= g * p["batas"]:
            langsung = g * c[O] <= g * p["batas"]
            isi(p, c[O] if langsung else p["batas"], c[T])
            p["sampai"] = int(c[T])                                    # candle yang sama tetap dicek untuk SL
            if not langsung:
                p["candle_isi"] = int(c[T])                            # terisi di tengah candle: TP di candle ini tidak dihitung
            return "terisi"
        if g * bagus >= g * p["tp2"]:
            return "batal: harga sudah sampai TP2 tanpa kembali ke area"
        if c[T] + lebar <= now:
            p["sampai"] = int(c[T]) + lebar
    return "batal: masa berlakunya habis dan harga tidak kembali ke area" if now >= p["berlaku"] else None


def proses(p, candle, now, lebar):
    """
    Jalankan candle baru (boleh termasuk candle yang masih berjalan). Hasil: daftar kejadian 'tp1' / 'tutup'.
    SL pindah ke harga masuk setelah TP1, berlaku mulai candle berikutnya.
    """
    g, out = arah(p), []
    for c in candle:
        if c[T] < p["sampai"]:
            continue
        if c[T] >= p["habis"]:
            _tutup(p, c[O], p["habis"], "Waktu habis")
            return out + ["tutup"]
        jelek, bagus = (c[Lo], c[H]) if g > 0 else (c[H], c[Lo])
        stop = p["sl_lama"] if c[T] < p.get("sl_pindah", 0) else p["sl"]
        if g * jelek <= g * stop:
            baru = c[T] == p.get("candle_isi")
            harga = stop if baru else (min(stop, c[O]) if g > 0 else max(stop, c[O]))
            _tutup(p, harga, min(now, c[T] + lebar), "SL" if stop == p["sl_awal"] else "BEP")
            return out + ["tutup"]
        if c[T] != p.get("candle_isi"):
            if g * bagus >= g * p["tp2"]:
                _tutup(p, max(p["tp2"], c[O]) if g > 0 else min(p["tp2"], c[O]), min(now, c[T] + lebar), "TP2")
                return out + ["tutup"]
            if not p["tp1_kena"] and g * bagus >= g * p["tp1"]:
                p["tp1_kena"] = True
                pindahkan_sl(p, int(c[T]) + lebar)
                out.append("tp1")
        if c[T] + lebar <= now:
            p["sampai"] = int(c[T]) + lebar
    if now >= p["habis"] and len(candle):
        _tutup(p, float(candle[-1, C]), p["habis"], "Waktu habis")
        out.append("tutup")
    return out


def pindahkan_sl(p, mulai):
    """SL naik (long) atau turun (short) ke harga masuk, berlaku untuk candle yang dibuka sejak 'mulai'."""
    if arah(p) * p["sl"] < arah(p) * p["masuk"]:
        p.update(sl_lama=p["sl"], sl=p["masuk"], sl_pindah=int(mulai))


def _tutup(p, harga, waktu, alasan):
    p.update(keluar=float(harga), waktu_keluar=int(waktu), alasan=alasan, status="tutup")


def sudah_lewat(p, candle):
    """Sebelum sinyal sempat dikirim, apakah harga sudah menyentuh SL atau TP2? Hasil: alasan, atau None."""
    g = arah(p)
    for c in candle:
        if c[T] >= p["waktu"]:
            if g * (c[Lo] if g > 0 else c[H]) <= g * p["sl"]:
                return "harga sudah menyentuh SL sebelum sinyal dikirim"
            if g * (c[H] if g > 0 else c[Lo]) >= g * p["tp2"]:
                return "harga sudah menyentuh TP2 sebelum sinyal dikirim"
    return None


def hitung_hasil(p, funding_long=0.0):
    """Hasil bersih dalam R dan % modal, setelah biaya dan funding."""
    p["biaya_funding"] = arah(p) * funding_long
    p["gerak"] = arah(p) * (p["keluar"] / p["masuk"] - 1)
    p["hasil_r"] = (p["gerak"] - P.BIAYA - p["biaya_funding"]) / p["jarak_sl"]
    p["hasil_persen"] = p["hasil_r"] * p["risiko_modal"]
    return p


def boleh_masuk(posisi, selesai, koin, now):
    """(boleh, alasan). selesai = posisi yang sudah ditutup hari ini."""
    if any(D.dasar(p["koin"]) == D.dasar(koin) for p in posisi):       # berlaku juga untuk koin yang sama di bursa lain
        return False, "koin sedang dipegang"
    if len(posisi) >= P.POSISI_MAKS:
        return False, f"sudah {P.POSISI_MAKS} posisi"
    if berhenti_hari_ini(selesai, now):
        return False, f"sudah {P.SL_BERUNTUN_MAKS} SL berturut-turut hari ini"
    return True, ""


def berhenti_hari_ini(selesai, now):
    """2 SL berturut-turut sejak jam 07.00 WIB (= 00.00 UTC)."""
    awal, n = now // (24 * JAM) * 24 * JAM, 0
    for p in sorted((p for p in selesai if p["waktu_keluar"] > awal), key=lambda p: p["waktu_keluar"]):
        n = n + 1 if p["alasan"] == "SL" else n if p["alasan"] == "BEP" else 0
        if n >= P.SL_BERUNTUN_MAKS:
            return True
    return False
