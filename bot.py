import html
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup

# ==================== AYARLAR ====================
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("CHAT_ID", "").strip()

# tender.yml faylı bu faylları yadda saxlayır — adlarını dəyişməyin!
SEEN_FILE = "sent.json"
LAST_UPDATE_FILE = "last_update_id.txt"
SUBSCRIBERS_FILE = "subscribers.json"

# Bakı vaxtı (UTC+4). Sistemdə tzdata olmasa belə problemsiz işləyir.
BAKU_TZ = timezone(timedelta(hours=4))
NOW_BAKU = datetime.now(BAKU_TZ)

# Avtomatik yoxlama aralığı (--daemon rejimində: 3600 saniyə = 1 saat)
AUTO_INTERVAL_SECONDS = 3600

# True olarsa, yalnız son tarixi (deadline) tapılan və vaxtı keçməyən tenderlər göndərilir.
# False etsəniz, son tarixi səhifədə yazılmayan, lakin son 3 gündə dərc edilmiş elanlar da gələr.
REQUIRE_DEADLINE = True
NO_DEADLINE_MAX_AGE_DAYS = 3

# True olarsa, yalnız aşağıdakı KEYWORDS siyahısına uyğun tenderlər göndərilir.
# False etsəniz, bütün sahələr üzrə aktiv tenderlər gələr.
FILTER_BY_KEYWORDS = True

# Bir işəsalmada maksimum göndəriləcək bildiriş sayı (Telegram limitinə düşməmək üçün)
MAX_SEND_PER_RUN = 15

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "az,ru;q=0.8,en;q=0.7",
}

# Sahənizə uyğun söz kökləri (kiçik hərflə)
KEYWORDS = [
    # Təmir-tikinti, inert materiallar və layihələndirmə
    "təmir", "tikinti", "tikil", "inşaat", "bərpa", "fasad", "dam örtü",
    "beton", "armatur", "metal konstruksiya", "qaynaq", "boya", "izolyasiya",
    "asfalt", "quraşdır", "söküntü", "layihələndir", "layihə-smeta", "smeta",
    "abadlıq", "abadlaşdır", "rekonstruksiya", "inert", "çınqıl", "şebel",
    "sement", "kanalizasiya", "su təchizat", "suvarma", "yol təmir", "yol çək",
    "pəncərə", "stend", "mühəndis", "mənzil",
    # Təchizat, avadanlıq və İT
    "təchizat", "avadanlıq", "material", "ehtiyat hissə", "boru", "nasos",
    "klapan", "generator", "kabel", "elektrik", "işıqlandır", "kondisioner",
    "ventilyasiya", "lift", "mebel", "dəftərxana", "təsərrüfat", "kompüter",
    "server", "printer", "şəbəkə", "kamera", "günəş", "scada", "filtrasiya",
    "yanğınsöndür",
    # Neft-qaz və sənaye
    "neft", "qaz təchizat", "qaz kəmər", "qaz xətt", "qaz tikinti",
    "təbii qaz", "qazanxana", "qazlaşdır", "kəmər", "buruq", "socar",
    # Rus dilində
    "ремонт", "строител", "снабжени", "оборудован", "трубопровод", "нефт",
    "утеплен", "кондиционер", "монтаж", "реконструкц", "благоустройств",
    "инженер", "окон", "кабел", "насос", "вентиляц", "мебел", "проект",
    # İngilis dilində
    "construction", "repair", "renovation", "rehabilitation", "civil works",
    "supply", "procurement", "equipment", "pipeline", "drilling", "offshore",
    "maintenance", "irrigation", "canal", "pump", "hvac", "insulation",
    "solar", "road", "bridge", "building", "infrastructure", "water",
    "secap", "energy", "cable", "window", "framework agreement",
]

# Xəbər, qalib, ləğv və qeyri-tender başlıqları üçün filtr
EXCLUDE_PATTERNS = [
    r"tenderin\s+qalibi",
    r"qalib\s+şirkət",
    r"qalib\s+müəyyən",
    r"tender\s+nəticəsi",
    r"nəticələri?\s+açıqlan",
    r"müsabiqənin\s+nəticə",
    r"ləğv\s+olund",
    r"ləğv\s+etd",
    r"ləğv\s+edild",
    r"ləğvə\s+getd",
    r"sifariş\s+verild",
    r"\bödədi\b",
    r"\bxərcləndi\b",
    r"\bxərcləyəcək\b",
    r"qalib\b",
    r"sifariş\s+veril",
    r"tender\s+nətic",
    r"\budulub\b",
    r"kimlər\s+udur",
    r"tenderlərini\s+udur",
    r"tenderləri\s+udur",
    r"\buddu\b",
    r"qənaət\s+edilib",
    r"memorandum",
    r"hesablama\s+palatası",
    r"icazə\s+vermədi",
    r"araşdırma\s+açıqlan",
    r"üzrə\s+yeni\s+əməkdaşlıq",
    r"ümumi\s+yığınca",
    r"səhmdarlarının",
    r"\banipay\b",
    r"\bvakansiya\b",
    r"iş\s+qrafiki",
    r"bayram\s+gün",
    r"\bcredit\b|\bkredit\b|\bistiqraz\b",
    r"\bbitib\b",
    r"müddəti\s+bitmiş",
    r"tender\s+has\s+closed",
    r"the\s+tender\s+has\s+ended",
    r"\bclosed\b",
    r"\bawarded\b",
    r"\bcancell?ed\b",
    r"победител",
    r"итоги\s+тендер",
    r"отменен",
    r"завершен",
    r"siyahı\b|siyahi\b",
    r"statistika",
    r"qaydaları?\s+dəyiş",
    r"standart\s+tender\s+sənəd",
    r"elektron\s+satınalma\s+keçirilib",
    r"detallar\s*$",
]

# Müsbət tender elanı əlamətləri (xüsusən fed.az və vtb.az üçün)
POSITIVE_ANNOUNCE_PATTERNS = [
    r"tender\s+elan",
    r"açıq\s+tender",
    r"tender\s+keçir",
    r"kotirovka\s+sorğu",
    r"təkliflər?\s+sorğu",
    r"satınalma\s+prosedur",
    r"satın\s+alınması\s+üzrə\s+tender",
    r"müsabiqə\s+elan",
    r"təkliflərin\s+son\s+təqdim",
    r"müraciət\s+üçün\s+son\s+müddət",
    r"tender\s+təklifi\s+üçün\s+dəvət",
    r"о\s+проведении\s+конкурса|тендер",
    r"\b(rfb|rfp|rfq|itb|gpn|tender|solicitation|eoi|pre-solicitation)\b",
]

