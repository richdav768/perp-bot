"""Isi pesan & pengiriman Telegram. Tampilannya mengikuti contoh chat yang sudah disetujui."""
import html
import json
import math
import os
import re
import time
from datetime import datetime, timedelta, timezone
import requests
import data as D
import pengaturan as P
import pola as L

WIB = timezone(timedelta(hours=7))
BULAN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
TF = {"15m": "M15", "1h": "H1", "4h": "H4"}
CAPTION_MAKS = 1024                                                   # batas Telegram untuk teks di bawah foto
KAKI = "<i>Alat bantu analisis, bukan nasihat keuangan.</i>"
e = lambda x: html.escape(str(x), quote=False)


# ================================================================== format angka & waktu
def wib(ms):
    return datetime.fromtimestamp(ms / 1000, WIB)


def tgl(ms, jam=False, tahun=False):
    d = wib(ms)
    return f"{d.day} {BULAN[d.month - 1]}" + (f" {d.year}" if tahun else "") + (f" {d:%H:%M} WIB" if jam else "")


def jam(ms, dari=None):
    """'15.30', atau 'besok 02.45' / '26 Des 14.00' kalau harinya berbeda dari 'dari'."""
    d = wib(ms)
    t = f"{d:%H.%M}"
    if dari is None:
        return t
    beda = (d.date() - wib(dari).date()).days
    return t if beda == 0 else f"besok {t}" if beda == 1 else f"{d.day} {BULAN[d.month - 1]} {t}"


def harga(x):
    """
    Penulisan harga seperti di Hyperliquid: maksimal 5 angka penting, harga di atas 10.000 tanpa pecahan.
    Titik = desimal, supaya bisa langsung ditempel di exchange.
    """
    if x == 0:
        return "0"
    d = max(0, min(10, 4 - int(math.floor(math.log10(abs(x))))))
    return f"{x:.{d}f}"


def persen(x, d=1, tanda=True):
    t = f"{x:{'+' if tanda else ''}.{d}f}"
    if float(t) == 0:
        t = t.lstrip("+-")
    return t.replace(".", ",") + "%"


def angka(x, d=1, tanda=False):
    t = f"{x:{'+' if tanda else ''}.{d}f}"
    if float(t) == 0:
        t = t.lstrip("+-")
    return t.replace(".", ",")


def label_mode():
    return "" if P.MODE == "live" else "📝 <b>PAPER TRADE</b>: catat saja, jangan pakai uang asli dulu"


# ================================================================== nama koin
_koin = {}


def info_koin(koin):
    """(simbol umum, nama, sektor). kPEPE -> PEPE. Koin baru yang belum ada di daftar memakai simbolnya saja."""
    if not _koin:
        with open(os.path.join(P.FOLDER, "koin.json"), encoding="utf-8") as f:
            _koin.update(json.load(f))
    simbol = D.dasar(koin)
    nama, sektor = _koin.get(simbol, (simbol, "Crypto"))
    return simbol, nama, sektor


def nama_koin(koin):
    """Penulisan di pesan: 'ZIL@OKX' -> 'ZIL (OKX)'. Koin Hyperliquid ditulis apa adanya."""
    return D.tanpa_bursa(koin) + (" (OKX)" if D.dari_okx(koin) else "")


# ================================================================== kirim
class GagalKirim(Exception):
    pass


def _api(metode, isi, tunggu=25, foto=None):
    r = None
    try:
        url = f"https://api.telegram.org/bot{P.TELEGRAM_BOT_TOKEN}/{metode}"
        if foto is None:
            r = requests.post(url, json=isi, timeout=tunggu)
        else:
            r = requests.post(url, data=isi, files={"photo": ("sinyal.png", foto, "image/png")}, timeout=max(tunggu, 60))
        return r.status_code, r.json()
    except requests.RequestException as x:                            # jangan cetak isi error: memuat token
        return (r.status_code if r is not None else 0), {"description": type(x).__name__}
    except ValueError:
        return r.status_code, {"description": "jawaban tidak dikenal"}


