# Panduan Perp Bot Hyperliquid + OKX

Bot ini mencari sinyal **LONG dan SHORT** untuk koin perpetual di Hyperliquid dan OKX, memberi grade A, AA, atau AAA, lalu mengirimnya ke Telegram. Bot **tidak pernah membuka atau menutup posisi sendiri**, dan tidak butuh wallet, private key, atau API key.

> ## ⚠️ Baca dulu: belum terbukti untung
>
> | Periode uji | Hasil (% modal) |
> |---|---|
> | Feb – Nov 2024 | +6,7% |
> | Des 2024 – Nov 2025 | +6,9% |
> | Des 2025 – Nov 2026 | +8,7% |
>
> Dari 1.404 posisi, hanya **23% yang menang**, dengan rata-rata +0,05R dan ralat ±0,10R. Penurunan terdalamnya −22,1% modal. Karena ralatnya lebih besar dari rata-ratanya, hasil plus ini masih bisa kebetulan.
> Uji ini memakai harga Binance, **perkiraan** volume Hyperliquid, dan batas volume $6 juta.
>
> **Koin tambahan dari OKX belum pernah diuji di data lama.** Uji terdekat (rata-rata 40–62 koin, setahun terakhir, termasuk koin yang lebih sepi) hasilnya antara +3,4% dan −6,0%, dibanding +8,7% kalau hanya koin Hyperliquid.
>
> **Pakai paper trade dulu sampai minimal 100 posisi (sekitar 2–3 bulan). Jangan pakai uang asli.**

# Yang baru: OKX

Semua fitur lama tetap ada. Yang ditambah sumber koinnya, dan batas volumenya diturunkan dari $10 juta ke **$6 juta** (berlaku untuk dua bursa).

| | Penjelasan |
|---|---|
| Koin Hyperliquid | Sama persis seperti sebelumnya |
| Koin OKX | Perp crypto (USDT) di OKX dengan volume minimal $6 juta. Aturan, grade, dan gambarnya sama. Saham dan emas tidak ikut |
| Koin yang ada di dua-duanya | Kalau volumenya di Hyperliquid sudah $6 juta, dinilai dari Hyperliquid. Kalau belum, dinilai dari OKX. Jadi tidak dobel |
| Tanda di Telegram | Sinyal OKX judulnya berakhiran **· OKX**. Sinyal tanpa tanda berarti Hyperliquid |
| Batas posisi | Tetap maksimal 4 posisi, **digabung** untuk dua bursa. Berhenti setelah 2 SL berturut-turut juga digabung |
| Kalau OKX bermasalah | Bot tetap jalan dengan koin Hyperliquid, dan kamu dikabari sekali |
| Mematikan OKX | Di `pengaturan.py`, ubah `OKX_AKTIF = True` menjadi `OKX_AKTIF = False` |

Bot tidak butuh akun atau API key OKX untuk membaca data. **Untuk trading di OKX kamu butuh akun OKX.** Sebelum mendaftar, cek dulu apakah bursanya ada di daftar resmi OJK. Di setiap sinyal OKX tertulis apakah koinnya juga ada di Hyperliquid.

## Kalau versi lama sudah ada di GitHub
Jadwal, token, dan catatan posisi lama tetap dipakai. Kamu hanya menimpa filenya:
1. Ekstrak `perp-bot-okx.zip`, lalu buka foldernya sampai terlihat file `bot.py`.
2. Buka repository `perp-bot` di GitHub → **Add file** → **Upload files**.
3. Seret semua file dan folder seperti di bagian 2.2 (**kecuali `config.env`**), lalu klik **Commit changes**. File yang namanya sama otomatis diganti.
4. Buka tab **Actions** → **Perp Bot** → **Run workflow** → pilih `cek`. Klik hasilnya, lalu buka langkah **Jalankan bot**.
5. **Berhasil kalau** ada empat baris `OK     OKX ...`. Kalau tulisannya `GAGAL  OKX ...`, server GitHub ditolak OKX. Bot tetap jalan seperti versi lama, dan kirim screenshot-nya ke Claude.