# Ay adları -> ay nömrəsi
MONTH_MAP = {
    # Azərbaycan
    "yanvar": 1, "yan": 1,
    "fevral": 2, "fev": 2,
    "mart": 3, "mar": 3,
    "aprel": 4, "apr": 4,
    "may": 5,
    "iyun": 6, "iyn": 6,
    "iyul": 7, "iyl": 7,
    "avqust": 8, "avq": 8,
    "sentyabr": 9, "sent": 9, "sen": 9,
    "oktyabr": 10, "okt": 10,
    "noyabr": 11, "noy": 11,
    "dekabr": 12, "dek": 12,
    # İngilis
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3,
    "april": 4, "apr": 4, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
    # Rus
    "январ": 1, "феврал": 2, "март": 3, "апрел": 4, "мая": 5, "май": 5,
    "июн": 6, "июл": 7, "август": 8, "сентябр": 9, "октябр": 10,
    "ноябр": 11, "декабр": 12,
}

MONTH_REGEX = (
    r"(yanvar\w*|fevral\w*|mart\w*|aprel\w*|may\w*|iyun\w*|iyul\w*|avqust\w*|"
    r"sentyabr\w*|oktyabr\w*|noyabr\w*|dekabr\w*|"
    r"january|jan|february|feb|march|mar|april|apr|june|jun|july|jul|"
    r"august|aug|september|sept|sep|october|oct|november|nov|december|dec|"
    r"январ\w*|феврал\w*|март\w*|апрел\w*|мая|май|июн\w*|июл\w*|август\w*|"
    r"сентябр\w*|октябр\w*|ноябр\w*|декабр\w*|"
    r"yan|fev|iyn|iyl|avq|sent|sen|okt|noy|dek)"
)


def get_now_baku() -> datetime:
    return datetime.now(BAKU_TZ)


def az_lower(text: str) -> str:
    """Azərbaycan hərfləri üçün düzgün kiçik hərfə çevirmə (İ -> i, U+0307 təmizlənir)."""
    return (text or "").replace("İ", "i").lower().replace("\u0307", "")


def month_to_num(raw: str):
    w = az_lower(raw).strip(".")
    if w in MONTH_MAP:
        return MONTH_MAP[w]
    for prefix, num in MONTH_MAP.items():
        if len(prefix) >= 3 and w.startswith(prefix):
            return num
    return None


def safe_datetime(year, month, day, hour=23, minute=59, second=59):
    try:
        return datetime(int(year), int(month), int(day), int(hour), int(minute), int(second), tzinfo=BAKU_TZ)
    except ValueError:
        return None


def parse_time_part(text: str):
    m = re.search(r"(?:saat\s*|at\s*|[T\s])([01]?\d|2[0-3]):([0-5]\d)", text, re.I)
    if m:
        return int(m.group(1)), int(m.group(2)), 0, True
    return 23, 59, 59, False


def parse_any_date(text: str):
    """Mətndən ilk etibarlı tarixi (və varsa saatı) Bakı vaxtı ilə qaytarır."""
    if not text:
        return None, False
    t = text.strip()

    # 1. ISO: 2026-12-31 or 2026-12-31T18:00:00
    m = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})(?:[T\s](\d{2}):(\d{2}))?", t)
    if m:
        if m.group(4) is not None:
            dt = safe_datetime(m.group(1), m.group(2), m.group(3), m.group(4), m.group(5), 0)
            return dt, bool(dt)
        dt = safe_datetime(m.group(1), m.group(2), m.group(3))
        return dt, False

    # 2. DD.MM.YYYY or DD/MM/YYYY
    m = re.search(r"\b(\d{1,2})[./](\d{1,2})[./](20\d{2})\b", t)
    if m:
        after = t[m.end():m.end() + 40]
        h, mi, s, has_t = parse_time_part(after)
        dt = safe_datetime(m.group(3), m.group(2), m.group(1), h, mi, s)
        return dt, has_t

    # 3. Azərbaycan üslubu: "2026-cı il noyabrın 26-sı saat 14:00-dəkdir"
    m = re.search(
        rf"\b(20\d{{2}})\s*-?\s*(?:ci|cı|cu|cü)?\s*il\s+{MONTH_REGEX}\s+(\d{{1,2}})",
        t, re.I,
    )
    if m:
        mo = month_to_num(m.group(2))
        if mo:
            after = t[m.end():m.end() + 40]
            h, mi, s, has_t = parse_time_part(after)
            dt = safe_datetime(m.group(1), mo, m.group(3), h, mi, s)
            return dt, has_t

    # 4. "16 mart 2026-cı il", "31 dekabr 2026", "15 January 2027"
    m = re.search(rf"\b(\d{{1,2}})\s+{MONTH_REGEX}\.?\s+(20\d{{2}})\b", t, re.I)
    if m:
        mo = month_to_num(m.group(2))
        if mo:
            after = t[m.end():m.end() + 40]
            h, mi, s, has_t = parse_time_part(after)
            dt = safe_datetime(m.group(3), mo, m.group(1), h, mi, s)
            return dt, has_t

    # 5. "December 31, 2026"
    m = re.search(rf"\b{MONTH_REGEX}\.?\s+(\d{{1,2}}),?\s+(20\d{{2}})\b", t, re.I)
    if m:
        mo = month_to_num(m.group(1))
        if mo:
            after = t[m.end():m.end() + 30]
            h, mi, s, has_t = parse_time_part(after)
            dt = safe_datetime(m.group(3), mo, m.group(2), h, mi, s)
            return dt, has_t

    return None, False


