"""
PERINTAH TELEGRAM & PERINGATAN AREA HARGA
Bot hanya menuruti perintah dari TELEGRAM_CHAT_ID milikmu.
"""
import re
import data as D
import pengaturan as P
import pesan as M
import posisi as X
from mesin import T, H, Lo, C

HARI = 86_400_000
JAM = 3_600_000
BANTUAN = """🤖 <b>PERINTAH BOT</b>

<code>/pantau SOL 120 125</code> → beri tahu saat SOL masuk area 120–125
<code>/pantau SOL 120</code> → beri tahu saat SOL menyentuh 120
<code>/daftar</code> → lihat semua area pantauan
<code>/hapus SOL</code> → hapus area pantauan SOL
<code>/posisi</code> → lihat posisi aktif
<code>/bep SOL</code> → SL posisi SOL di catatan bot pindah ke harga masuk
<code>/tutup SOL</code> → tutup posisi SOL di catatan bot
<code>/laporan</code> → kirim laporan sekarang

Desimal boleh pakai titik atau koma, misalnya 0.45 atau 0,45.
<i>Bot hanya mencatat. Masuk, keluar, SL, dan TP tetap kamu lakukan sendiri di Hyperliquid atau OKX.</i>"""


def angka(x):
    """'1.250,5' -> 1250.5, '1,250.5' -> 1250.5, '0,45' -> 0.45, '1.25' -> 1.25"""
    x = x.strip().lstrip("$").replace(" ", "")
    if "," in x and "." in x:
        x = x.replace(".", "").replace(",", ".") if x.rfind(",") > x.rfind(".") else x.replace(",", "")
    x = x.replace(",", ".")
    if not re.fullmatch(r"\d+(\.\d+)?|\.\d+", x) or float(x) <= 0:
        raise ValueError
    return float(x)


def _sama(p, teks):
    """Apakah 'pepe' / 'SOLUSDT' yang diketik pengguna menunjuk koin ini?"""
    return D.cari_nama(teks, [p["koin"]]) is not None


def _pantau(st, now, arg):
    contoh = "Contoh: <code>/pantau SOL 120 125</code>"
    arg = [x for x in re.split(r"\s+|(?<=\d)\s*[-–]\s*(?=[\d.$])", " ".join(arg)) if x and x not in "-–"]
    if len(arg) not in (2, 3):
        return "Formatnya belum pas. " + contoh
    try:
        x = sorted(angka(a) for a in arg[1:])
    except ValueError:
        return "Harganya tidak terbaca. " + contoh
    if len(st["area"]) >= P.AREA_MAKS:
        return f"Sudah ada {P.AREA_MAKS} area. Hapus dulu salah satu dengan <code>/hapus KOIN</code>."
    try:
        pasar = D.pasar()
    except D.GagalAmbil:
        return "Harga belum bisa diambil. Coba kirim lagi sebentar lagi."
    k = D.cari_nama(arg[0], pasar)
    if not k:
        return f"<b>{M.e(arg[0].upper()[:20])}</b> tidak ada di perp Hyperliquid{' (OKX sedang tidak bisa dibaca)' if D.okx_gagal else ' maupun OKX' if P.OKX_AKTIF else ''}. Cek lagi simbolnya."
    px = pasar[k]["harga"]
    a = {"koin": k, "bawah": x[0], "atas": x[-1], "dibuat": now, "sampai": now, "di_dalam": x[0] <= px <= x[-1], "luar": 0, "terakhir": px}
    st["area"].append(a)
    t = f"✅ Dipantau: <b>{M.e(M.nama_koin(k))}</b> di {M._rentang(a)}. Harga sekarang {M.harga(px)}."
    if k[:1] == "k":
        t += f"\nDi Hyperliquid, {M.e(k)} berarti harga untuk 1.000 {M.e(k[1:])}."
    if a["di_dalam"]:
        t += "\nHarganya <b>sudah di dalam area</b>. Aku beri tahu lagi kalau nanti keluar lalu masuk kembali."
    elif not 0.2 <= x[0] / px <= 5:
        t += "\n⚠️ Areanya sangat jauh dari harga sekarang. Cek lagi apakah angkanya benar."
    return t