File `.github/workflows/perp-bot.yml` **tidak perlu diubah**. **Jangan jalankan versi lama dan versi ini bersamaan**, karena sinyal Hyperliquid-nya akan dobel.

Kalau versi lama belum ada di GitHub, ikuti tiga tahap di bawah dari awal.

---

Pemasangannya ada tiga tahap. **Selesaikan satu tahap dulu sebelum lanjut ke tahap berikutnya.**

| Tahap | Tujuan |
|---|---|
| 1. Laptop | Memastikan bot dan Telegram-nya berfungsi |
| 2. GitHub | Supaya bot jalan tanpa laptop |
| 3. cron-job.org | Supaya bot jalan tepat tiap 15 menit |

---

# TAHAP 1. Laptop

### 1.1 Ekstrak
Klik kanan `perp-bot-okx.zip` → **Extract All**. Taruh di Desktop sebagai folder sendiri, **jangan digabung dengan folder `spot-bot`**.
Buka foldernya sampai kamu melihat file `bot.py`.

### 1.2 Buat bot Telegram baru
Bot ini **harus punya token sendiri**. Kalau memakai token spot bot, perintah Telegram-nya akan tertukar.
1. Di Telegram, cari **@BotFather**, kirim `/newbot`.
2. Ketik nama, misalnya `Perp Bot Saya`.
3. Ketik username yang berakhiran `bot`, misalnya `rich_perp_bot`.
4. BotFather mengirim token, bentuknya seperti `8123456789:AAH...`. Salin.
5. Buka bot barumu, tekan **START**, lalu kirim `halo`.

### 1.3 Isi config.env
1. Klik kanan `config.env` → **Open with** → **Notepad**.
2. Tempel token tepat setelah tanda `=` di baris `TELEGRAM_BOT_TOKEN=`.
3. Di baris `TELEGRAM_CHAT_ID=`, isi angka yang **sama dengan spot bot**. Chat ID adalah nomor akunmu, jadi tidak berubah.
4. Tekan **Ctrl+S**, lalu tutup.

Hasilnya seperti ini, tanpa spasi dan tanpa tanda kutip:
```
TELEGRAM_BOT_TOKEN=8123456789:AAHxxxxxxxxxxxxxxxxxxxx
TELEGRAM_CHAT_ID=123456789
```

### 1.4 Buka CMD di folder ini
Di jendela folder `perp-bot-okx`, klik kotak alamat di bagian atas, ketik `cmd`, tekan **Enter**. Muncul jendela hitam. Semua perintah di bawah diketik di sana.

### 1.5 Pasang library
```
python -m pip install -r requirements.txt
```
Kalau muncul "Requirement already satisfied", berarti sudah terpasang dari spot bot. Itu normal.

### 1.6 Tes Telegram
```
python bot.py telegram-test
```
**Berhasil kalau:** di Telegram masuk satu pesan "Perp Bot terhubung" dan **dua contoh gambar** (long dan short).

### 1.7 Tes data
```
python bot.py cek
```
**Berhasil kalau:** baris terakhirnya `Semua sumber wajib berfungsi. Bot siap dijalankan.`
Kalau hanya baris OKX yang `GAGAL` di laptop, lanjut saja. Bisa jadi internetmu yang memblokir OKX, dan di GitHub hasilnya bisa berbeda.

Tahap 1 selesai. Kalau mau dijalankan di laptop saja, klik dua kali `jalankan_bot` dan biarkan jendelanya terbuka. Kalau mau tanpa laptop, lanjut ke Tahap 2.

---

# TAHAP 2. GitHub

### 2.1 Buat repository
Di github.com, klik **+** di kanan atas → **New repository**. Isi nama `perp-bot`, pilih **Private**, lalu **Create repository**.

### 2.2 Unggah file
1. Di halaman repository itu, klik **uploading an existing file**.
2. Seret file dan folder ini ke halaman tersebut:

| Unggah ✅ | Jangan diunggah ❌ |
|---|---|
| Semua file `.py` | **`config.env`** (isinya token rahasia) |
| `koin.json`, `requirements.txt` | folder `data` |
| folder `font` dan folder `uji` | folder `__pycache__` |
| `PANDUAN.md`, `ISI-FILE-GITHUB.txt`, `jalankan_bot.bat` | |

