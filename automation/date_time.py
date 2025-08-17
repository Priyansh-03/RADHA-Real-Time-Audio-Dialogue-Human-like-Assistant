# automation/date_time.py
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Tuple
from livekit.agents import function_tool

# -------- helpers (date-only DST rules; fast & offline) --------
def _first_sunday(year: int, month: int) -> datetime:
    d = datetime(year, month, 1)
    add = (6 - d.weekday()) % 7  # Sunday=6
    return d + timedelta(days=add)

def _second_sunday(year: int, month: int) -> datetime:
    return _first_sunday(year, month) + timedelta(days=7)

def _last_day(year: int, month: int) -> datetime:
    if month == 12:
        return datetime(year, 12, 31)
    return datetime(year, month + 1, 1) - timedelta(days=1)

def _last_sunday(year: int, month: int) -> datetime:
    d = _last_day(year, month)
    return d - timedelta(days=(d.weekday() - 6) % 7)

def _is_between(date_utc: datetime, start_utc: datetime, end_utc: datetime) -> bool:
    d = date_utc.date()
    return start_utc.date() <= d < end_utc.date()

# DST windows (approx, date-based; good enough for “what’s the time now”)
def _eu_dst_active(now_utc: datetime) -> bool:
    y = now_utc.year
    start = _last_sunday(y, 3).replace(hour=1, tzinfo=timezone.utc)   # 01:00 UTC
    end   = _last_sunday(y, 10).replace(hour=1, tzinfo=timezone.utc)
    return _is_between(now_utc, start, end)

def _us_dst_active(now_utc: datetime) -> bool:
    y = now_utc.year
    start = _second_sunday(y, 3).replace(tzinfo=timezone.utc)         # ignore exact local hour
    end   = _first_sunday(y, 11).replace(tzinfo=timezone.utc)
    return _is_between(now_utc, start, end)

def _au_east_dst_active(now_utc: datetime) -> bool:
    y = now_utc.year
    start = _first_sunday(y, 10).replace(tzinfo=timezone.utc)
    end_n = _first_sunday(y + 1, 4).replace(tzinfo=timezone.utc)
    d = now_utc.date()
    return d >= start.date() or d < end_n.date()  # spans new year

# -------- place -> region key (expanded) --------
_PLACES: Dict[str, str] = {
    # UK (UTC / UTC+1)
    "uk": "uk", "united kingdom": "uk", "england": "uk", "scotland": "uk", "wales": "uk", "london": "uk",
    "manchester": "uk", "birmingham": "uk", "leeds": "uk",

    # India (+5:30, no DST)
    "india": "india", "delhi": "india", "new delhi": "india", "mumbai": "india", "kolkata": "india",
    "bengaluru": "india", "bangalore": "india", "chennai": "india", "hyderabad": "india", "pune": "india",

    # US zones (no per-state exceptions, basic DST)
    "new york": "us_e", "nyc": "us_e", "washington": "us_e", "miami": "us_e", "boston": "us_e", "philadelphia": "us_e",
    "toronto": "us_e", "montreal": "us_e",
    "chicago": "us_c", "dallas": "us_c", "houston": "us_c", "mexico city": "us_c",
    "los angeles": "us_p", "la": "us_p", "san francisco": "us_p", "sf": "us_p", "seattle": "us_p", "vancouver": "us_p",

    # Central Europe (CET/CEST)
    "paris": "eu_cet", "berlin": "eu_cet", "madrid": "eu_cet", "rome": "eu_cet",
    "amsterdam": "eu_cet", "vienna": "eu_cet", "prague": "eu_cet", "warsaw": "eu_cet", "zurich": "eu_cet",

    # Eastern Europe / EET (EET/EEST)
    "athens": "eu_eet", "helsinki": "eu_eet", "sofia": "eu_eet", "bucharest": "eu_eet", "kyiv": "eu_eet",

    # Middle East (fixed unless noted)
    "dubai": "dubai", "abu dhabi": "dubai", "muscat": "oman", "doha": "qa", "riyadh": "sa", "kuwait": "kw", "manama": "bh",
    "istanbul": "tr",  # Turkey UTC+3 fixed (no DST)

    # China (UTC+8, no DST) — country + major cities
    "china": "cn", "prc": "cn",
    "beijing": "cn", "shanghai": "cn", "shenzhen": "cn", "guangzhou": "cn", "chengdu": "cn", "chongqing": "cn",
    "wuhan": "cn", "tianjin": "cn", "hangzhou": "cn", "suzhou": "cn", "nanjing": "cn", "xian": "cn", "xi'an": "cn",
    "qingdao": "cn", "shenyang": "cn", "harbin": "cn", "xiamen": "cn",
    "shanghai/beijing": "cn",

    # East / SE Asia
    "singapore": "sg", "hong kong": "hk", "taipei": "tw",
    "tokyo": "jp", "osaka": "jp", "seoul": "kr",
    "kuala lumpur": "my", "manila": "ph",
    "bangkok": "th", "hanoi": "vn", "ho chi minh": "vn", "saigon": "vn",
    "jakarta": "id_wib", "bali": "id_wita", "denpasar": "id_wita", "makassar": "id_wita",

    # South Asia
    "pakistan": "pk", "karachi": "pk", "lahore": "pk", "islamabad": "pk",
    "bangladesh": "bd", "dhaka": "bd",
    "nepal": "np", "kathmandu": "np",
    "sri lanka": "lk", "colombo": "lk",
    "myanmar": "mm", "yangon": "mm",

    # Australia East (simple DST)
    "sydney": "au_e", "melbourne": "au_e", "canberra": "au_e", "brisbane": "au_e",  # (Qld no DST, but we keep simple)

    # Africa (fixed simple)
    "nairobi": "ke", "addis ababa": "et", "cairo": "eg", "johannesburg": "za",

    # Russia (fixed simple)
    "moscow": "ru_msk",

    # South America (fixed simple)
    "sao paulo": "br_sp", "buenos aires": "ar_ba", "santiago": "cl_scl",
}