def _daftar(st):
    if not st["area"]:
        return "Belum ada area pantauan. Tambahkan dengan <code>/pantau SOL 120 125</code>."
    return "🔔 <b>AREA PANTAUAN</b>\n" + "\n".join(
        f"• <b>{M.e(M.nama_koin(a['koin']))}</b> {M._rentang(a)}" + (" (harga di dalam area)" if a["di_dalam"] else "") for a in st["area"])


def _hapus(st, arg):
    if not arg:
        return "Tulis koinnya, contoh: <code>/hapus SOL</code>."
    n = len(st["area"])
    st["area"] = [a for a in st["area"] if not _sama(a, arg[0])]
    n -= len(st["area"])
    k = M.e(arg[0].upper()[:20])
    return f"🗑 {n} area {k} dihapus." if n else f"Tidak ada area untuk {k}. Lihat <code>/daftar</code>."


def _posisi(st, now):
    if not st["posisi"]:
        return "Tidak ada posisi aktif."
    try:
        pasar = D.pasar()
    except D.GagalAmbil:
        pasar = {}
    x = ["💼 <b>POSISI AKTIF</b>"]
    for p in st["posisi"]:
        px = pasar.get(p["koin"], {}).get("harga")
        if p["status"] == "tunggu":
            a, b = M.area(p)
            x.append(f"\n<b>{M._judul(p)}</b> grade {p['grade']}: <b>menunggu harga kembali ke area</b> {M.harga(a)}–{M.harga(b)}"
                     + (f", sekarang {M.harga(px)}" if px else "") + f"\nBerlaku sampai {M.jam(p['berlaku'], now)}")
            continue
        g = X.arah(p) * (px / p["masuk"] - 1) if px else None
        x.append(f"\n<b>{M._judul(p)}</b> grade {p['grade']}, harga " + (f"{M.harga(px)} ({M.persen(g * 100)}, {M.angka(g / p['jarak_sl'], 1, True)}R)" if px else "tidak tersedia")
                 + f"\nMasuk {M.harga(p['masuk'])} · SL {M.harga(p['sl'])} · TP1 {M.harga(p['tp1'])}{' ✅' if p['tp1_kena'] else ''} · TP2 {M.harga(p['tp2'])}"
                 + f"\nTutup paling lambat {M.jam(p['habis'], now)}")
    return "\n".join(x)


def _cari_posisi(st, arg):
    if not arg:
        return None, "Tulis koinnya, contoh: <code>/tutup SOL</code>."
    milik = [p for p in st["posisi"] if _sama(p, arg[0])]
    return (milik[0], None) if milik else (None, f"Tidak ada posisi aktif {M.e(arg[0].upper()[:20])}. Lihat <code>/posisi</code>.")