3. Tunggu sampai semuanya terunggah, lalu klik **Commit changes**.

### 2.3 Buat file jadwal
Folder `.github` biasanya tersembunyi atau tidak ikut terunggah, jadi dibuat langsung di GitHub:
1. Klik **Add file** → **Create new file**.
2. Di kotak nama, ketik persis: `.github/workflows/perp-bot.yml`
3. Buka `ISI-FILE-GITHUB.txt` di laptop dengan Notepad, tekan **Ctrl+A** lalu **Ctrl+C**.
4. Tempel di kotak besar di GitHub, lalu klik **Commit changes**.

### 2.4 Masukkan token sebagai rahasia
Buka **Settings** (milik repository, bukan akun) → **Secrets and variables** → **Actions** → **New repository secret**. Buat dua:

| Name | Secret |
|---|---|
| `TELEGRAM_BOT_TOKEN` | token dari @BotFather |
| `TELEGRAM_CHAT_ID` | angka Chat ID |

### 2.5 Coba jalankan
Buka tab **Actions** → **Perp Bot** → **Run workflow**. Pilih `cek`, klik tombol hijau **Run workflow**, tunggu sampai tandanya hijau ✅. Lalu ulangi dengan pilihan `sekali`.

**Berhasil kalau:** dua-duanya hijau, dan setelah `sekali` kamu menerima Laporan Harian di Telegram (kalau sudah lewat jam 07.00).

---

# TAHAP 3. cron-job.org

### 3.1 Buat kunci GitHub
Kunci yang dibuat khusus untuk `spot-bot` tidak berlaku di repository lain, jadi buat yang baru.
1. Di GitHub, klik foto profil → **Settings** → **Developer settings** (paling bawah) → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**.
2. **Token name:** `perp-bot`. **Expiration:** pilih yang paling lama.
3. **Repository access:** pilih **Only select repositories**, lalu pilih `perp-bot`.
4. **Permissions** → **Add permissions** → centang **Actions** → ubah **Read-only** menjadi **Read and write**. Langkah ini yang dulu menyebabkan error 403.
5. Klik **Generate token**, lalu salin kuncinya (`github_pat_...`). Kunci ini hanya muncul sekali.

### 3.2 Buat jadwal
Di cron-job.org, klik **Create cronjob**.

**Tab Common:**

| Kotak | Isi |
|---|---|
| Title | `Perp Bot` |
| URL | `https://api.github.com/repos/richdav768/perp-bot/actions/workflows/perp-bot.yml/dispatches` |
| Execution schedule | pilih **Custom**, lalu isi crontab `2,17,32,47 * * * *` |

**Tab Advanced:**

| Kotak | Isi |
|---|---|
| Header 1 | Key `Authorization` · Value `Bearer github_pat_...` (ada spasi setelah Bearer) |
| Header 2 | Key `Accept` · Value `application/vnd.github+json` |
| Request method | `POST` |
| Request body | `{"ref":"main"}` |

### 3.3 Tes
Klik **Test run**.

| Hasil | Artinya |
|---|---|
| **204** atau **200** | Berhasil. Klik **Create** |
| 401 | Kuncinya salah salin, atau kata `Bearer ` belum ada |
| 403 | Izin Actions belum **Read and write** |
| 404 | URL salah, atau kuncinya tidak diberi akses ke `perp-bot` |

Selesai. **Jangan jalankan `jalankan_bot` di laptop bersamaan dengan GitHub**, karena sinyalnya akan dobel.

**Soal jatah GitHub:** repository private mendapat jatah gratis $12 per bulan untuk semuanya. Perkiraan saya bot ini memakai $6–8, dan spot bot sekitar $6. Jadi dua bot saja sudah mepet, apalagi kalau `smc-scanner` juga private. Cek di **Settings akun → Billing**. Kalau jatahnya habis, bot berhenti sampai bulan berikutnya.

---

# Kapan bot bekerja

