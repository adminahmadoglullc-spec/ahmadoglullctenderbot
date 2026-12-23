from __future__ import annotations

import hashlib
import html
import json
import os
import re
import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

# Telegram dəyişənləri (öz kodunda başqa ad işlədirsənsə, dəyiş)
BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]

SEEN_FILE = "sent.json"
TIMEOUT = 20
MAX_SEND_PER_SITE = 5  # İlk işəsalmada köhnə elanlarla Telegram-ı doldurmamaq üçün

# İlk testdə False saxla ki, hansı saytdan neçə elan oxunduğunu və gəldiyini görəsən.
# Təsdiqlədikdən sonra True edib yalnız aşağıdakı açar sözlərə uyğun tenderləri al.
FILTER_BY_KEYWORDS = False

KEYWORDS = [
    "təmir", "tikinti", "inşaat", "inert", "çınqıl", "qum", "beton", "asfalt",
    "layihə", "smeta", "bərpa", "abadlaşdırma", "fasad", "dam", "qazıntı",
    "kanal", "suvarma", "boru", "boya", "metal", "generator", "avadanlıq",
    "quraşdırıl", "təchizat", "dizayn", "mebel", "alət", "tikinti mal",
    "construction", "repair", "renovation", "design", "irrigation", "canal",
    "civil", "roof", "wall", "floor", "insulation", "framework", "equipment",
    "material", "building", "ремонт", "утеплени", "кондиционер",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "az,en-US;q=0.9,en;q=0.8",
}


def fetch_html(url: str) -> BeautifulSoup:
    resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"
    return BeautifulSoup(resp.text, "html.parser")


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def make_id(prefix: str, value: str) -> str:
    return f"{prefix}:{hashlib.md5(value.encode('utf-8')).hexdigest()[:14]}"


def matches_keywords(text: str) -> bool:
    if not FILTER_BY_KEYWORDS:
        return True
    low = text.lower()
    return any(kw in low for kw in KEYWORDS)


def scrape_fed() -> list[dict]:
    # Özündə artıq stabil işləyən scrape_fed varsa, onu saxla.
    base = "https://fed.az/az/tenderler"
    soup = fetch_html(base)
    items, seen_urls = [], set()
    for a in soup.find_all("a", href=True):
        url = urljoin(base, a["href"].split("#")[0].split("?")[0])
        if (
            "/az/tenderler/" in url
            and url.rstrip("/") != base.rstrip("/")
            and "/page" not in url.lower()
        ):
            title = clean(a.get_text(" ", strip=True))
            if len(title) < 15 or url in seen_urls:
                continue
            seen_urls.add(url)
            items.append({"id": make_id("fed", url), "source": "FED.az", "title": title[:220], "url": url})
    return items


def scrape_azerweb() -> list[dict]:
    base = "https://azerweb.az/tenderler"
    soup = fetch_html(base)
    items, seen_urls = [], set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if re.search(r"/announcements/\d+/?$", href):
            url = urljoin(base, href)
            title = clean(a.get_text(" ", strip=True))
            if len(title) < 12 or url in seen_urls:
                continue
            parent_text = clean(a.parent.get_text(" ", strip=True)) if a.parent else ""
            if "bitib" in parent_text.lower() and "son tarix" not in parent_text.lower():
                continue
            seen_urls.add(url)
            items.append({"id": make_id("azerweb", url), "source": "AZERWEB.az", "title": title[:220], "url": url})
    return items


def scrape_asco() -> list[dict]:
    base = "https://asco.az/az/pages/9/62"
    soup = fetch_html(base)
    items, seen_urls = [], set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if re.search(r"/pages/9/62/news/\d+", href):
            url = urljoin(base, href.split("?")[0])
            container = a.find_parent(["li", "div", "article", "tr"])
            title = clean(a.get_text(" ", strip=True))
            if (len(title) < 15 or title.lower().startswith("ətraflı")) and container:
                title = clean(container.get_text(" ", strip=True).replace("Ətraflı oxu...", ""))
            if len(title) < 15 or url in seen_urls:
                continue
            seen_urls.add(url)
            items.append({"id": make_id("asco", url), "source": "ASCO", "title": title[:220], "url": url})
    return items


def scrape_vtb() -> list[dict]:
    base = "https://vtb.az/about-bank/information-centre/elanlar/"
    soup = fetch_html(base)
    items, seen_urls = [], set()
    skip_words = ("ümumi yığınca", "anipay", "məzuniyyət")
    keep_words = ("tender", "satınalma", "təmir", "tikinti", "dizayn", "mebel", "brendinq", "lisenziya", "avadanlıq")
    for a in soup.find_all("a", href=True):
        url = urljoin(base, a["href"].split("#")[0].split("?")[0])
        if "/information-centre/elanlar/" in url and url.rstrip("/") != base.rstrip("/"):
            title = clean(a.get_text(" ", strip=True))
            low = title.lower()
            if len(title) < 15 or url in seen_urls:
                continue
            if any(w in low for w in skip_words) and "tender" not in low:
                continue
            if not any(w in low for w in keep_words):
                continue
            seen_urls.add(url)
            items.append({"id": make_id("vtb", url), "source": "Bank VTB", "title": title[:220], "url": url})
    return items