def _bep(st, now, arg):
    p, salah = _cari_posisi(st, arg)
    if salah:
        return salah
    if p["status"] == "tunggu":
        return f"{M._judul(p)} belum terisi, jadi SL-nya belum bisa dipindah."
    try:
        px = D.pasar()[p["koin"]]["harga"]
    except (D.GagalAmbil, KeyError):
        return "Harga belum bisa diambil. Coba lagi sebentar lagi."
    g = X.arah(p)
    if g * p["sl"] >= g * p["masuk"]:
        return f"SL {M._judul(p)} memang sudah di harga masuk ({M.harga(p['sl'])})."
    if g * px <= g * p["masuk"]:
        return f"⚠️ {M._judul(p)}: harga {M.harga(px)} masih di sisi rugi dari harga masuk {M.harga(p['masuk'])}, jadi SL tidak dipindah."
    X.pindahkan_sl(p, now // 60_000 * 60_000 + 60_000)
    return f"✅ {M._judul(p)}: SL di catatan bot sekarang {M.harga(p['sl'])}. Pindahkan juga di {D.bursa(p['koin'])}."


def _tutup(st, now, arg, selesaikan):
    p, salah = _cari_posisi(st, arg)
    if salah:
        return salah
    if p["status"] == "tunggu":
        st["posisi"].remove(p)
        return f"🗑 Sinyal {M._judul(p)} yang belum terisi dihapus dari catatan."
    try:
        px = D.pasar()[p["koin"]]["harga"]
    except (D.GagalAmbil, KeyError):
        return "Harga belum bisa diambil. Coba lagi sebentar lagi."
    X._tutup(p, px, now, "Ditutup sendiri olehmu")
    st["posisi"].remove(p)
    selesaikan(p)
    return M.tutup(p)


def _jawab(st, now, kata, selesaikan):
    nama, arg = kata[0].split("@")[0].lower(), kata[1:]
    if nama == "/pantau":
        return _pantau(st, now, arg)
    if nama == "/daftar":
        return _daftar(st)
    if nama == "/hapus":
        return _hapus(st, arg)
    if nama == "/posisi":
        return _posisi(st, now)
    if nama == "/bep":
        return _bep(st, now, arg)
    if nama == "/tutup":
        return _tutup(st, now, arg, selesaikan)
    if nama == "/laporan":
        st["minta_laporan"] = True
        return "⏳ Laporannya sedang disiapkan."
    return BANTUAN


def jalankan(st, now, kabari, selesaikan, tunggu=0):
    """
    Ambil dan jalankan perintah baru. selesaikan(p) = catat posisi yang ditutup ke jurnal.
    Hasil: False kalau Telegram tidak bisa dihubungi.
    """
    baru = M.ambil_pesan(st["tg_offset"], tunggu)
    if baru is None:
        return False
    for nomor, chat, waktu, teks in baru:
        st["tg_offset"] = nomor + 1                                   # tandai dulu, supaya perintah tidak jalan dua kali
        if chat != str(P.TELEGRAM_CHAT_ID) or not teks.startswith("/") or now - waktu > HARI:
            continue
        try:
            t = _jawab(st, now, teks.split(), selesaikan)
        except Exception as x:                                        # perintah yang error tidak boleh menghentikan bot
            print(f"Perintah gagal: {type(x).__name__}")
            t = "Perintahnya gagal diproses. Coba lagi, atau lihat <code>/bantuan</code>."
        kabari(st, t)
    return True


def pantau_area(st, now, kabari):
    """Cek area pilihan pengguna memakai harga tertinggi & terendah tiap candle 15 menit."""
    for a in st["area"][:]:
        if now - a["dibuat"] > P.AREA_BERLAKU_HARI * HARI:
            st["area"].remove(a)
            kabari(st, f"⌛ Area {M.e(M.nama_koin(a['koin']))} {M._rentang(a)} sudah {P.AREA_BERLAKU_HARI} hari, jadi dihapus. Tambahkan lagi kalau masih perlu.")
            continue
        try:
            c = D.candle(a["koin"], "15m", mulai=max(a["sampai"], now - 10 * HARI))
        except D.GagalAmbil:
            continue
        b, bunyi = dict(a), None
        for x in c:
            if x[T] < b["sampai"]:
                continue
            if x[Lo] <= b["atas"] and x[H] >= b["bawah"]:
                if not b["di_dalam"]:
                    bunyi = ", turun dari atas" if b["terakhir"] > b["atas"] else ", naik dari bawah" if b["terakhir"] < b["bawah"] else ""
                b["di_dalam"], b["luar"] = True, 0
            else:
                b["luar"] += 1
                if b["luar"] >= 4:                                    # baru dianggap keluar setelah 1 jam penuh di luar area
                    b["di_dalam"] = False
            b["terakhir"], b["sampai"] = float(x[C]), int(x[T]) + D.MS["15m"]
        # Catatan ditulis hanya kalau ada perubahan penting, supaya file tidak terus berubah.
        if bunyi is not None or b["di_dalam"] != a["di_dalam"] or b["sampai"] - a["sampai"] >= 4 * JAM:
            a.update(b)
        if bunyi is not None:
            if not a["bawah"] <= a["terakhir"] <= a["atas"]:
                bunyi = ". Harganya sempat menyentuh area ini, lalu keluar lagi"
            kabari(st, M.area_pilihan(a, a["terakhir"], bunyi))