| Kapan | Yang dikerjakan |
|---|---|
| Tiap 15 menit | Cari retest dan konfirmasi M15, pantau posisi, berita, dan perintah Telegram |
| Tiap 1 jam | Cari breakout baru di H1 |
| Tiap 4 jam | Cari breakout baru di H4 dan perbarui arah koin serta BTC |
| Jam 07.00 WIB | Laporan harian. Hari Senin laporan mingguan |

Di data uji (Hyperliquid saja), rata-rata ada sekitar **9–10 posisi per minggu**. Dengan OKX kemungkinan lebih banyak. Kadang kosong beberapa hari, kadang muncul beberapa sekaligus.

# Aturan sinyal

| Syarat | 🟢 LONG | 🔴 SHORT |
|---|---|---|
| Arah koin di H4 | Di atas EMA50, low makin tinggi | Di bawah EMA50, high makin rendah |
| BTC di H4 | Di atas EMA50 | Di bawah EMA50 |
| Tembusan H1 atau H4 | Candle **ditutup** di atas resistance | Candle **ditutup** di bawah support |
| Volume tembusan | Minimal 1,5x rata-rata 20 candle | Sama |
| Retest di M15, maksimal 6 jam | Kembali ke level, lalu memantul naik | Kembali ke level, lalu ditolak turun |
| Jarak SL | 1,5–5% | Sama |
| Funding yang kamu bayar | Maksimal 0,005% per jam | Sama |
| Berita bahaya koin itu | Menahan sinyal | Tidak menahan |
| Fed dan CPI | Tidak ada sinyal 1 jam sebelum dan sesudahnya | Sama |

Koinnya: crypto di perp Hyperliquid dan OKX, volume minimal $6 juta per hari di bursanya, listing minimal 30 hari, spread maksimal 0,05%.

| | A | AA | AAA |
|---|---|---|---|
| Skor minimal | 70 | 80 | 90 |
| Risk/reward setelah biaya | 1,5 | 2 | 2,5 |
| Volume tembusan | 1,5x | 2x | 2,5x |
| Tambahan | – | Pola jelas | Pola jelas, H1 dan H4 sama-sama menembus |
| Risiko modal | 0,25% | 0,35% | 0,5% |

- **Pola:** 12 pola dari foto dan versi kebalikannya. Breakout tanpa pola jelas tetap dikirim sebagai grade A, dengan peringatan HURUF BESAR.
- **Batas:** maksimal 4 posisi, satu koin satu posisi, paling lama 48 jam. Setelah 2 SL berturut-turut, bot berhenti sampai jam 07.00 WIB berikutnya.

**Cara skor dihitung (total 100)**

| Bagian | Nilai | Isinya |
|---|---|---|
| Arah H4 | 25 | EMA50 searah, high/low searah, harga tidak kejauhan dari EMA50 |
| BTC | 15 | BTC searah, dan koinnya lebih kuat dari BTC dalam 24 jam (lebih lemah untuk short) |
| Tembusan | 25 | Volume besar, penutupan candle kuat, belum kejauhan dari level |
| Pola | 15 | Pola jelas 15. Tanpa pola tapi level diuji 3 kali: 5 |
| Retest | 20 | Volume retest lebih kecil, candle konfirmasi kuat, retest tidak dalam |

# Cara membaca sinyal

**Boleh masuk selama ketiganya terpenuhi:**
1. Belum lewat jam **Berlaku sampai** (1 jam 30 menit).
2. Harga masih di dalam **area** yang tertulis.
3. Harga belum menyentuh SL atau TP2.

Kalau salah satu gagal, lewatkan. Kalau sinyalnya batal lebih cepat, bot mengabari.

**Kalau nanti sudah memakai uang asli:**
- Pilih **Isolated** dan leverage yang tertulis di sinyal (maksimal 5x).
- Pasang **SL dan TP2 langsung di Hyperliquid** begitu masuk. Bot hanya mengecek tiap 15 menit, jadi jangan mengandalkan kabar dari bot.
- Untuk sinyal OKX, pasang SL dan TP2-nya di OKX. Biaya OKX biasanya sedikit lebih tinggi dari Hyperliquid, dan funding-nya ditagih tiap beberapa jam, bukan tiap jam.
- Hyperliquid memicu SL dan TP dengan **mark price**, sedangkan bot memakai harga transaksi. Hasilnya kadang sedikit berbeda.
- Ukuran posisi dihitung dari risiko, bukan dari leverage. Menaikkan leverage tidak menambah untung kalau ukuran posisinya sama, hanya mendekatkan harga likuidasi.