def ambil_pesan(offset, tunggu=0):
    """Pesan baru dari pengguna: [(nomor, chat_id, waktu_ms, teks)]. None kalau Telegram gangguan."""
    kode, x = _api("getUpdates", {"offset": offset, "timeout": tunggu, "allowed_updates": ["message"]}, tunggu + 20)
    if kode != 200:
        return None
    out = []
    for u in x.get("result") or []:
        if u["update_id"] < offset:                                   # sudah pernah dijawab
            continue
        m = u.get("message") or {}
        out.append((u["update_id"], str((m.get("chat") or {}).get("id")), int(m.get("date") or 0) * 1000, m.get("text") or ""))
    return out


def _potong(teks, maks=3900):
    bagian, isi = [], ""
    for baris in teks.split("\n"):
        if len(isi) + len(baris) + 1 > maks:
            bagian.append(isi)
            isi = ""
        isi += baris + "\n"
    return bagian + [isi] if isi.strip() else bagian


def polos(teks):
    return html.unescape(re.sub(r"<[^>]+>", "", teks))


def panjang(teks):
    """Panjang menurut hitungan Telegram: tanpa tag, dalam satuan UTF-16."""
    return len(polos(teks).encode("utf-16-le")) // 2


def _kirim(metode, isi, kolom, foto=None):
    """Kirim dengan percobaan ulang. Kalau format HTML ditolak, dikirim sebagai teks biasa."""
    isi = {"chat_id": P.TELEGRAM_CHAT_ID, "parse_mode": "HTML", **isi}
    ket = ""
    for n in range(4):
        kode, x = _api(metode, isi, foto=foto)
        if kode == 200:
            return
        ket = f"{kode} {x.get('description', '')}"
        if kode == 400 and "parse" in ket and "parse_mode" in isi:
            isi = {k: v for k, v in isi.items() if k != "parse_mode"}
            isi[kolom] = polos(isi[kolom])
            continue
        if kode in (400, 401, 403, 404, 413):
            break
        time.sleep(min(60, (x.get("parameters") or {}).get("retry_after") or 3 * (n + 1)))
    raise GagalKirim(ket)


def kirim(teks, foto=None):
    """foto = alamat file gambar. Kalau gambarnya bermasalah, teksnya tetap dikirim supaya sinyal tidak hilang."""
    if not (P.TELEGRAM_BOT_TOKEN and P.TELEGRAM_CHAT_ID):
        print("----- (Telegram belum diatur, pesan hanya ditampilkan) -----\n" + (f"[gambar: {foto}]\n" if foto else "") + teks + "\n")
        return
    data = None
    if foto:
        try:
            with open(foto, "rb") as f:
                data = f.read()
        except OSError:
            pass
    if data:
        muat = panjang(teks) <= CAPTION_MAKS
        try:
            _kirim("sendPhoto", {"caption": teks} if muat else {}, "caption", data)
            if muat:
                return
        except GagalKirim as x:
            if not str(x).startswith(("400", "413")):                 # Telegram gangguan: biarkan antrean mencoba lagi
                raise
    for b in _potong(teks):
        _kirim("sendMessage", {"text": b, "disable_web_page_preview": True}, "text")


# ================================================================== sinyal
def ubah(p, x, dari="entry"):
    return persen((x / p[dari] - 1) * 100)


def area(p):
    """Area masuk, selalu ditulis dari harga rendah ke tinggi."""
    return sorted((p["level"], p["batas"]))


def _besar(x):
    return f" (±${x / 100 * P.MODAL_USD:,.0f})".replace(",", ".") if P.MODAL_USD > 0 else ""


def kelemahan(p):
    """Hal yang melemahkan sinyal ini, dari yang paling penting. Selalu ada minimal satu."""
    naik, x = p["arah"] == "LONG", []
    if p["kuat24"] <= 0 and p["koin"] != "BTC":
        x.append(f"dalam 24 jam koin ini {'lebih lemah' if naik else 'lebih kuat'} dari BTC")
    if p["jarak_arah"] >= 0.12:
        x.append(f"harganya sudah {persen(p['jarak_arah'] * 100, 0, False)} di {'atas' if naik else 'bawah'} EMA50, jadi rawan berbalik")
    if p["jarak_btc"] < 0.01:
        x.append("BTC masih dekat sekali dengan EMA50-nya, jadi arahnya mudah berubah")
    if p["volume24"] < P.VOLUME_BATAS_LAPORAN:
        x.append("volume hariannya di bawah $20 juta, jadi harganya lebih mudah melonjak")
    if p["volume_x"] < 2:
        x.append("volume tembusannya tidak terlalu besar")
    if p["risiko"] >= 0.035:
        x.append("SL-nya cukup jauh, jadi ukuran posisinya harus kecil")
    if p["risiko"] <= 0.02:
        x.append("SL cukup dekat, jadi mudah tersentuh kalau pasar mendadak bergerak liar")
    if p["tf"] == "1h" and not p["dua_tf"]:
        x.append("tembusannya baru di H1, belum di H4")
    return x or ["di data uji sekitar 3 dari 4 sinyal seperti ini tidak berakhir untung"]