def scrape_abb() -> list[dict]:
    base = "https://abb-bank.az/haqqimizda/satinalmalar/musabiqelerin-elani"
    soup = fetch_html(base)
    items, seen_urls = [], set()
    for a in soup.find_all("a", href=True):
        url = urljoin(base, a["href"].split("#")[0].split("?")[0])
        if "/satinalmalar/musabiqelerin-elani/" in url and url.rstrip("/") != base.rstrip("/"):
            title = clean(a.get_text(" ", strip=True))
            if len(title) < 12 or url in seen_urls:
                continue
            seen_urls.add(url)
            items.append({"id": make_id("abb", url), "source": "ABB", "title": title[:220], "url": url})
    return items


def scrape_azergold() -> list[dict]:
    base = "https://satinalmalar.azergold.az/"
    soup = fetch_html(base)
    items, seen_urls = [], set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "/procurements/details/" in href:
            url = urljoin(base, href.split("#")[0].split("?")[0])
            title = clean(a.get_text(" ", strip=True))
            if len(title) < 12 or url in seen_urls:
                continue
            seen_urls.add(url)
            items.append({"id": make_id("azergold", url), "source": "AzerGold", "title": title[:220], "url": url})
    return items


def scrape_tourism() -> list[dict]:
    base = "https://tourism.gov.az/page/tenders"
    soup = fetch_html(base)
    items, seen_keys = [], set()
    for tr in soup.select("table tr"):
        cols = [clean(td.get_text(" ", strip=True)) for td in tr.find_all(["td", "th"])]
        if len(cols) < 3 or cols[0].lower().startswith("tenderin adı"):
            continue
        title, start_date, end_date = cols[0], cols[1], cols[2]
        if len(title) < 12:
            continue
        key = make_id("dta", f"{title}|{start_date}")
        if key in seen_keys:
            continue
        seen_keys.add(key)
        a = tr.find("a", href=True)
        url = urljoin(base, a["href"]) if a else base
        items.append({
            "id": key,
            "source": "DTA (Turizm)",
            "title": f"{title[:190]} (Bitmə: {end_date})",
            "url": url,
        })
    return items


def scrape_isdb() -> list[dict]:
    base = "https://www.isdb.org/project-procurement/taxonomy/term/5"
    soup = fetch_html(base)
    items, seen_urls = [], set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "/project-procurement/tenders/" in href:
            url = urljoin(base, href.split("#")[0].split("?")[0])
            row = a.find_parent(["tr", "div", "article", "li"])
            row_text = clean(row.get_text(" ", strip=True)).lower() if row else ""
            if "closed" in row_text and "active" not in row_text:
                continue
            title = clean(a.get_text(" ", strip=True))
            if len(title) < 12 or url in seen_urls:
                continue
            seen_urls.add(url)
            items.append({"id": make_id("isdb", url), "source": "IsDB", "title": title[:220], "url": url})
    return items


SCRAPERS = [
    ("FED.az", scrape_fed),
    ("AZERWEB.az", scrape_azerweb),
    ("ASCO", scrape_asco),
    ("Bank VTB", scrape_vtb),
    ("ABB", scrape_abb),
    ("AzerGold", scrape_azergold),
    ("DTA (Turizm)", scrape_tourism),
    ("IsDB", scrape_isdb),
]


def load_seen() -> set[str]:
    if not os.path.exists(SEEN_FILE):
        return set()
    try:
        with open(SEEN_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    except (json.JSONDecodeError, OSError):
        return set()


def save_seen(seen: set[str]) -> None:
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(seen), f, ensure_ascii=False, indent=2)


def send_telegram(item: dict) -> None:
    text = (
        f"📢 <b>Yeni tender | {html.escape(item['source'])}</b>\n\n"
        f"{html.escape(item['title'])}\n\n"
        f"🔗 {html.escape(item['url'])}"
    )
    resp = requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        json={
            "chat_id": CHAT_ID,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        },
        timeout=TIMEOUT,
    )
    resp.raise_for_status()


def main() -> None:
    seen = load_seen()
    total_sent = 0

    for name, fn in SCRAPERS:
        try:
            items = fn()
            print(f"[{name}] {len(items)} elan oxundu")
        except Exception as exc:
            print(f"[{name}] XƏTA: {exc}")
            continue

        new_items = [it for it in items if it["id"] not in seen]
        matched = [it for it in new_items if matches_keywords(it["title"])]

        for it in matched[:MAX_SEND_PER_SITE]:
            try:
                send_telegram(it)
                total_sent += 1
                time.sleep(1)
            except Exception as exc:
                print(f"[{name}] Telegram göndərmə xətası: {exc}")

        for it in new_items:
            seen.add(it["id"])

    save_seen(seen)
    print(f"Tamamlandı. Göndərilən yeni bildiriş: {total_sent}")


if __name__ == "__main__":
    main()
