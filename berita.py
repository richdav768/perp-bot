"""
BERITA & KALENDER EKONOMI [ACC]: berita berfungsi sebagai REM. Berita bahaya menahan sinyal LONG koin itu, dan tidak pernah menambah skor.
"""
import hashlib
import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import data as D
import pengaturan as P

SUMBER = [
    ("Cointelegraph", "rss", "https://cointelegraph.com/rss"),
    ("CoinDesk", "rss", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    ("Decrypt", "rss", "https://decrypt.co/feed"),
    ("The Block", "rss", "https://www.theblock.co/rss.xml"),
    ("Federal Reserve", "rss", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
    ("Watcher Guru", "tg", "https://t.me/s/WatcherGuru"),
    ("Binance", "tg", "https://t.me/s/binance_announcements"),
]
KALENDER = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"

BAHAYA = re.compile(
    r"\b(hack(ed|s|ers?)?|exploit(ed|s)?|drain(ed|s)?|stolen|steals?|breach(ed)?|delist(s|ed|ing)?|rug ?pull(ed)?|"
    r"insolven(t|cy)|bankrupt(cy)?|depegs?|depegged|(halt|suspend|pause|freeze)(s|d|ed)? (all )?(withdrawals?|deposits?|chain|network|block production|trading|transfers?)|"
    r"(network|chain|mainnet) (outage|halt(ed)?)|sued|lawsuit|charged with|indict(ed|ment)|fraud|ponzi|"
    r"arrest(ed|s)?|money laundering|critical (bug|vulnerability)|infinite mint)\b", re.I)
DARURAT = re.compile(
    r"\b(tether|usdt|usdc|circle|binance|coinbase|bybit|okx|kraken)\b.{0,60}\b(depeg\w*|insolven\w*|bankrupt\w*|"
    r"(halt|suspend|freeze)(s|ed)? withdrawals?|hacked)\b", re.I)
FED = re.compile(r"federal funds rate|fomc statement", re.I)
CPI = re.compile(r"^(core )?cpi\b", re.I)
OPINI = re.compile(r"\b(price prediction|price analysis|analysts? (say|says|predict\w*)|here.s why|could|may hit|"
                   r"top \d+|best |how to|what is|opinion|podcast|sponsored|giveaway|competition|rewards?)\b", re.I)
# BTC dan ETH disebut di hampir semua berita peretasan. Untuk keduanya hanya masalah di jaringannya sendiri yang dihitung.
_MASALAH = (r"(network|blockchain|mainnet|core|client|consensus|protocol|chain)\b.{0,60}\b(outage|halt(s|ed)?|down|bugs?|vulnerabilit(y|ies)|"
            r"exploit(ed)?|51% attack|chain split|double.spend|stops? (finali[sz]ing|producing))\b")
JARINGAN = {"BTC": re.compile(r"\bbitcoin(.s)? " + _MASALAH, re.I), "ETH": re.compile(r"\bethereum(.s)? " + _MASALAH, re.I)}
PENTING = [
    (4, "🏛", re.compile(r"\b(fed|fomc|powell|rate (cut|hike)s?|interest rates?|cpi|inflation|jobs report|payrolls|"
                        r"ecb|bank of japan|boj|bank of england|pboc|recession|gdp|treasury yields?)\b", re.I)),
    (4, "🌍", re.compile(r"\b(tariffs?|war|sanctions?|missile|invasion|china|trade deal|shutdown|stimulus)\b", re.I)),
    (3, "📜", re.compile(r"\b(sec|cftc|etfs?|regulat\w+|senate|congress|lawmakers|bill|ban(s|ned)?|mica|legal tender)\b",
                        re.I)),
    (3, "💰", re.compile(r"\b(blackrock|fidelity|microstrategy|strategy|inflows?|outflows?|liquidat\w+|all-time high|"
                        r"billion|treasury|reserve)\b", re.I)),
]
KATA_UMUM = {"near", "gas", "one", "flow", "sand", "compound", "maker", "story", "sky", "optimism", "cosmos", "stacks",
             "beam", "mask", "magic", "portal", "movement", "render", "graph", "the graph", "safe", "sei", "core",
             "gate", "curve", "ether", "sonic", "sign", "layer", "spark", "just", "sun", "prime", "worldcoin", "mantle",
             "immutable", "blur", "jupiter", "raydium", "meme", "cat", "ondo", "gala", "waves", "neo", "ronin", "kite",
             "plasma", "stable", "aster", "hyperlane", "lighter", "fogo", "seeker", "test", "vine", "myro", "blast", "scroll", "sophon", "quant",
             "tensor", "saga", "turbo", "wormhole", "request", "treasure", "walrus", "drift", "orca", "helium", "stellar", "babylon", "big time",
             "launch coin", "peanut the squirrel", "book of meme", "pixels", "manta network", "moo deng", "grass", "maple finance", "pyth network", "initia", "eigen", "trust", "dash", "celestia", "horizen", "arweave", "axie",
             "official trump", "pump", "humanity", "falcon", "midnight", "avalanche", "tron", "sushi", "synthetix"}
KATA_SIMBOL = {"ONE", "GAS", "NEAR", "THE", "AI", "IP", "ID", "IO", "ME", "S", "A", "W", "T", "G", "X", "M", "CAT", "NOT",
               "SAFE", "SKY", "CORE", "OM", "ACT", "FLOW", "MASK", "MOVE", "PEOPLE", "MEME", "SUN", "TRUMP", "PUMP",
               "SIGN", "HOT", "MET", "MON", "TST", "INIT", "NIL", "HYPER", "TURBO", "GOAT", "GRASS", "BLAST", "BLUR", "LAYER", "PROMPT", "BABY",
               "SUPER", "ACE", "ALT", "DASH", "SAGA", "STABLE", "MEGA", "DEEP", "KITE", "MEW", "BRETT", "PURR", "IO", "ALGO", "RENDER", "WIN", "LIT", "BIO", "BAN", "FORM", "OG", "ICE", "EPIC", "CC", "CETF", "ETF", "SEC", "ARK"}
# tambahan untuk koin OKX yang simbol atau namanya kata umum
KATA_UMUM |= {"home", "cap", "river", "open", "order", "tree", "major", "truth", "eden", "momentum", "recall"}
KATA_SIMBOL |= {"HOME", "CAP", "RIVER", "OPEN", "ORDER", "TREE", "MAJOR", "TRUTH", "EDEN", "DUCK", "RECALL"}


def _waktu(x):
    if not x:
        return None
    try:
        d = parsedate_to_datetime(x)
    except (TypeError, ValueError, IndexError):
        try:
            d = datetime.fromisoformat(x.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return int(d.timestamp() * 1000)


def _bersih(x):
    x = re.sub(r"<br\s*/?>", " ", x or "")
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", x))).strip()


def urai_rss(teks, sumber):
    akar = ET.fromstring(teks.strip().encode("utf-8"))
    out = []
    for it in akar.iter():
        tag = it.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        f = {c.tag.split("}")[-1]: c for c in it}
        judul = _bersih("".join(f["title"].itertext())) if "title" in f else ""
        link = (f["link"].text or f["link"].get("href") or "").strip() if "link" in f else ""
        w = next((f[t].text for t in ("pubDate", "published", "updated", "date") if t in f), None)
        if judul:
            out.append({"judul": judul, "link": link, "ts": _waktu(w), "sumber": sumber})
    return out


def urai_telegram(teks, sumber):
    out = []
    for blok in teks.split("tgme_widget_message_wrap")[1:]:
        post = re.search(r'data-post="([^"]+)"', blok)
        isi = re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>', blok, re.S)
        waktu = re.findall(r'<time[^>]*datetime="([^"]+)"', blok)
        if post and isi:
            out.append({"judul": _bersih(isi.group(1))[:220], "link": "https://t.me/" + post.group(1),
                        "ts": _waktu(waktu[-1]) if waktu else None, "sumber": sumber})
    return out


def ambil_semua():
    """Hasil: (daftar berita, daftar sumber hidup, daftar sumber mati)."""
    def satu(s):
        nama, jenis, url = s
        teks = D.ambil(url, coba=2, tunggu=15)
        try:
            x = urai_rss(teks, nama) if jenis == "rss" else urai_telegram(teks, nama)
        except ET.ParseError:
            raise D.GagalAmbil(nama)
        if not x:
            raise D.GagalAmbil(nama)
        return x
    hasil = D.banyak(satu, SUMBER, 7)
    now, semua = D.sekarang_ms(), []
    for x in hasil.values():
        for b in x:
            b["ts"] = min(b["ts"] or now, now)
            b["id"] = hashlib.sha1(re.sub(r"\W+", "", b["judul"].lower())[:90].encode()).hexdigest()[:12]
            semua.append(b)
    hidup = [s[0] for s in hasil]
    return semua, hidup, [s[0] for s in SUMBER if s[0] not in hidup]


def nilai_penting(b):
    """(poin, ikon). Dipakai untuk memilih berita di laporan harian & mingguan."""
    j, poin, ikon = b["judul"], 0, "🔹"
    if BAHAYA.search(j):
        poin, ikon = 4, "🔴"
    for p, ik, rx in PENTING:
        if rx.search(j):
            if p > poin and ikon != "🔴":
                ikon = ik
            poin = max(poin, p) + (1 if poin else 0)
    if re.search(r"\b(bitcoin|btc|ethereum|eth|crypto)\b", j, re.I):
        poin += 1
    if OPINI.search(j):
        poin -= 3
    if b["sumber"] == "Federal Reserve":
        poin, ikon = poin + 2, "🏛"
    return poin, ikon


def sebut_koin(judul, simbol, nama):
    """Apakah judul benar-benar membahas koin ini (bukan kata umum atau proyek lain di jaringannya)?"""
    n = re.escape(nama)
    j = re.sub(rf"\b{n}[- ]based\b|\bon (the )?{n}\b|\b{n} (meme ?coins?|dex|wallets?|apps?|protocol\b.*\bon)\b", " ",
               judul, flags=re.I)
    if re.search(rf"\${re.escape(simbol)}\b", j, re.I):
        return True
    if nama.lower() in KATA_UMUM:
        if re.search(rf"\b{n}\b[\s,']*(s )?(protocol|network|foundation|token|blockchain|coin|labs|chain|finance|dao)\b",
                     j) or re.search(rf"\b{n}\b.{{0,4}}\(\$?{re.escape(simbol)}\)", j):
            return True
    elif len(nama) >= 3 and re.search(rf"\b{n}\b", j, re.I):
        return True
    return len(simbol) >= 3 and simbol not in KATA_SIMBOL and bool(re.search(rf"\b{re.escape(simbol)}\b", j))


def judul_koin(judul, simbol, nama, kata):
    """
    Apakah judul memuat kata bahaya DAN memang tentang koin ini? Untuk nama yang juga kata umum
    (Gala, Near, Flow), cukup kalau nama berhuruf besar itu berada tepat sebelum katanya, misalnya "Gala exploited".
    """
    if simbol in JARINGAN:                                            # "peretas mencuri 500 ETH" bukan masalah di jaringan Ethereum
        return bool(JARINGAN[simbol].search(judul))
    if not kata.search(judul):
        return False
    if sebut_koin(judul, simbol, nama):
        return True
    if nama.lower() not in KATA_UMUM:
        return False
    for m in re.finditer(rf"\b{re.escape(nama)}\b", judul):
        ekor = re.match(r"(?:\W+\w+){1,2}", judul[m.end():])
        if ekor and kata.search(ekor.group(0)):
            return True
    return False


def bahaya_untuk(simbol, nama, arsip, now):
    """Berita bahaya tentang koin ini dalam 7 hari terakhir."""
    batas = now - P.BAHAYA_BERLAKU_HARI * 86_400_000
    return [b for b in arsip if b["ts"] >= batas and judul_koin(b["judul"], simbol, nama, BAHAYA)]


def ambil_kalender():
    """Hanya keputusan The Fed dan CPI Amerika, sesuai aturan."""
    out = []
    for e in D.ambil_json(KALENDER, coba=2):
        t, judul = _waktu(e.get("date")), str(e.get("title") or "")
        nama = "keputusan The Fed" if FED.search(judul) else "CPI Amerika" if CPI.search(judul) else None
        if e.get("country") == "USD" and nama and t and not any(x["judul"] == nama and abs(x["ts"] - t) < 6 * 3_600_000 for x in out):
            out.append({"judul": nama, "ts": t})
    return sorted(out, key=lambda e: e["ts"])