def paragraf(p):
    """Penjelasan satu paragraf. Disusun dari data, jadi angkanya pasti sama dengan yang dipakai bot."""
    naik = p["arah"] == "LONG"
    k = [f"Bias H4 {'naik' if naik else 'turun'}: harga di {'atas' if naik else 'bawah'} EMA50 dan {'low makin tinggi' if naik else 'high makin rendah'}.",
         f"Di {TF[p['tf']]}, harga menembus {'ke atas' if naik else 'ke bawah'} {harga(p['level'])} dengan volume {angka(p['volume_x'])}x rata-rata."]
    if p["pola"] != L.PERINGATAN:
        k.append(f"Polanya {p['pola']}.")
    k.append(f"Di M15, harga sudah retest ke level itu dan {'memantul naik' if naik else 'ditolak turun'}.")
    lemah = kelemahan(p)[:2]
    return e(" ".join(k + [f"Kelemahannya, {lemah[0]}."] + [f"Selain itu, {t}." for t in lemah[1:]]))


def peringatan_pola():
    return "⚠️ <b>PERINGATAN: BREAKOUT INI TANPA POLA JELAS. DI DATA UJI, SINYAL SEPERTI INI RATA-RATA RUGI.</b>"


def _rincian(p):
    naik, r = p["arah"] == "LONG", p["rinci"]
    tembus = "breakout" if naik else "breakdown"
    pola = "tanpa pola jelas" if p["pola"] == L.PERINGATAN else p["pola"] + (" (versi kebalikan dari foto)" if p["kebalikan"] else "")
    x = [f"🧭 H4: {'naik' if naik else 'turun'}, {persen((1 if naik else -1) * p['jarak_arah'] * 100)} dari EMA50",
         f"📈 {TF[p['tf']]}: {pola}, {tembus} jam {jam(p['tembus'], p['waktu']) if wib(p['tembus']).date() == wib(p['waktu']).date() else tgl(p['tembus']) + ' ' + jam(p['tembus'])}"
         + (f". {'H4' if p['tf'] == '1h' else 'H1'} juga sudah menembus" if p["dua_tf"] else ""),
         f"🎯 M15: retest, konfirmasi jam {jam(p['waktu'])}",
         f"₿ BTC H4: di {'atas' if naik else 'bawah'} EMA50 ({persen((1 if naik else -1) * p['jarak_btc'] * 100)}), searah"]
    f = p["funding"]
    x.append(f"💸 Funding: {persen(abs(f) * 100, 4, False)} per jam, " + ("kamu yang bayar, masih normal" if f > 0 else "kamu yang dibayar" if f < 0 else "nol"))
    juta = f"{p['volume24'] / 1e6:,.0f}".replace(",", ".")
    x.append(f"📊 Volume 24 jam di {D.bursa(p['koin'])} ${juta} juta, spread {persen(p['spread'] * 100, 3, False)}")
    x.append(f"🛡 Perkiraan likuidasi di {p['leverage']}x: sekitar {persen(p['likuidasi'] * 100, 0, False)} dari harga masuk, jauh di luar SL")
    ag = p.get("agenda")
    berita = "Tidak ada berita bahaya" if naik else "Berita bahaya tidak menahan sinyal short"
    x.append(f"📰 {berita}. " + (f"Ada {ag['judul']} jam {jam(ag['ts'], p['waktu'])}" if ag else "Tidak ada agenda besar 1 jam ke depan"))
    x.append(f"🧮 Skor: arah {angka(r['arah'], 0)}/25, BTC {angka(r['btc'], 0)}/15, tembusan {angka(r['tembusan'], 0)}/25, pola {angka(r['pola'], 0)}/15, "
             f"retest {angka(r['retest'], 0)}/20")
    return [e(t) for t in x]