def extract_deadline(text: str):
    """Mətndən son tarix (deadline) ifadəsini tapıb datetime obyektinə çevirir."""
    if not text:
        return None, False

    patterns = [
        # AZ / EN / RU etiketli son tarix
        r"(?:son\s+tarix\w*|son\s+müddət\w*|bitmə\s+tarix\w*|təkliflərin\s+son\s+təqdim[^\d.\n]{0,40}|müraciət\s+üçün\s+son[^\d.\n]{0,30}|zərflərin\s+açılış[^\d.\n]{0,30}|deadline|last\s+date\s+of\s+submission|closing\s+date|submission\s+deadline|due\s+date|окончани\w+\s+приема|срок\s+подач\w+)[^\d.\n]{0,15}(?:\n\s*)?([^\n]{0,110})",
        # "09.07.2026-cı il saat 15:00-dan gec olmayaraq"
        r"(\d{1,2}[./]\d{1,2}[./]20\d{2}[^\n.]{0,40}(?:gec\s+olmayaraq|tarixinə\s+qədər|saat\s+\d{1,2}:\d{2}|dək))",
        # "16 mart 2026-cı il tarixinə qədər"
        rf"(\d{{1,2}}\s+{MONTH_REGEX}\.?\s+20\d{{2}}[^\n.]{{0,40}}(?:tarixinə\s+qədər|gec\s+olmayaraq|dək|qədər))",
        # "by 31.12.2026 23:59"
        r"\bby\s+(\d{1,2}[./]\d{1,2}[./]20\d{2}(?:\s+\d{1,2}:\d{2})?)",
        # "2026-cı il noyabrın 26-sı saat 14:00-dəkdir"
        rf"(20\d{{2}}\s*-?\s*(?:ci|cı|cu|cü)?\s*il\s+{MONTH_REGEX}\s+\d{{1,2}}[^\n.]{{0,40}}(?:dək|qədər|gec\s+olmayaraq))",
    ]
    best_dt, best_has_time = None, False
    norm_text = az_lower(text)
    for pat in patterns:
        for m in re.finditer(pat, norm_text, re.I):
            chunk = m.group(1) if m.lastindex else m.group(0)
            dt, has_t = parse_any_date(chunk)
            if dt:
                if has_t:
                    return dt, True
                if best_dt is None:
                    best_dt, best_has_time = dt, False
    return best_dt, best_has_time


def format_date(dt: datetime, has_time: bool = False) -> str:
    if not dt:
        return "Elan səhifəsində qeyd edilməyib"
    if has_time:
        return dt.strftime("%d.%m.%Y saat %H:%M")
    return dt.strftime("%d.%m.%Y")


def remaining_label(deadline_dt: datetime, now_dt: datetime = None) -> str:
    if not deadline_dt:
        return ""
    ref = now_dt or NOW_BAKU
    days = (deadline_dt.date() - ref.date()).days
    if days < 0:
        return "vaxtı bitib"
    if days == 0:
        return "bu gün bitir!"
    if days == 1:
        return "1 gün qalıb"
    return f"{days} gün qalıb"


def normalize_url(url: str) -> str:
    if not url:
        return ""
    parts = urlsplit(url.strip())
    query_pairs = [
        kv for kv in parts.query.split("&")
        if kv and not kv.lower().startswith(("utm_", "mc_", "fbclid"))
    ]
    clean_path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), clean_path, "&".join(query_pairs), ""))