# -------- region -> (offset, label) from UTC *now* --------
def _offset_for_region(region: str, now_utc: datetime) -> Optional[Tuple[timedelta, str]]:
    # UK
    if region == "uk":
        return (timedelta(hours=1), "BST") if _eu_dst_active(now_utc) else (timedelta(hours=0), "GMT")

    # EU CET / EET
    if region == "eu_cet":
        return (timedelta(hours=2), "CEST") if _eu_dst_active(now_utc) else (timedelta(hours=1), "CET")
    if region == "eu_eet":
        return (timedelta(hours=3), "EEST") if _eu_dst_active(now_utc) else (timedelta(hours=2), "EET")

    # US (basic DST)
    if region == "us_e":
        return (timedelta(hours=-4), "EDT") if _us_dst_active(now_utc) else (timedelta(hours=-5), "EST")
    if region == "us_c":
        return (timedelta(hours=-5), "CDT") if _us_dst_active(now_utc) else (timedelta(hours=-6), "CST")
    if region == "us_p":
        return (timedelta(hours=-7), "PDT") if _us_dst_active(now_utc) else (timedelta(hours=-8), "PST")

    # Australia East
    if region == "au_e":
        return (timedelta(hours=11), "AEDT") if _au_east_dst_active(now_utc) else (timedelta(hours=10), "AEST")

    # Fixed offsets
    if region == "india": return (timedelta(hours=5, minutes=30), "IST")
    if region == "dubai": return (timedelta(hours=4), "GST")
    if region == "oman":  return (timedelta(hours=4), "GST")
    if region == "qa":    return (timedelta(hours=3), "AST")
    if region == "sa":    return (timedelta(hours=3), "AST")
    if region == "kw":    return (timedelta(hours=3), "AST")
    if region == "bh":    return (timedelta(hours=3), "AST")
    if region == "tr":    return (timedelta(hours=3), "TRT")

    if region == "cn":    return (timedelta(hours=8), "CST")  # China Standard
    if region == "sg":    return (timedelta(hours=8), "SGT")
    if region == "hk":    return (timedelta(hours=8), "HKT")
    if region == "tw":    return (timedelta(hours=8), "CST")
    if region == "jp":    return (timedelta(hours=9), "JST")
    if region == "kr":    return (timedelta(hours=9), "KST")
    if region == "my":    return (timedelta(hours=8), "MYT")
    if region == "ph":    return (timedelta(hours=8), "PST")  # Philippine Standard
    if region == "th":    return (timedelta(hours=7), "ICT")
    if region == "vn":    return (timedelta(hours=7), "ICT")
    if region == "id_wib":  return (timedelta(hours=7), "WIB")   # Jakarta
    if region == "id_wita": return (timedelta(hours=8), "WITA")  # Bali/Denpasar/Makassar

    if region == "pk":    return (timedelta(hours=5), "PKT")
    if region == "bd":    return (timedelta(hours=6), "BST")
    if region == "np":    return (timedelta(hours=5, minutes=45), "NPT")
    if region == "lk":    return (timedelta(hours=5, minutes=30), "SLST")
    if region == "mm":    return (timedelta(hours=6, minutes=30), "MMT")

    if region == "ke":    return (timedelta(hours=3), "EAT")
    if region == "et":    return (timedelta(hours=3), "EAT")
    if region == "eg":    return (timedelta(hours=2), "EET")
    if region == "za":    return (timedelta(hours=2), "SAST")

    if region == "ru_msk": return (timedelta(hours=3), "MSK")

    if region == "br_sp":  return (timedelta(hours=-3), "BRT")
    if region == "ar_ba":  return (timedelta(hours=-3), "ART")
    if region == "cl_scl": return (timedelta(hours=-4), "CLT")  # simple, no seasonal shift

    return None