def _di_hyperliquid(p):
    """Khusus koin OKX: apakah koin ini juga bisa dibeli di Hyperliquid?"""
    x = p.get("hl")
    if not x:
        return "ℹ️ Koin ini <b>tidak ada di Hyperliquid</b>, jadi butuh akun OKX."
    return ("ℹ️ Koin ini juga ada di Hyperliquid" + (f" dengan nama {e(x['koin'])} (harganya 1.000x lipat)" if x["koin"] != D.tanpa_bursa(p["koin"]) else "")
            + f", tapi volumenya di sana hanya ${angka(x['volume'] / 1e6)} juta. Harganya bisa sedikit berbeda dari angka di atas.")


def sinyal(p, sekarang=None):
    """Dua pesan: (teks di bawah gambar, lanjutan). Paragraf pindah ke lanjutan kalau tidak muat di bawah gambar."""
    naik = p["arah"] == "LONG"
    _, nama, sektor = info_koin(p["koin"])
    okx = D.dari_okx(p["koin"])
    atas = [f"{'🟢' if naik else '🔴'} <b>SINYAL {p['arah']} PERP · GRADE {p['grade']}{' · OKX' if okx else ''}</b>"]
    if label_mode():
        atas.append(label_mode())
    if p["pola"] == L.PERINGATAN:
        atas.append(peringatan_pola())
    atas += [f"<b>{e(nama)} ({e(D.tanpa_bursa(p['koin']))})</b> · {e(sektor)} · skor <b>{angka(p['skor'])}/100</b>", ""]
    a, b = area(p)
    ukuran = p["risiko_modal"] / p["risiko"]                         # % modal: risiko dibagi jarak SL
    R = ["💵 <b>RENCANA</b>",
         f"Area {p['arah'].lower()}: <code>{harga(a)}</code> – <code>{harga(b)}</code>",
         f"Stop loss: <code>{harga(p['sl_awal'])}</code> ({ubah(p, p['sl_awal'])})",
         f"TP1: <code>{harga(p['tp1'])}</code> ({ubah(p, p['tp1'])}) → titik cek",
         f"TP2: <code>{harga(p['tp2'])}</code> ({ubah(p, p['tp2'])}) → tutup semua",
         f"Risk/reward setelah biaya: <b>1 : {angka(p['rr'])}</b>",
         f"Risiko {angka(p['risiko_modal'], 2)}% modal → posisi ±{angka(ukuran, 0)}% modal{_besar(ukuran)}",
         f"Leverage <b>{p['leverage']}x isolated</b> → margin ±{angka(ukuran / p['leverage'])}% modal{_besar(ukuran / p['leverage'])}",
         f"Berlaku sampai {jam(p['berlaku'], p['waktu'])} · tutup paling lambat {jam(p['waktu'] + P.TAHAN_MAKS_JAM * 3_600_000, p['waktu'])}"]
    if p["status"] == "tunggu" and sekarang:
        R.append(f"⏳ <b>Harga sekarang {harga(sekarang)}, sudah di luar area.</b> Tunggu kembali ke area, jangan dikejar.")
    X = ["🚫 <b>BATALKAN KALAU</b>",
         f"• Harga sudah di {'atas' if naik else 'bawah'} {harga(p['batas'])}: jangan dikejar",
         f"• Harga menyentuh {harga(p['sl_awal'])} (SL) atau {harga(p['tp2'])} (TP2) sebelum kamu masuk",
         f"• Sudah lewat jam {jam(p['berlaku'], p['waktu'])} dan belum terisi" + (f" (ada {p['agenda']['judul']} jam {jam(p['agenda']['ts'], p['waktu'])})" if p.get("agenda") else ""), "",
         *([_di_hyperliquid(p), ""] if okx else []),
         f"Begitu masuk, <b>langsung pasang SL dan TP2 di {D.bursa(p['koin'])}</b>. Bot hanya mengecek tiap 15 menit.",
         *([f"Catatan bot: masuk di {harga(p['masuk'])} jam {jam(p['waktu_masuk'])}."] if p["status"] == "aktif" else []), "",
         "<blockquote expandable><b>Data lengkap</b>\n" + "\n".join(_rincian(p)) + "</blockquote>", KAKI]
    kata = paragraf(p)
    teks = "\n".join(atas + [kata, ""] + R)
    if panjang(teks) > CAPTION_MAKS:
        teks, X = "\n".join(atas + R), [f"<b>{e(nama_koin(p['koin']))}</b>", kata, ""] + X
    return teks, "\n".join(X)