def clean_ws(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def truncate(text: str, max_len: int = 380) -> str:
    t = clean_ws(text)
    if len(t) <= max_len:
        return t
    cut = t[:max_len].rsplit(" ", 1)[0]
    return cut.rstrip(",.;:-–") + "..."


def is_excluded(title: str, full_text: str = "") -> bool:
    t = az_lower(title)
    for pat in EXCLUDE_PATTERNS:
        if re.search(pat, t, re.I):
            return True
    head = az_lower((full_text or "")[:350])
    if any(marker in head for marker in ["the tender has closed", "tender has ended", "müddəti bitmiş"]):
        return True
    return False


def is_positive_announcement(title: str, body: str = "") -> bool:
    combined = az_lower(f"{title} {body[:600]}")
    return any(re.search(pat, combined, re.I) for pat in POSITIVE_ANNOUNCE_PATTERNS)


def matches_keywords(text: str) -> bool:
    if not FILTER_BY_KEYWORDS:
        return True
    low = az_lower(text)
    return any(kw in low for kw in KEYWORDS)


def extract_contact(text: str) -> str:
    if not text:
        return ""
    parts = []
    emails = re.findall(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", text)
    if emails:
        uniq = list(dict.fromkeys(emails))[:2]
        parts.append(", ".join(uniq))
    phones = re.findall(r"(?:\+994|\(?0(?:12|50|51|55|70|77|99|10)\)?)\s*[\s\-]*(?:\d[\s\-]*){7,9}", text)
    cleaned_phones = []
    for p in phones:
        cp = re.sub(r"\s+", " ", p).strip(" ,.;:-")
        if len(re.sub(r"\D", "", cp)) >= 9 and cp not in cleaned_phones:
            cleaned_phones.append(cp)
    if cleaned_phones:
        parts.append(", ".join(cleaned_phones[:2]))
    return " | ".join(parts)


def extract_budget(text: str) -> str:
    if not text:
        return ""
    patterns = [
        r"(?:ümumi\s+ehtimal\s+olunan\s+qiymət\w*|ehtimal\s+olunan\s+qiymət\w*|büdcə\w*)\s*(?:isə|:|-|–)?\s*((?:\d[\d\s.,]*(?:milyon|mln|min)?\s*){1,3}(?:manat|azn|usd|eur|avro|\$))",
        r"(?:financing|grant\s+financing|budget|value)\s+(?:of\s+)?((?:US\$|\$|EUR\s*|€)\s*[\d.,]+\s*(?:million|billion|thousand)?)",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.I)
        if m:
            return clean_ws(m.group(1))
    return ""


def extract_fee(text: str) -> str:
    if not text:
        return ""
    parts = []
    m1 = re.search(r"iştirak\s+haqqı\s*[:\-–]?\s*([\d\s.,]+\s*(?:manat|azn))", text, re.I)
    if m1:
        parts.append(f"iştirak haqqı: {clean_ws(m1.group(1))}")
    m2 = re.search(r"istifadə\s+haqqı\s*(?:isə)?\s*[:\-–]?\s*([\d\s.,]+\s*(?:manat|azn))", text, re.I)
    if m2:
        parts.append(f"istifadə haqqı: {clean_ws(m2.group(1))}")
    return ", ".join(parts)


def fetch_html(url: str, timeout: int = 20):
    resp = requests.get(url, headers=HEADERS, timeout=timeout)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"
    return resp.text


def strip_noise_tags(soup: BeautifulSoup):
    for tag in soup.select("script, style, noscript, iframe, nav, footer, header, aside, form"):
        tag.decompose()


# ==================== YADDAŞ (sent.json, last_update_id.txt, subscribers.json) ====================
def load_seen() -> set:
    p = Path(SEEN_FILE)
    if not p.exists():
        return set()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return {normalize_url(str(x)) if str(x).startswith("http") else str(x) for x in data}
        if isinstance(data, dict):
            keys = data.get("sent", data.keys()) if isinstance(data.get("sent"), list) else data.keys()
            return {normalize_url(str(x)) if str(x).startswith("http") else str(x) for x in keys}
    except Exception as exc:
        print(f"[sent.json] oxuma xətası: {exc}")
    return set()


def save_seen(seen: set):
    items = sorted(seen)[-3000:]
    Path(SEEN_FILE).write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def load_last_update_id() -> int:
    p = Path(LAST_UPDATE_FILE)
    if p.exists():
        try:
            return int(p.read_text(encoding="utf-8").strip())
        except Exception:
            return 0
    return 0


def save_last_update_id(update_id: int):
    Path(LAST_UPDATE_FILE).write_text(str(update_id), encoding="utf-8")


def load_subscribers() -> set:
    subs = set()
    if CHAT_ID:
        subs.add(str(CHAT_ID).strip())
    p = Path(SUBSCRIBERS_FILE)
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, list):
                subs.update(str(x).strip() for x in data if str(x).strip())
        except Exception as exc:
            print(f"[subscribers.json] oxuma xətası: {exc}")
    return subs


def save_subscribers(subs: set):
    Path(SUBSCRIBERS_FILE).write_text(
        json.dumps(sorted(subs), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


# ==================== PARSERLƏR ====================
def make_tender(
    *,
    key: str,
    source: str,
    title: str,
    url: str,
    buyer: str = "",
    summary: str = "",
    publish_dt: datetime = None,
    publish_has_time: bool = False,
    deadline_dt: datetime = None,
    deadline_has_time: bool = False,
    budget: str = "",
    fee: str = "",
    contact: str = "",
    location: str = "",
    code: str = "",
):
    return {
        "key": key,
        "source": source,
        "title": clean_ws(title),
        "url": url,
        "buyer": clean_ws(buyer),
        "summary": truncate(summary, 380),
        "publish_dt": publish_dt,
        "publish_has_time": publish_has_time,
        "deadline_dt": deadline_dt,
        "deadline_has_time": deadline_has_time,
        "budget": clean_ws(budget),
        "fee": clean_ws(fee),
        "contact": clean_ws(contact),
        "location": clean_ws(location),
        "code": clean_ws(code),
    }


def _cut_after_markers(text: str, markers: list) -> str:
    low = az_lower(text)
    cut_pos = len(text)
    for mk in markers:
        idx = low.find(mk.lower())
        if idx != -1 and idx < cut_pos:
            cut_pos = idx
    return text[:cut_pos].strip()


def parse_azerweb(seen: set) -> list:
    base = "https://azerweb.az/tenderler"
    found = []
    try:
        soup = BeautifulSoup(fetch_html(base), "html.parser")
    except Exception as exc:
        print(f"[azerweb.az] səhifə açılmadı: {exc}")
        return found

    candidates = []
    links_seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not re.match(r"^(/az/|/)?announcements/\d+/?$", href) and not re.match(
            r"^https?://azerweb\.az/announcements/\d+/?$", href
        ):
            continue
        full_url = normalize_url(urljoin("https://azerweb.az", href))
        if full_url in links_seen or full_url in seen:
            continue
        card_text = clean_ws(a.get_text(" ", strip=True))
        parent_text = clean_ws(a.parent.get_text(" ", strip=True)) if a.parent else card_text
        if "bitib" in az_lower(card_text) or "bitib" in az_lower(parent_text):
            continue
        prev_h = a.find_previous(["h2", "h3"])
        if prev_h and any(w in az_lower(prev_h.get_text(" ")) for w in ["son tender", "bitmiş", "closed", "past"]):
            continue
        links_seen.add(full_url)
        candidates.append((full_url, card_text))

    for url, fallback_title in candidates[:20]:
        try:
            dsoup = BeautifulSoup(fetch_html(url), "html.parser")
            strip_noise_tags(dsoup)
            h1 = dsoup.find("h1")
            title = clean_ws(h1.get_text(" ")) if h1 else fallback_title
            body_text = dsoup.get_text("\n", strip=True)
            body_text = _cut_after_markers(body_text, ["digər elanlar", "azərbaycanda vakansiyalar", "şirkət profili"])
            body_text = re.sub(r"bütün\s+\d+\s+elan.*", "", body_text, flags=re.I | re.S).strip()

            if is_excluded(title, body_text):
                continue

            deadline_dt, deadline_has_time = extract_deadline(body_text)
            if not deadline_dt and "son tarix" in az_lower(body_text):
                m = re.search(r"son\s+tarix\s*:?\s*([^\n]+)", body_text, re.I)
                if m:
                    deadline_dt, deadline_has_time = parse_any_date(m.group(1))

            pub_dt = None
            m_pub = re.search(r"\b(\d{1,2}\.\d{1,2}\.20\d{2})\b", body_text)
            if m_pub:
                cand_pub, _ = parse_any_date(m_pub.group(1))
                if cand_pub and (not deadline_dt or cand_pub <= deadline_dt):
                    pub_dt = cand_pub

            buyer = ""
            m_org = re.search(r"Əlavələr[^\n]*\n+([^\n]{3,120})\n+(?:\1\n+)?\d+\s+elan", body_text)
            if m_org:
                buyer = m_org.group(1)
            if not buyer:
                m_org2 = re.search(r"([^\n]{3,120})\n+\d+\s+elan", body_text)
                if m_org2:
                    buyer = m_org2.group(1)

            summary = body_text
            if "Təsvir" in body_text:
                summary = body_text.split("Təsvir", 1)[1]
            elif "Description" in body_text:
                summary = body_text.split("Description", 1)[1]
            summary = _cut_after_markers(summary, ["Əlavələr", "Attachments", "Paylaş", "Şirkət profili"])

            found.append(make_tender(
                key=url,
                source="AZERWEB.AZ",
                title=title,
                url=url,
                buyer=buyer,
                summary=summary,
                publish_dt=pub_dt,
                deadline_dt=deadline_dt,
                deadline_has_time=deadline_has_time,
                contact=extract_contact(body_text),
            ))
            time.sleep(0.3)
        except Exception as exc:
            print(f"[azerweb.az] detal xətası ({url}): {exc}")

    print(f"[azerweb.az] yoxlanıldı: {len(candidates)}, tapıldı: {len(found)}")
    return found


def parse_tourism_gov(seen: set) -> list:
    url = "https://tourism.gov.az/page/tenders"
    found = []
    try:
        soup = BeautifulSoup(fetch_html(url), "html.parser")
    except Exception as exc:
        print(f"[tourism.gov.az] səhifə açılmadı: {exc}")
        return found

    rows = soup.select("table tr")
    for tr in rows:
        cols = [clean_ws(td.get_text(" ")) for td in tr.find_all(["td", "th"])]
        if len(cols) < 3:
            continue
        title, start_str, end_str = cols[0], cols[1], cols[2]
        if "tenderin adı" in az_lower(title):
            continue
        pub_dt, _ = parse_any_date(start_str)
        deadline_dt, deadline_has_time = parse_any_date(end_str)
        a = tr.find("a", href=True)
        item_url = normalize_url(urljoin(url, a["href"])) if a else url
        key = item_url if item_url != url else f"tourism|{title[:90]}|{start_str}|{end_str}"
        if key in seen:
            continue
        found.append(make_tender(
            key=key,
            source="tourism.gov.az (DTA)",
            title=title,
            url=item_url,
            buyer="Azərbaycan Respublikasının Dövlət Turizm Agentliyi",
            summary=f"Dövlət Turizm Agentliyinin rəsmi tender elanı. Başlama: {start_str}, Bitmə: {end_str}.",
            publish_dt=pub_dt,
            deadline_dt=deadline_dt,
            deadline_has_time=deadline_has_time,
            contact="info@tourism.gov.az | +994 12 505 87 04",
        ))
    print(f"[tourism.gov.az] cədvəl sətri: {len(rows)}, yeni namizəd: {len(found)}")
    return found


def parse_isdb(seen: set) -> list:
    base = "https://www.isdb.org/project-procurement/taxonomy/term/5"
    found = []
    try:
        soup = BeautifulSoup(fetch_html(base), "html.parser")
    except Exception as exc:
        print(f"[isdb.org] səhifə açılmadı: {exc}")
        return found

    candidates = []
    links_seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if "/project-procurement/tenders/" not in href:
            continue
        full_url = normalize_url(urljoin("https://www.isdb.org", href))
        if full_url in links_seen or full_url in seen:
            continue
        parent_txt = clean_ws(a.parent.parent.get_text(" ")) if (a.parent and a.parent.parent) else ""
        if re.search(r"\bclosed\b", parent_txt, re.I):
            continue
        links_seen.add(full_url)
        candidates.append((full_url, clean_ws(a.get_text(" "))))

    for url, fallback_title in candidates[:15]:
        try:
            dsoup = BeautifulSoup(fetch_html(url), "html.parser")
            strip_noise_tags(dsoup)
            h1 = dsoup.find("h1")
            title = clean_ws(h1.get_text(" ")) if h1 else fallback_title
            text = dsoup.get_text("\n", strip=True)
            if re.search(r"\nClosed\n|\bStatus:\s*Closed\b", text, re.I):
                continue

            pub_dt = None
            m_iss = re.search(r"Issue\s+Date\s*\n+\s*([^\n]+)", text, re.I)
            if m_iss:
                pub_dt, _ = parse_any_date(m_iss.group(1))

            deadline_dt, deadline_has_time = None, False
            m_dl = re.search(r"Last\s+date\s+of\s+submission\s*\n+\s*([^\n]+)", text, re.I)
            if m_dl:
                deadline_dt, deadline_has_time = parse_any_date(m_dl.group(1))
            if not deadline_dt:
                deadline_dt, deadline_has_time = extract_deadline(text)

            m_code = re.search(r"Project\s+code\s*\n+\s*([^\n]+)", text, re.I)
            code = m_code.group(1) if m_code else ""
            m_email = re.search(r"Email\s*\n+\s*([^\n]+)", text, re.I)
            contact = m_email.group(1) if m_email else extract_contact(text)
            m_type = re.search(r"Tender\s+Type\s*\n+\s*([^\n]+)", text, re.I)
            t_type = m_type.group(1) if m_type else ""

            summary = text
            for marker in ["GENERAL PROCUREMENT NOTICE", "SPECIFIC PROCUREMENT NOTICE", "Component 1", "Documents"]:
                if marker in text:
                    summary = text.split(marker, 1)[1]
                    break
            if t_type:
                summary = f"Növ: {t_type}. {summary}"

            found.append(make_tender(
                key=url,
                source="IsDB (Azərbaycan)",
                title=title,
                url=url,
                buyer="İslam İnkişaf Bankı (IsDB) layihəsi",
                summary=summary,
                publish_dt=pub_dt,
                deadline_dt=deadline_dt,
                deadline_has_time=deadline_has_time,
                budget=extract_budget(text),
                contact=contact,
                code=code,
            ))
            time.sleep(0.3)
        except Exception as exc:
            print(f"[isdb.org] detal xətası ({url}): {exc}")

    print(f"[isdb.org] yoxlanıldı: {len(candidates)}, tapıldı: {len(found)}")
    return found


def parse_asco(seen: set) -> list:
    base = "https://asco.az/az/pages/9/62"
    found = []
    try:
        soup = BeautifulSoup(fetch_html(base), "html.parser")
    except Exception as exc:
        print(f"[asco.az] səhifə açılmadı: {exc}")
        return found

    candidates = []
    links_seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if "/pages/9/62/news/" not in href:
            continue
        full_url = normalize_url(urljoin("https://asco.az", href))
        if full_url in links_seen or full_url in seen:
            continue
        links_seen.add(full_url)
        candidates.append((full_url, clean_ws(a.get_text(" "))))

    for url, fallback_title in candidates[:15]:
        try:
            dsoup = BeautifulSoup(fetch_html(url), "html.parser")
            strip_noise_tags(dsoup)
            h1 = dsoup.find(["h1", "h2"])
            title = clean_ws(h1.get_text(" ")) if h1 else fallback_title
            main_el = dsoup.select_one("main, article, .news-detail, .content, .page-content") or dsoup
            text = main_el.get_text("\n", strip=True)
            text = _cut_after_markers(text, ["Bizi izləyin", "YÜKLƏ", "Follow Us"])

            if is_excluded(title, text):
                continue

            pub_dt, pub_has_time = None, False
            m_pub = re.search(r"\b(\d{2}\.\d{2}\.20\d{2})\s+(\d{2}:\d{2})\b", text)
            if m_pub:
                pub_dt, pub_has_time = parse_any_date(f"{m_pub.group(1)} {m_pub.group(2)}")

            deadline_dt, deadline_has_time = extract_deadline(text)

            m_code = re.search(r"\b([A-Z]{2}\d{2,4}/20\d{2})\b", title + " " + text)
            code = m_code.group(1) if m_code else ""

            found.append(make_tender(
                key=url,
                source="ASCO.az",
                title=title,
                url=url,
                buyer='ASCO ("Azərbaycan Xəzər Dəniz Gəmiçiliyi" QSC)',
                summary=text.replace(title, "", 1),
                publish_dt=pub_dt,
                publish_has_time=pub_has_time,
                deadline_dt=deadline_dt,
                deadline_has_time=deadline_has_time,
                contact=extract_contact(text),
                code=code,
            ))
            time.sleep(0.3)
        except Exception as exc:
            print(f"[asco.az] detal xətası ({url}): {exc}")

    print(f"[asco.az] yoxlanıldı: {len(candidates)}, tapıldı: {len(found)}")
    return found


def parse_vtb(seen: set) -> list:
    base = "https://vtb.az/about-bank/information-centre/elanlar/"
    found = []
    try:
        soup = BeautifulSoup(fetch_html(base), "html.parser")
    except Exception as exc:
        print(f"[vtb.az] səhifə açılmadı: {exc}")
        return found

    candidates = []
    links_seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        full_url = normalize_url(urljoin("https://vtb.az", href))
        if "/about-bank/information-centre/elanlar/" not in full_url or full_url == normalize_url(base):
            continue
        if full_url in links_seen or full_url in seen:
            continue
        title = clean_ws(a.get_text(" "))
        if len(title) < 15:
            continue
        if is_excluded(title) or not is_positive_announcement(title):
            continue
        links_seen.add(full_url)
        candidates.append((full_url, title))

    for url, fallback_title in candidates[:15]:
        try:
            dsoup = BeautifulSoup(fetch_html(url), "html.parser")
            strip_noise_tags(dsoup)
            h1 = dsoup.find("h1")
            title = clean_ws(h1.get_text(" ")) if h1 else fallback_title
            main_el = dsoup.select_one("main, article, .detail-text, .content, .news-content") or dsoup
            text = main_el.get_text("\n", strip=True)
            if title and title in text:
                text = text.split(title, 1)[1]
            text = _cut_after_markers(text, ["Digər xəbərlər", "Qaynar xətt", "Still interested", "Bütün hüquqlar"])

            if is_excluded(title, text):
                continue

            pub_dt, _ = parse_any_date(text[:100])
            deadline_dt, deadline_has_time = extract_deadline(text)

            found.append(make_tender(
                key=url,
                source="VTB Bank (Azərbaycan)",
                title=title,
                url=url,
                buyer="Bank VTB (Azərbaycan) ASC",
                summary=text,
                publish_dt=pub_dt,
                deadline_dt=deadline_dt,
                deadline_has_time=deadline_has_time,
                contact=extract_contact(text),
            ))
            time.sleep(0.3)
        except Exception as exc:
            print(f"[vtb.az] detal xətası ({url}): {exc}")

    print(f"[vtb.az] yoxlanıldı: {len(candidates)}, tapıldı: {len(found)}")
    return found


def parse_fed_az(seen: set) -> list:
    base = "https://fed.az/az/tenderler"
    found = []
    try:
        soup = BeautifulSoup(fetch_html(base), "html.parser")
    except Exception as exc:
        print(f"[fed.az] səhifə açılmadı: {exc}")
        return found

    candidates = []
    links_seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        full_url = normalize_url(urljoin("https://fed.az", href))
        if not re.search(r"/az/tenderler/[a-z0-9\-]+-\d+$", full_url, re.I):
            continue
        if full_url in links_seen or full_url in seen:
            continue
        title = clean_ws(a.get_text(" "))
        if len(title) < 20:
            continue
        if is_excluded(title) or not is_positive_announcement(title):
            continue
        links_seen.add(full_url)
        candidates.append((full_url, title))

    for url, fallback_title in candidates[:15]:
        try:
            dsoup = BeautifulSoup(fetch_html(url), "html.parser")
            strip_noise_tags(dsoup)
            h1 = dsoup.find("h1")
            title = clean_ws(h1.get_text(" ")) if h1 else fallback_title
            article = dsoup.select_one("article, .news-text, .article-content, .single-news, main") or dsoup
            text = article.get_text("\n", strip=True)
            if title and title in text:
                text = text.split(title, 1)[1]
            text = _cut_after_markers(text, ["Digər xəbərlər", "XƏBƏR LENTİ", "Paylaş", "Bütün xəbərlər"])

            if is_excluded(title, text) or not is_positive_announcement(title, text):
                continue

            pub_dt, pub_has_time = None, False
            m_pub = re.search(r"(\d{1,2}:\d{2})\s+(\d{1,2}\s+" + MONTH_REGEX + r"\.?\s+20\d{2})", text[:180], re.I)
            if m_pub:
                pub_dt, pub_has_time = parse_any_date(f"{m_pub.group(2)} {m_pub.group(1)}")
            if not pub_dt:
                m_pub2 = re.search(r"([^\n.]{0,35})\s+tarixində\s+dərc\s+edilib", text, re.I)
                if m_pub2:
                    pub_dt, _ = parse_any_date(m_pub2.group(1))
            if not pub_dt:
                pub_dt, _ = parse_any_date(text[:140])

            deadline_dt, deadline_has_time = extract_deadline(text)

            buyer = ""
            for line in text.split("\n")[:12]:
                ln = clean_ws(line)
                if ("elan edir" in az_lower(ln) or "elan edib" in az_lower(ln)) and 10 < len(ln) < 180:
                    buyer = re.sub(r"\s*(?:açıq\s+)?tender(?:lər)?\s+elan\s+edi[rb].*$", "", ln, flags=re.I).strip(" .")
                    break

            summary = ""
            m_subj = re.search(r"(tenderin\s+predmeti[^.\n]+\.|tender\s+çərçivəsində[^.\n]+\.)", text, re.I)
            if m_subj:
                summary = m_subj.group(1)
            else:
                paras = [
                    clean_ws(p) for p in text.split("\n")
                    if len(clean_ws(p)) > 45 and "FED.az" not in p[:20] and "VÖEN" not in p[:25]
                ]
                summary = " ".join(paras[:2])

            found.append(make_tender(
                key=url,
                source="FED.az",
                title=title,
                url=url,
                buyer=buyer,
                summary=summary,
                publish_dt=pub_dt,
                publish_has_time=pub_has_time,
                deadline_dt=deadline_dt,
                deadline_has_time=deadline_has_time,
                budget=extract_budget(text),
                fee=extract_fee(text),
                contact=extract_contact(text),
            ))
            time.sleep(0.3)
        except Exception as exc:
            print(f"[fed.az] detal xətası ({url}): {exc}")

    print(f"[fed.az] yoxlanıldı: {len(candidates)}, tapıldı: {len(found)}")
    return found


def parse_etender_api(seen: set) -> list:
    """Rəsmi etender.gov.az API — xarici IP-dən bloklanarsa sakitcə keçir."""
    url = "https://etender.gov.az/api/events?EventType=2&PageSize=30&PageNumber=1&EventStatus=1"
    found = []
    try:
        resp = requests.get(url, headers={**HEADERS, "Accept": "application/json"}, timeout=12)
        if resp.status_code != 200:
            print(f"[etender.gov.az] HTTP {resp.status_code} (keçildi)")
            return found
        data = resp.json()
        items = data if isinstance(data, list) else (data.get("items") or data.get("data") or [])
    except Exception as exc:
        print(f"[etender.gov.az] əlçatan deyil ({type(exc).__name__}), keçildi")
        return found

    for it in items:
        if not isinstance(it, dict):
            continue
        eid = it.get("eventId") or it.get("id")
        if not eid:
            continue
        item_url = f"https://etender.gov.az/main/competition/detail/{eid}"
        if item_url in seen:
            continue
        title = clean_ws(str(it.get("eventName") or it.get("name") or ""))
        buyer = clean_ws(str(it.get("buyerOrganizationName") or ""))
        end_raw = str(it.get("endDate") or "")
        pub_raw = str(it.get("publishDate") or "")
        deadline_dt, deadline_has_time = parse_any_date(end_raw)
        pub_dt, pub_has_time = parse_any_date(pub_raw)
        price = it.get("estimatedPrice")
        budget = f"{price:,.2f} AZN".replace(",", " ") if isinstance(price, (int, float)) and price > 0 else ""

        found.append(make_tender(
            key=item_url,
            source="etender.gov.az (Rəsmi)",
            title=title,
            url=item_url,
            buyer=buyer,
            summary=f"Dövlət satınalmaları portalında aktiv elan: {title}",
            publish_dt=pub_dt,
            publish_has_time=pub_has_time,
            deadline_dt=deadline_dt,
            deadline_has_time=deadline_has_time,
            budget=budget,
            code=str(it.get("privateRfxId") or ""),
        ))

    print(f"[etender.gov.az] yeni namizəd: {len(found)}")
    return found


# ==================== FİLTR VƏ GÖNDƏRİŞ ====================
def filter_valid_tenders(items: list, seen: set) -> list:
    valid = []
    stats = {"seen": 0, "expired": 0, "no_deadline": 0, "kw": 0, "old_no_dl": 0}
    dedup = set()

    for t in items:
        key = t["key"]
        if key in seen or key in dedup:
            stats["seen"] += 1
            continue

        # 1. Bitmə tarixi yoxlanışı (Bakı vaxtı ilə)
        dl = t["deadline_dt"]
        if dl is not None:
            if dl < NOW_BAKU:
                stats["expired"] += 1
                continue
        else:
            if REQUIRE_DEADLINE:
                stats["no_deadline"] += 1
                continue
            pub = t["publish_dt"]
            if not pub or (NOW_BAKU - pub).days > NO_DEADLINE_MAX_AGE_DAYS:
                stats["old_no_dl"] += 1
                continue

        # 2. Açar söz filtri
        searchable = f"{t['title']} {t['buyer']} {t['summary']}"
        if not matches_keywords(searchable):
            stats["kw"] += 1
            continue

        dedup.add(key)
        valid.append(t)

    # Ən yaxın bitmə tarixinə görə sırala (təcili olanlar birinci!)
    far_future = datetime(2099, 12, 31, tzinfo=BAKU_TZ)
    valid.sort(key=lambda x: x["deadline_dt"] or far_future)
    print(f"[FİLTR] Keçən: {len(valid)} | Çıxarılan -> {stats}")
    return valid


def format_message(t: dict) -> str:
    esc = html.escape
    lines = [
        "📢 <b>YENİ AKTİV TENDER</b>",
        "",
        f"📌 <b>{esc(t['title'])}</b>",
    ]
    if t["buyer"]:
        lines.append(f"🏢 <b>Qurum:</b> {esc(t['buyer'])}")
    if t["code"]:
        lines.append(f"🔢 <b>Kod:</b> {esc(t['code'])}")
    if t["summary"]:
        lines.append(f"📝 <b>Məlumat:</b> {esc(t['summary'])}")
    if t["budget"]:
        lines.append(f"💰 <b>Ehtimal olunan məbləğ:</b> {esc(t['budget'])}")
    if t["fee"]:
        lines.append(f"🎟 <b>Ödəniş:</b> {esc(t['fee'])}")
    if t["publish_dt"]:
        lines.append(f"📅 <b>Elan tarixi:</b> {format_date(t['publish_dt'], t['publish_has_time'])}")
    if t["deadline_dt"]:
        rem = remaining_label(t["deadline_dt"])
        lines.append(
            f"⏰ <b>Son tarix:</b> <b>{format_date(t['deadline_dt'], t['deadline_has_time'])}</b> ({rem})"
        )
    else:
        lines.append("⏰ <b>Son tarix:</b> Elan səhifəsində qeyd edilməyib (linkdə yoxlayın)")
    if t["contact"]:
        lines.append(f"📞 <b>Əlaqə:</b> {esc(t['contact'])}")

    lines.append(f"🌐 <b>Mənbə:</b> {esc(t['source'])}")
    lines.append(f'🔗 <a href="{esc(t["url"], quote=True)}">Ətraflı bax / müraciət et</a>')

    msg = "\n".join(lines)
    if len(msg) > 4000:
        msg = msg[:3950] + "\n..."
    return msg


def send_telegram_to(chat_id: str, text: str) -> bool:
    if not BOT_TOKEN or not chat_id:
        print("[TELEGRAM] BOT_TOKEN və ya chat_id yoxdur — önizləmə:")
        print(text)
        print("-" * 40)
        return False

    api_url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": str(chat_id),
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    for _ in range(2):
        try:
            r = requests.post(api_url, json=payload, timeout=20)
            if r.status_code == 200 and r.json().get("ok"):
                return True
            if r.status_code == 429:
                wait = int(r.json().get("parameters", {}).get("retry_after", 5))
                print(f"[TELEGRAM] 429 limit, {wait} san gözlənilir...")
                time.sleep(wait + 1)
                continue
            if r.status_code in (400, 403):
                print(f"[TELEGRAM] {chat_id} üçün göndərilmədi ({r.status_code})")
                return False
            print(f"[TELEGRAM] xəta {r.status_code}: {r.text[:250]}")
            return False
        except Exception as exc:
            print(f"[TELEGRAM] sorğu xətası: {exc}")
            time.sleep(2)
    return False


def broadcast_telegram(text: str, chat_ids: set) -> int:
    sent_ok = 0
    for cid in sorted(chat_ids):
        if send_telegram_to(cid, text):
            sent_ok += 1
            time.sleep(0.15)
    return sent_ok


# ==================== ABUNƏÇİLƏR, /start VƏ İŞƏSALMA ====================
def sync_subscribers_and_starts(timeout: int = 0) -> list:
    """Yeni istifadəçiləri subscribers.json-a yazır; /start yazan chat_id-ləri qaytarır."""
    subscribers = load_subscribers()
    start_chats = []

    if not BOT_TOKEN:
        return start_chats

    offset = load_last_update_id()
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates"
    params = {"offset": offset + 1, "timeout": timeout}
    try:
        r = requests.get(url, params=params, timeout=timeout + 15)
        if r.status_code != 200:
            return start_chats
        data = r.json()
        if not data.get("ok"):
            return start_chats

        max_id = offset
        new_users = set()

        for upd in data.get("result", []):
            uid = upd.get("update_id", 0)
            if uid > max_id:
                max_id = uid

            msg = upd.get("message") or upd.get("my_chat_member", {}).get("chat") or {}
            chat = msg.get("chat") if "chat" in msg else msg
            chat_id = str((chat or {}).get("id", "")).strip()
            if not chat_id:
                continue

            if chat_id not in subscribers:
                new_users.add(chat_id)
                subscribers.add(chat_id)

            text = ((upd.get("message") or {}).get("text") or "").strip().lower()
            if text.startswith("/start"):
                start_chats.append(chat_id)

        if max_id > offset:
            save_last_update_id(max_id)
        save_subscribers(subscribers)

        for cid in sorted(set(start_chats)):
            send_telegram_to(
                cid,
                "👋 <b>/start qəbul edildi!</b> Abunəliyiniz aktivdir, aktiv tenderlər axtarılır...",
            )

        for cid in sorted(new_users - set(start_chats)):
            send_telegram_to(
                cid,
                "✅ Qeydiyyata alındınız! Yeni aktiv tender bildirişləri sizə də göndəriləcək.",
            )
    except Exception as exc:
        print(f"[getUpdates] xəta: {exc}")

    return list(dict.fromkeys(start_chats))


def run_scan(triggered_by_start: bool = False, start_targets: list = None):
    global NOW_BAKU
    NOW_BAKU = get_now_baku()
    print(f"=== Tender Bot başladı | Bakı vaxtı: {NOW_BAKU.strftime('%d.%m.%Y %H:%M')} | start={triggered_by_start} ===")

    subscribers = load_subscribers()
    print(f"Abunəçi sayı ({SUBSCRIBERS_FILE}): {len(subscribers)}")

    seen = load_seen()
    print(f"Yaddaşda olan elan sayı ({SEEN_FILE}): {len(seen)}")

    all_items = []
    for fn in (
        parse_etender_api,
        parse_azerweb,
        parse_tourism_gov,
        parse_isdb,
        parse_asco,
        parse_vtb,
        parse_fed_az,
    ):
        try:
            all_items.extend(fn(seen))
        except Exception as exc:
            print(f"[{fn.__name__}] ümumi xəta: {exc}")

    valid = filter_valid_tenders(all_items, seen)
    to_send = valid[:MAX_SEND_PER_RUN]

    sent_count = 0
    for tender in to_send:
        msg = format_message(tender)
        ok_count = broadcast_telegram(msg, subscribers)
        if ok_count > 0:
            seen.add(tender["key"])
            sent_count += 1
            time.sleep(0.6)

    save_seen(seen)

    if triggered_by_start and sent_count == 0:
        targets = set(start_targets) if start_targets else subscribers
        broadcast_telegram(
            f"✅ Axtarış bitdi ({NOW_BAKU.strftime('%d.%m.%Y %H:%M')}).\n"
            f"Hazırda yeni aktiv tender tapılmadı.",
            targets,
        )

    print(f"=== Bitdi | Yeni göndərildi: {sent_count} / uyğun: {len(valid)} ===")


def run_daemon():
    """24/7 rejim: hər /start yazanda dərhal, həm də hər 1 saatdan bir avtomatik axtarır."""
    print("🤖 Bot 24/7 rejimdə başladı (/start + hər saatdan bir avtomatik axtarış)")
    last_auto_run = 0.0

    while True:
        now_ts = time.time()
        start_chats = sync_subscribers_and_starts(timeout=15)
        if start_chats:
            run_scan(triggered_by_start=True, start_targets=start_chats)
            last_auto_run = time.time()
        elif now_ts - last_auto_run >= AUTO_INTERVAL_SECONDS:
            run_scan(triggered_by_start=False)
            last_auto_run = time.time()

        time.sleep(1)


def main():
    if "--daemon" in sys.argv:
        run_daemon()
    else:
        # GitHub Actions (cron: '0 * * * *') üçün bir dəfəlik yoxlama
        start_chats = sync_subscribers_and_starts(timeout=0)
        run_scan(triggered_by_start=bool(start_chats), start_targets=start_chats)


if __name__ == "__main__":
    main()