def _fmt12(dt: datetime) -> str:
    return dt.strftime("%I:%M %p")

def _resolve_region(place: str) -> Optional[str]:
    return _PLACES.get(place.strip().lower())

def _parse_gmt_like(text: str) -> Optional[float]:
    """
    Optional: accept 'GMT+5:30', 'UTC-4', '+0530', '5.5' etc.
    Returns hours offset (float) or None.
    """
    if not text: return None
    s = text.strip().lower().replace("gmt", "").replace("utc", "").replace(" ", "")
    try:
        return float(s)
    except ValueError:
        pass
    if ":" in s:
        try:
            sign = -1.0 if s.startswith("-") else 1.0
            s2 = s.lstrip("+-")
            h_str, m_str = s2.split(":", 1)
            h, m = int(h_str), int(m_str)
            return sign * (abs(h) + abs(m) / 60.0)
        except Exception:
            return None
    if (s.startswith(("+", "-")) and s[1:].isdigit() and len(s) in (3, 5)):
        sign = -1.0 if s.startswith("-") else 1.0
        d = s[1:]
        if len(d) == 3: h, m = int(d[0]), int(d[1:])
        else:           h, m = int(d[:2]), int(d[2:4])
        return sign * (h + m / 60.0)
    return None
# ----------- date tools -----------
def _fmt_date(dt: datetime) -> str:
    # Example: "Sunday, 17 Aug 2025"
    return dt.strftime("%A, %d %b %Y")

@function_tool
async def local_date() -> str:
    """
    Current system local date (day, dd Mon yyyy) with timezone label.
    Example: "Sunday, 17 Aug 2025 IST"
    """
    now_local = datetime.now().astimezone()
    return f"{_fmt_date(now_local)} {now_local.tzname() or 'Local'}"

@function_tool
async def date_in_place_from_local(place: str) -> str:
    """
    Today's date for a given place using the same offline region mapping you use for time.
    Accepts names like 'UK', 'London', 'New York', 'China' or raw GMT offsets like 'GMT+5:30'.
    Example: "Sunday, 17 Aug 2025 BST"
    """
    place = (place or "").strip()
    if not place:
        return "Give a place or GMT offset, e.g., 'UK', 'London', 'New York', 'China', 'GMT+5:30'."

    now_utc = datetime.now(timezone.utc)

    # 1) Named place
    region = _resolve_region(place)
    if region:
        off = _offset_for_region(region, now_utc)
        if not off:
            return "Unsupported place for offline conversion."
        delta, label = off
        target = now_utc + delta
        return f"{_fmt_date(target)} {label}"

    # 2) Raw GMT/UTC offset
    hours = _parse_gmt_like(place)
    if hours is None:
        return "Unknown place/offset. Try 'China', 'Beijing', 'London', 'New York', 'Tokyo', or 'GMT+5:30'."
    target = now_utc + timedelta(hours=hours)
    sign = "+" if hours >= 0 else "-"
    h = int(abs(hours)); m = int(round((abs(hours)-h) * 60))
    label = f"GMT{sign}{h:02d}:{m:02d}"
    return f"{_fmt_date(target)} {label}"
# ------------------ time TOOLS ------------------
@function_tool
async def local_time_12h() -> str:
    """Current system local time (12-hour)."""
    now_local = datetime.now().astimezone()
    return f"{_fmt12(now_local)} {now_local.tzname() or 'Local'}"

@function_tool
async def time_in_place_from_local_12h(place: str) -> str:
    """
    Convert *current* time to a place using simple offsets + basic DST for UK/EU/US/AU East.
    No network, no tz database. Also accepts raw GMT offsets like 'GMT+5:30'.
    """
    if not place or not place.strip():
        return "Give a place or GMT offset, e.g., 'UK', 'London', 'New York', 'China', 'GMT+5:30'."

    now_utc = datetime.now(timezone.utc)

    # 1) Named place
    region = _resolve_region(place)
    if region:
        off = _offset_for_region(region, now_utc)
        if not off:
            return "Unsupported place for offline conversion."
        delta, label = off
        target = now_utc + delta
        return f"{_fmt12(target)} {label}"

    # 2) Raw GMT/UTC offset (no DST)
    hours = _parse_gmt_like(place)
    if hours is None:
        return "Unknown place/offset. Try 'China', 'Beijing', 'London', 'New York', 'Tokyo', or 'GMT+5:30'."
    target = now_utc + timedelta(hours=hours)
    sign = "+" if hours >= 0 else "-"
    h = int(abs(hours)); m = int(round((abs(hours)-h) * 60))
    label = f"GMT{sign}{h:02d}:{m:02d}"
    return f"{_fmt12(target)} {label}"