# ================================================================== kabar sinyal & posisi
def _judul(p):
    return f"{p['arah']} {e(nama_koin(p['koin']))}"


def masuk_area(p, px):
    a, b = area(p)
    return (f"🔔 <b>KEMBALI KE AREA · {_judul(p)}</b>\nHarga {harga(px)}, area <code>{harga(a)}</code> – <code>{harga(b)}</code>. "
            f"Sinyalnya masih berlaku sampai {jam(p['berlaku'], p['waktu'])}.\n"
            f"SL <code>{harga(p['sl'])}</code> · TP1 <code>{harga(p['tp1'])}</code> · TP2 <code>{harga(p['tp2'])}</code>\n"
            f"Bot mencatat masuk di {harga(p['masuk'])}.")


def batal(p, alasan):
    return (f"❌ <b>SINYAL BATAL · {_judul(p)}</b>\n{e(alasan[0].upper() + alasan[1:])}. Jangan masuk lagi di sinyal ini.\n"
            "Tidak dihitung sebagai posisi.")


def tp1(p):
    return (f"🎯 <b>TP1 TERCAPAI · {_judul(p)}</b>\nHarga {harga(p['tp1'])} ({ubah(p, p['tp1'], 'masuk')}). "
            f"Boleh pindahkan SL ke harga masuk {harga(p['masuk'])}. Belum perlu ditutup.\n"
            "<i>Di catatan bot, SL sudah dipindah ke harga masuk.</i>")


def _hasil(p):
    return f"Hasil setelah biaya: <b>{angka(p['hasil_r'], 1, True)}R</b> = {persen(p['hasil_persen'], 2)} modal"


def tutup(p):
    g, kunci = ubah(p, p["keluar"], "masuk"), p["alasan"]
    if kunci == "SL":
        L_ = [f"🛑 <b>SL KENA · {_judul(p)}</b>",
              f"Ditutup di {harga(p['keluar'])}. Risiko yang direncanakan {angka(p['risiko_modal'], 2)}% modal, ditambah biaya."]
    elif kunci == "TP2":
        L_ = [f"✅ <b>TP2 TERCAPAI · {_judul(p)}</b>", f"Tutup semua di {harga(p['keluar'])} ({g})."]
    elif kunci == "BEP":
        L_ = [f"⚪ <b>KEMBALI KE HARGA MASUK · {_judul(p)}</b>", f"Setelah TP1, harga balik ke {harga(p['keluar'])}. Posisi ditutup hampir impas."
              if p["tp1_kena"] else f"Harga balik ke {harga(p['keluar'])}. Posisi ditutup hampir impas."]
    elif kunci == "Waktu habis":
        L_ = [f"⌛ <b>48 JAM HABIS · {_judul(p)}</b>", f"Belum kena TP2 atau SL. Tutup sekarang, catatan bot ditutup di {harga(p['keluar'])} ({g})."]
    else:
        L_ = [f"🏁 <b>POSISI DITUTUP · {_judul(p)}</b>", f"{e(kunci)}, di {harga(p['keluar'])} ({g})."]
    L_.append(_hasil(p))
    if p["waktu_keluar"] < p["berlaku"] and kunci in ("SL", "TP2", "BEP"):
        L_.append(f"Sinyalnya ikut batal walaupun belum jam {jam(p['berlaku'], p['waktu'])}. <b>Kalau belum masuk, jangan masuk lagi.</b>")
    return "\n".join(L_)


def berhenti(now):
    return (f"⏸ <b>BERHENTI DULU HARI INI</b>\nSudah {P.SL_BERUNTUN_MAKS} kali kena SL berturut-turut. "
            f"Sinyal baru dibuka lagi {'besok' if wib(now).hour >= 7 else 'nanti'} jam 07.00.")


