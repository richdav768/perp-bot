"""
PENGATURAN BOT PERPETUAL HYPERLIQUID + OKX
[ACC]    = sudah disetujui.
[TEKNIS] = rincian yang dibutuhkan komputer untuk menjalankan aturan [ACC].
"""
import os

FOLDER = os.path.dirname(os.path.abspath(__file__))
FOLDER_DATA = os.environ.get("FOLDER_DATA") or os.path.join(FOLDER, "data")
CACHE = os.path.join(FOLDER, "cache")                                  # hanya untuk backtest
HASIL = os.path.join(FOLDER, "hasil")


def _muat_config_env():
    """Baca config.env (format KUNCI=nilai). Nilai yang sudah ada di environment tidak ditimpa."""
    path = os.path.join(FOLDER, "config.env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8-sig") as f:
        for baris in f:
            baris = baris.strip()
            if not baris or baris.startswith("#") or "=" not in baris:
                continue
            k, v = baris.split("=", 1)
            v = v.strip().strip('"').strip("'")
            if v:
                os.environ.setdefault(k.strip(), v)


_muat_config_env()


def _env(nama, bawaan=""):
    return (os.environ.get(nama) or "").strip() or bawaan


# ------------------------------------------------------------------ rahasia & pilihan pengguna
TELEGRAM_BOT_TOKEN = _env("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = _env("TELEGRAM_CHAT_ID")
MODE = _env("MODE", "paper").lower()                                   # "paper" atau "live" (hanya mengubah label pesan)
try:
    MODAL_USD = float(_env("MODAL_USD", "0").replace(",", "."))        # opsional: pesan ikut menampilkan nominal
except ValueError:
    MODAL_USD = 0.0

# ------------------------------------------------------------------ [ACC] timeframe
TF_ENTRY, TF_KECIL, TF_BESAR = "15m", "1h", "4h"                       # entry, breakout, arah
TF_TEMBUS = (TF_KECIL, TF_BESAR)                                       # breakout dicari di H1 dan H4

# ------------------------------------------------------------------ [ACC] koin
VOLUME_MIN = 6_000_000                                                 # volume 24 jam di bursanya (Hyperliquid, atau OKX untuk koin OKX)
VOLUME_PINDAI = 0.7                                                    # [TEKNIS] koin yang volumenya baru 70% dari batas ikut dipantau, tapi sinyalnya tetap wajib mencapai batas
TEKS_VOLUME = f"${VOLUME_MIN / 1e6:g} juta".replace(".", ",")              # dipakai di pesan, ikut berubah sendiri kalau batasnya diganti
VOLUME_BATAS_LAPORAN = 20_000_000                                      # hanya untuk pengelompokan di laporan backtest
UMUR_LISTING_HARI = 30
SPREAD_MAKS = 0.0005                                                   # 0,05%
BUKAN_CRYPTO = {"PAXG"}                                                # emas; saham & komoditas lain ada di bursa terpisah
OKX_AKTIF = True                                                       # True = koin OKX ikut dicari. False = bot kembali hanya memakai Hyperliquid

# ------------------------------------------------------------------ [ACC] syarat wajib
EMA_BIAS = 50
VOLUME_TEMBUS_MIN = 1.5                                                # dibanding rata-rata 20 candle sebelumnya
VOLUME_RATA_CANDLE = 20
RETEST_MAKS_CANDLE = 24                                                # 24 candle M15 = 6 jam
SL_MIN, SL_MAKS = 0.015, 0.05
FUNDING_MAKS_PER_JAM = 0.00005                                         # 0,005% per jam, hanya kalau kita yang membayar
AGENDA_JAM = 1                                                         # tidak masuk 1 jam sebelum/sesudah Fed & CPI
BAHAYA_BERLAKU_HARI = 7                                                # [TEKNIS] berita bahaya menahan LONG koin itu selama 7 hari, sama dengan spot bot
SUMBER_BERITA_MIN = 2                                                  # [TEKNIS] LONG ditahan kalau sumber berita hidup kurang dari 2

# ------------------------------------------------------------------ [ACC] grade
GRADE = {"A":   {"skor": 70, "rr": 1.5, "volume": 1.5, "risiko": 0.25, "pola": False, "dua_tf": False},
         "AA":  {"skor": 80, "rr": 2.0, "volume": 2.0, "risiko": 0.35, "pola": True, "dua_tf": False},
         "AAA": {"skor": 90, "rr": 2.5, "volume": 2.5, "risiko": 0.50, "pola": True, "dua_tf": True}}
BOBOT = {"arah": 25, "btc": 15, "tembusan": 25, "pola": 15, "retest": 20}
DUA_TF_JAM = 48                                                        # [TEKNIS] "H4 dan H1 sama-sama menembus" = keduanya dalam 48 jam

# ------------------------------------------------------------------ [ACC] posisi
SL_ATR = 0.5                                                           # SL 0,5 ATR H1 di luar ujung retest
TP1_LETAK = 0.5                                                        # setengah jalan ke TP2
SINYAL_BERLAKU_MENIT = 90
SINYAL_BERLAKU_CANDLE = SINYAL_BERLAKU_MENIT // 5                      # dalam candle M5, dipakai backtest
POSISI_MAKS = 4                                                        # jumlah posisi yang boleh jalan bersamaan
TAHAN_MAKS_JAM = 48
SL_BERUNTUN_MAKS = 2                                                   # berhenti sampai jam 07.00 WIB berikutnya
LEVERAGE_MAKS = 5
BIAYA = 0.0015                                                         # buka + tutup: 2 x 0,045% taker + selisih harga
KEJAR_MAKS = 0.25                                                      # [TEKNIS] harga masuk paling jauh 0,25x jarak SL dari harga sinyal
POSISI_UJI_MIN = 100                                                   # paper trade dinilai setelah 100 posisi

# ------------------------------------------------------------------ [TEKNIS] definisi teknikal
ATR_PERIODE = 14
JENDELA = {"15m": (24, 32, 48, 64, 96), "1h": (24, 36, 48, 72, 96), "4h": (24, 36, 48, 72, 96)}      # panjang pola dalam candle
JENDELA_MIRING = {"15m": (32, 48, 72, 96), "1h": (32, 48, 72, 96), "4h": (32, 48, 72, 96)}
KEDALAMAN_MAKS = {"15m": 0.10, "1h": 0.20, "4h": 0.35}
TINGGI_MIN_ATR = 1.5
SENTUHAN_MIN = 2
TOLERANSI_SENTUHAN_ATR = 0.75
TEMBUS_MIN_ATR = 0.1                                                   # candle ditutup minimal 0,1 ATR melewati level
RETEST_DEKAT_ATR = 0.25                                                # retest = mendekat sampai 0,25 ATR dari level
RETEST_GAGAL_ATR = 0.5                                                 # M15 ditutup 0,5 ATR di sisi yang salah = tembusan gagal
PIVOT_ARAH = 3                                                         # low/high H4 sah setelah 3 candle di kiri dan kanannya

# ------------------------------------------------------------------ [TEKNIS] bot live
TF_PANTAU = "1m"                                                       # candle untuk memantau TP/SL
CANDLE_H1, CANDLE_H4 = 300, 400                                        # jumlah candle yang diambil dari Hyperliquid
SINYAL_TELAT_MENIT = 45                                                # kalau jadwal terlambat: konfirmasi yang lebih tua dari ini tidak dikirim
GAGAL_KABARI_JAM = 1                                                   # kabari kalau Hyperliquid tidak bisa dibaca selama 1 jam
INTERVAL_MENIT = 15
AREA_MAKS, AREA_BERLAKU_HARI = 30, 60
JAM_LAPORAN_WIB, HARI_LAPORAN_MINGGUAN = 7, 0                          # jam 07.00, dan 0 = Senin
