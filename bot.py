import html
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("CHAT_ID", "").strip()

# Sahənizə uyğun söz kökləri (kiçik hərflə)
KEYWORDS = [
    # Təmir-tikinti və montaj
    "təmir", "tikinti", "inşaat", "bərpa", "fasad", "dam örtü",
    "beton", "armatur", "metal konstruksiya", "qaynaq", "boya",
    "izolyasiya", "asfalt", "quraşdır", "söküntü", "layihələndir",
    # Təchizat, avadanlıq və mühəndislik
    "təchizat", "avadanlıq", "material", "ehtiyat hissə", "boru",
    "nasos", "klapan", "generator", "kabel", "elektrik",
    "işıqlandır", "kondisioner", "ventilyasiya", "mebel",
    "dəftərxana", "təsərrüfat", "kompüter", "server", "printer",
    # Neft-qaz və sənaye
    "neft", "qaz təchizat", "qaz kəmər", "qaz xətt", "qaz tikinti",
    "təbii qaz", "qazanxana", "kəmər", "buruq", "socar",
    # Rus və ingilis dillərində elanlar
    "ремонт", "строител", "снабжени", "оборудован", "трубопровод", "нефт",
    "construction", "repair", "supply", "procurement", "equipment",
    "pipeline", "drilling", "offshore", "maintenance",
]

# Qısa sözlər ayrı söz kimi yoxlanır (yanlış uyğunluq verməsin deyə)
EXACT_PATTERN = re.compile(r"\b(?:oil|gas|qaz|hvac|epc|mep|bp)\b")

# Xəbər/nəticə/reklam elanlarını çıxarmaq üçün
EXCLUDE_WORDS = [
    "qalib", "nəticə", "ləğv", "ödədi", "xərclədi",
    "müqavilə imzaladı", "qarantiya",
]

MAX_SEND_PER_RUN = 10
SENT_FILE = Path("sent.json")
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; TenderNotifier/1.0)"}

AZ_MAP = str.maketrans({
    "İ": "i", "I": "ı", "Ə": "ə", "Ğ": "ğ",
    "Ö": "ö", "Ş": "ş", "Ü": "ü", "Ç": "ç",
})


def norm_pair(text: str) -> tuple[str, str]:
    raw = text or ""
    az = raw.translate(AZ_MAP).lower()
    std = raw.lower().replace("i\u0307", "i")
    return az, std


def load_sent() -> list:
    if not SENT_FILE.exists():
        return []
    try:
        data = json.loads(SENT_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_sent(ids: list) -> None:
    SENT_FILE.write_text(
        json.dumps(ids[-3000:], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def send_telegram(message_html: str) -> bool:
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": message_html,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    resp = requests.post(url, json=payload, timeout=20)
    if not resp.ok:
        print(f"Telegram xətası: {resp.status_code} {resp.text}")
        return False
    return True


def is_relevant(text: str, allow_exclude: bool = False) -> bool:
    t_az, t_std = norm_pair(text)
    if allow_exclude and any(w in t_az or w in t_std for w in EXCLUDE_WORDS):
        return False
    if EXACT_PATTERN.search(t_az) or EXACT_PATTERN.search(t_std):
        return True
    return any(k in t_az or k in t_std for k in KEYWORDS)


def fetch_etender() -> list:
    url = (
        "https://etender.gov.az/api/events"
        "?EventType=2&PageSize=50&PageNumber=1&EventStatus=1"
        "&Keyword=&buyerOrganizationName=&PrivateRfxId="
        "&publishDateFrom=&publishDateTo="
    )
    items = []
    try:
        r = requests.get(url, headers=HEADERS, timeout=25)
        r.raise_for_status()
        data = r.json()
        for row in data.get("items", []):
            event_id = row.get("eventId")
            title = (row.get("eventName") or "").strip()
            org = (row.get("buyerOrganizationName") or "").strip()
            end_date = (row.get("endDate") or "")[:16].replace("T", " ")
            if not event_id or not title:
                continue
            items.append({
                "id": f"etender:{event_id}",
                "source": "etender.gov.az",
                "title": title,
                "org": org,
                "deadline": end_date,
                "link": f"https://etender.gov.az/main/competition/detail/{event_id}",
                "check_exclude": False,
            })
        print(f"etender.gov.az: {len(items)} elan oxundu")
    except Exception as e:
        print(f"etender.gov.az xətası: {e}")
    return items


def fetch_fed() -> list:
    base = "https://fed.az/az/tenderler"
    items = []
    seen = set()
    try:
        r = requests.get(base, headers=HEADERS, timeout=25)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = urljoin(base, a["href"])
            title = " ".join(a.get_text(" ", strip=True).split())
            if not re.search(r"/az/tenderler/[^/]+-\d+/?$", href):
                continue
            if len(title) < 15 or href in seen:
                continue
            seen.add(href)
            items.append({
                "id": f"fed:{href}",
                "source": "fed.az",
                "title": title,
                "org": "",
                "deadline": "",
                "link": href,
                "check_exclude": True,
            })
        print(f"fed.az: {len(items)} elan oxundu")
    except Exception as e:
        print(f"fed.az xətası: {e}")
    return items


def fetch_bbn() -> list:
    base = "https://bbn.az/category/dig%C9%99r/tender/"
    items = []
    seen = set()
    try:
        r = requests.get(base, headers=HEADERS, timeout=25)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        for h in soup.select("h2 a, h3 a"):
            href = urljoin(base, h.get("href", ""))
            title = " ".join(h.get_text(" ", strip=True).split())
            if not href.startswith("https://bbn.az/") or len(title) < 15 or href in seen:
                continue
            t_az, t_std = norm_pair(title)
            if "tender" not in t_az and "tender" not in t_std:
                continue
            seen.add(href)
            items.append({
                "id": f"bbn:{href}",
                "source": "bbn.az",
                "title": title,
                "org": "",
                "deadline": "",
                "link": href,
                "check_exclude": True,
            })
        print(f"bbn.az: {len(items)} elan oxundu")
    except Exception as e:
        print(f"bbn.az xətası: {e}")
    return items


def main() -> None:
    if not BOT_TOKEN or not CHAT_ID:
        raise SystemExit("BOT_TOKEN və ya CHAT_ID tapılmadı (GitHub Secrets yoxlayın).")

    sent_list = load_sent()
    sent_set = set(sent_list)

    all_items = fetch_etender() + fetch_fed() + fetch_bbn()
    matched_new = []

    for item in all_items:
        if item["id"] in sent_set:
            continue
        combined = f"{item['title']} {item['org']}"
        if is_relevant(combined, allow_exclude=item["check_exclude"]):
            matched_new.append(item)
        else:
            sent_list.append(item["id"])
            sent_set.add(item["id"])

    sent_count = 0
    for item in matched_new:
        if sent_count >= MAX_SEND_PER_RUN:
            break
        lines = [
            f"🔔 <b>Yeni tender ({html.escape(item['source'])})</b>",
            f"<b>Elan:</b> {html.escape(item['title'])}",
        ]
        if item["org"]:
            lines.append(f"<b>Qurum:</b> {html.escape(item['org'])}")
        if item["deadline"]:
            lines.append(f"<b>Son tarix:</b> {html.escape(item['deadline'])}")
        lines.append(f'<a href="{html.escape(item["link"])}">Elana keçid</a>')

        if send_telegram("\n".join(lines)):
            sent_list.append(item["id"])
            sent_set.add(item["id"])
            sent_count += 1
            time.sleep(0.5)

    save_sent(sent_list)
    print(f"Göndərilən yeni bildiriş sayı: {sent_count}")


if __name__ == "__main__":
    main()