def bahaya_posisi(p, b):
    kata = ("Kamu punya sinyal LONG aktif di koin ini. Cek kebenarannya sekarang, lalu pertimbangkan keluar." if p["arah"] == "LONG" else
            "Kamu punya sinyal SHORT aktif di koin ini. Beritanya searah, tapi harga bisa bergerak liar. Pastikan SL terpasang.")
    return f"🚨 <b>BERITA BAHAYA · {e(nama_koin(p['koin']))}</b>\n{_berita(b)}\n{kata}"


def darurat(b):
    return f"🚨 <b>BERITA DARURAT PASAR</b>\n{_berita(b)}\nCek posisi dan dana kamu. Ini hanya kabar, aturan sinyal bot tidak berubah."


def _rentang(a):
    return f"<code>{harga(a['bawah'])}</code>" + (f" – <code>{harga(a['atas'])}</code>" if a["atas"] > a["bawah"] else "")


def area_pilihan(a, px, arah):
    return (f"🔔 <b>{e(nama_koin(a['koin']))} MASUK AREA PANTAUANMU</b>\nArea {_rentang(a)}, harga sekarang {harga(px)}{arah}.\n"
            "<i>Ini peringatan harga, bukan sinyal.</i>")


def _berita(b):
    j = e(b["judul"][:200])
    link = html.escape(b.get("link") or "", quote=True)
    return (f'<a href="{link}">{j}</a>' if link.startswith("https://") else j) + f" <i>({e(b['sumber'])}, {tgl(b['ts'])})</i>"


# ================================================================== laporan
def statistik(x):
    """x = daftar posisi selesai dari jurnal."""
    r = [p["hasil_r"] for p in x]
    n = len(r)
    if not n:
        return None
    total, puncak, turun = 0.0, 0.0, 0.0
    for p in sorted(x, key=lambda p: p["waktu_keluar"]):
        total += p["hasil_persen"]
        puncak = max(puncak, total)
        turun = max(turun, puncak - total)
    return {"n": n, "menang": sum(v > 0 for v in r) / n * 100, "rata": sum(r) / n, "total": total, "turun": turun}


def _baris(nama, x):
    s = statistik(x)
    return (f"• <b>{e(nama)}</b>: {s['n']} posisi, menang {angka(s['menang'], 0)}%, rata-rata {angka(s['rata'], 2, True)}R, total {persen(s['total'], 2)}"
            if s else f"• <b>{e(nama)}</b>: belum ada")


def _kemajuan(jurnal):
    n = len(jurnal)
    if n < P.POSISI_UJI_MIN:
        return f"🧪 Paper trade: <b>{n} dari {P.POSISI_UJI_MIN} posisi</b>. Belum cukup untuk dinilai, jangan pakai uang asli dulu."
    rata = statistik(jurnal)["rata"]
    ralat = 2 * (sum((p["hasil_r"] - rata) ** 2 for p in jurnal) / (n - 1)) ** 0.5 / n ** 0.5
    nilai = ("ada tanda untung" if rata > ralat else "rugi" if rata < -ralat else "belum terbukti untung atau rugi")
    return f"🧪 Paper trade: <b>{n} posisi</b>, rata-rata {angka(rata, 2, True)}R (ralat ±{angka(ralat, 2)}R). Kesimpulan: <b>{nilai}</b>."


