"""
AGENDA BESAR [ACC]: keputusan The Fed (14.00 waktu New York) dan rilis CPI Amerika (08.30 waktu New York).
Bot tidak mengirim sinyal 1 jam sebelum sampai 1 jam sesudahnya. Jadwal di kalender ekonomi online ikut dipakai sebagai tambahan.
"""
import bisect
import datetime as dt
import pengaturan as P

FED = """2024-01-31 2024-03-20 2024-05-01 2024-06-12 2024-07-31 2024-09-18 2024-11-07 2024-12-18
2025-01-29 2025-03-19 2025-05-07 2025-06-18 2025-07-30 2025-09-17 2025-10-29 2025-12-10
2026-01-28 2026-03-18 2026-04-29 2026-06-17 2026-07-29 2026-09-16 2026-10-28 2026-12-09
2027-01-27 2027-03-17 2027-04-28 2027-06-09 2027-07-28 2027-09-15 2027-10-27 2027-12-08""".split()
CPI = """2024-01-11 2024-02-13 2024-03-12 2024-04-10 2024-05-15 2024-06-12 2024-07-11 2024-08-14 2024-09-11 2024-10-10 2024-11-13 2024-12-11
2025-01-15 2025-02-12 2025-03-12 2025-04-10 2025-05-13 2025-06-11 2025-07-15 2025-08-12 2025-09-11 2025-10-24 2025-12-18
2026-01-13 2026-02-13 2026-03-11 2026-04-10 2026-05-12 2026-06-10 2026-07-14 2026-08-12 2026-09-11 2026-10-14 2026-11-10 2026-12-10
2027-01-13 2027-02-11 2027-03-10 2027-04-13 2027-05-12 2027-06-10""".split()


def _utc_ms(tanggal, jam, menit):
    t = dt.datetime.strptime(tanggal, "%Y-%m-%d")
    minggu = lambda bulan, ke: dt.datetime(t.year, bulan, 1) + dt.timedelta(days=(6 - dt.datetime(t.year, bulan, 1).weekday()) % 7 + 7 * (ke - 1))
    geser = 4 if minggu(3, 2) <= t < minggu(11, 1) else 5              # waktu musim panas Amerika
    return int((t.replace(hour=jam, minute=menit, tzinfo=dt.timezone.utc) + dt.timedelta(hours=geser)).timestamp() * 1000)


DAFTAR = sorted([(_utc_ms(x, 14, 0), "keputusan The Fed") for x in FED] + [(_utc_ms(x, 8, 30), "CPI Amerika") for x in CPI])
WAKTU = [t for t, _ in DAFTAR]
JAM = 3_600_000


def dekat(waktu):
    """Untuk backtest: apakah waktu ini 1 jam sebelum/sesudah Fed atau CPI?"""
    i = bisect.bisect_left(WAKTU, waktu - P.AGENDA_JAM * JAM)
    return i < len(WAKTU) and WAKTU[i] <= waktu + P.AGENDA_JAM * JAM


def gabung(kalender):
    """Jadwal tetap di atas + kalender online [{judul, ts}]. Kejadian yang sama tidak ditulis dua kali."""
    out = [{"judul": n, "ts": t} for t, n in DAFTAR]
    for x in kalender:
        if not any(abs(x["ts"] - y["ts"]) < 6 * JAM and x["judul"] == y["judul"] for y in out):
            out.append(x)
    return sorted(out, key=lambda x: x["ts"])


def menahan(daftar, waktu):
    """Agenda yang membuat sinyal ditahan saat ini, atau None."""
    return next((x for x in daftar if abs(x["ts"] - waktu) <= P.AGENDA_JAM * JAM), None)


def berikutnya(daftar, dari, sampai):
    return next((x for x in daftar if dari < x["ts"] <= sampai), None)