# Pesan yang akan kamu terima

| Pesan | Artinya |
|---|---|
| 🟢 / 🔴 Sinyal LONG / SHORT | Gambar, alasan, dan rencana. Pesan kedua berisi syarat batal dan data lengkap |
| 🔔 Kembali ke area | Saat sinyal dikirim harganya di luar area, dan sekarang sudah kembali |
| ❌ Sinyal batal | Harga tidak kembali ke area, atau sudah kena SL/TP2 lebih dulu |
| 🎯 TP1 tercapai | Boleh pindahkan SL ke harga masuk. Belum perlu ditutup |
| ✅ TP2 · 🛑 SL · ⚪ harga masuk · ⌛ 48 jam habis | Posisi selesai, beserta hasil bersihnya |
| ⏸ Berhenti dulu hari ini | Sudah 2 SL berturut-turut |
| 🚨 Berita bahaya | Ada berita buruk tentang koin yang sedang dipegang, atau tentang bursa besar |
| ☀️ Laporan harian · 🗓 Laporan mingguan | Arah BTC, posisi, hasil, dan kemajuan menuju 100 posisi |

**R** adalah jarak dari harga masuk ke SL. Hasil +2R berarti untung dua kali risikonya.

# Perintah Telegram

| Perintah | Fungsi |
|---|---|
| `/posisi` | Lihat posisi aktif |
| `/laporan` | Kirim laporan sekarang |
| `/pantau SOL 120 125` | Beri tahu saat SOL masuk area 120–125 |
| `/daftar` · `/hapus SOL` | Lihat atau hapus area pantauan |
| `/bep SOL` | SL di catatan bot pindah ke harga masuk |
| `/tutup SOL` | Tutup posisi di catatan bot |
| `/bantuan` | Daftar perintah |

Di GitHub, perintah dibalas saat bot berikutnya jalan, jadi bisa menunggu sampai 15 menit. Di laptop, langsung dibalas.

# Kalau ada masalah

| Masalah | Solusi |
|---|---|
| `python` tidak dikenali | Install ulang Python, dan centang **Add Python to PATH** |
| "Token ditolak Telegram" | Salin ulang token dari @BotFather. Pastikan tidak ada spasi |
| Pesan tes tidak masuk | Pastikan sudah menekan **START** di bot yang baru |
| Hyperliquid GAGAL | Ganti jaringan, misalnya hotspot HP, atau langsung pakai GitHub |
| OKX GAGAL | Bot tetap jalan dengan Hyperliquid. Kalau di GitHub juga GAGAL, kirim screenshot-nya ke Claude |
| "Jam komputermu meleset" | Settings Windows → Time & language → nyalakan **Set time automatically** |
| Tidak ada sinyal beberapa hari | Kirim `/laporan`. Biasanya karena koin yang searah dengan BTC sedang sedikit |
| Actions merah ❌ | Klik yang merah, buka langkah yang gagal, lalu kirim screenshot-nya ke Claude |
| Pesan "Bot belum bisa membaca data" | Tunggu. Bot mencoba lagi tiap 15 menit dan mengabari kalau sudah pulih |

# Tambahan (boleh dilewati)

- Catatan semua posisi yang sudah selesai ada di `data/jurnal.csv`. Di GitHub, letaknya di branch **data**.
- `python uji/tes.py` menjalankan tes semua aturan, tanpa internet.
- `uji/jalankan_backtest.bat` menguji aturan ini di data setahun terakhir dengan volume Hyperliquid yang asli. Unduhannya ratusan MB, jadi pakai Wi-Fi.
- Semua angka aturan ada di `pengaturan.py`. Batas volume ada di baris 51 (`VOLUME_MIN`).

*Alat bantu analisis, bukan nasihat keuangan. Saya bukan penasihat keuangan berlisensi.*