def laporan(d, mingguan=False):
    """d disusun oleh bot.susun_laporan()."""
    t, now = wib(d["now"]), d["now"]
    x = [f"{'🗓 <b>LAPORAN MINGGUAN</b>' if mingguan else '☀️ <b>LAPORAN HARIAN</b>'} · {HARI[t.weekday()]}, {tgl(now, tahun=True)}", ""]
    b = d.get("btc")
    if b:
        naik = b["naik"]
        x += [f"{'🟢' if naik else '🔴'} <b>BTC {harga(b['harga'])}</b>, {persen(b['jarak'] * 100)} dari EMA50 H4",
              f"Bot mencari sinyal <b>{'LONG' if naik else 'SHORT'}</b>. Sinyal {'short' if naik else 'long'} ditahan sampai BTC berbalik."]
    if d.get("koin"):
        k = d["koin"]
        asal = f" ({k['jumlah'] - k['okx']} di Hyperliquid, {k['okx']} di OKX)" if k.get("okx") else ""
        x.append(f"Dari {k['jumlah']} koin bervolume minimal {P.TEKS_VOLUME}{asal}, {k['searah']} koin arahnya mendukung. {k['tunggu']} breakout sedang menunggu retest.")
    x += ["", f"💼 <b>Posisi aktif ({len(d['aktif'])})</b>"]
    for p in d["aktif"]:
        px = d["harga"].get(p["koin"])
        g = 1 if p["arah"] == "LONG" else -1
        if p["status"] == "tunggu":
            x.append(f"• <b>{_judul(p)}</b> {p['grade']}: menunggu harga kembali ke area")
        else:
            x.append(f"• <b>{_judul(p)}</b> {p['grade']}, sudah {(now - p['waktu_masuk']) // 3_600_000} jam"
                     + (f", {persen(g * (px / p['masuk'] - 1) * 100)}" if px else "") + (", TP1 ✅" if p["tp1_kena"] else ""))
    if not d["aktif"]:
        x.append("Tidak ada.")
    if d["berhenti"]:
        x.append("⏸ Sinyal baru sedang berhenti karena 2 SL berturut-turut.")
    rentang = 7 * 86_400_000 if mingguan else 86_400_000
    baru = [p for p in d["jurnal"] if p["waktu_keluar"] > now - rentang]
    x += ["", f"📒 <b>Hasil {'7 hari' if mingguan else '24 jam'} terakhir</b>"]
    if mingguan:
        x.append(_baris("Semua", baru))
    else:
        x += [f"• {_judul(p)} {p['grade']}: {e(p['alasan'])}, {angka(p['hasil_r'], 1, True)}R ({persen(p['hasil_persen'], 2)})" for p in baru] or ["Belum ada posisi yang selesai."]
    if mingguan:
        x += ["", "📊 <b>Sejak awal</b>"] + [_baris(n, [p for p in d["jurnal"] if f(p)]) for n, f in (
            ("Semua", lambda p: True), ("Grade A", lambda p: p["grade"] == "A"), ("Grade AA", lambda p: p["grade"] == "AA"),
            ("Grade AAA", lambda p: p["grade"] == "AAA"), ("LONG", lambda p: p["arah"] == "LONG"), ("SHORT", lambda p: p["arah"] == "SHORT"),
            ("Dengan pola jelas", lambda p: p["pola"] != L.PERINGATAN), ("Tanpa pola jelas", lambda p: p["pola"] == L.PERINGATAN))]
        if any(D.dari_okx(p["koin"]) for p in d["jurnal"]):
            x += [_baris(n, [p for p in d["jurnal"] if D.bursa(p["koin"]) == n]) for n in ("Hyperliquid", "OKX")]
        s = statistik(d["jurnal"])
        if s:
            x.append(f"Penurunan terdalam: {persen(-s['turun'], 2)} modal")
    x += ["", _kemajuan(d["jurnal"])]
    if d.get("area"):
        x += ["", f"🔔 <b>Area pantauanmu ({len(d['area'])})</b>"] + [f"• {e(nama_koin(a['koin']))} {_rentang(a)}" for a in d["area"][:10]]
    if d.get("hampir"):
        x += ["", "🟡 <b>Hampir jadi sinyal, tapi tidak dikirim</b>"] + [
            f"• {e(y['arah'])} {e(nama_koin(y['koin']))} jam {jam(y['ts'], now) if wib(y['ts']).date() == t.date() else 'kemarin ' + jam(y['ts'])}: {e(y['alasan'][:160])}" for y in d["hampir"][-8:]]
    if d.get("berita"):
        x += ["", f"📰 <b>Berita penting {'minggu ini' if mingguan else '24 jam terakhir'}</b>"] + [f"{y['ikon']} {_berita(y)}" for y in d["berita"]]
    if d.get("agenda"):
        x += ["", "📅 <b>Agenda besar</b> (sinyal ditahan 1 jam sebelum dan sesudahnya)"] + [f"• {tgl(a['ts'], jam=True)}: {e(a['judul'])}" for a in d["agenda"][:8]]
    if d.get("masalah"):
        x += ["", "🔧 <b>Sumber data bermasalah</b>: " + e(", ".join(d["masalah"]))]
    return "\n".join(x + ["", KAKI])
