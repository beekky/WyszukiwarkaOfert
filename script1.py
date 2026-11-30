import html
import re
from datetime import datetime, timezone
from urllib.parse import quote_plus

import pandas as pd
import streamlit as st

try:
    from curl_cffi import requests as http_client
    HAS_CURL_CFFI = True
except ImportError:
    import requests as http_client
    HAS_CURL_CFFI = False

# ==========================================
# KONFIGURACJA APLIKACJI I MONETYZACJI
# ==========================================
st.set_page_config(
    page_title="SmartOLX - Inteligentny Łowca Okazji",
    page_icon="🎯",
    layout="wide",
)

# Zmień na True, gdy zbierzesz ruch i zechcesz włączyć nienachalną monetyzację
ENABLE_MONETIZATION = False
BUY_COFFEE_URL = "https://buycoffee.to/twojanazwa"
AFFILIATE_PARTNERS = {
    "auto": {
        "keywords": ["audi", "bmw", "volkswagen", "ford", "toyota", "skoda", "opel", "auto", "samochód", "vin"],
        "text": "🚗 Kupujesz używane auto? Sprawdź historię szkód i przebieg po VIN zanim pojedziesz na oględziny.",
        "btn": "Sprawdź raport VIN ↗",
        "url": "https://www.autodna.pl/",  # Podmień na swój link afiliacyjny
    },
    "tech": {
        "keywords": ["iphone", "macbook", "laptop", "ps5", "playstation", "xbox", "karta graficzna", "rtx", "monitor", "telefon", "ipad"],
        "text": "💻 Szukasz elektroniki? Porównaj ceny nowych i odnowionych sztuk z pełną gwarancją.",
        "btn": "Porównaj ceny z gwarancją ↗",
        "url": "https://www.ceneo.pl/",  # Podmień na swój link afiliacyjny (np. Ceneo/Allegro)
    },
}

HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8",
    "Origin": "https://www.olx.pl",
    "Referer": "https://www.olx.pl/",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
}

# ==========================================
# SŁOWNIKI JĘZYKA POLSKIEGO (NLP BEZ PŁATNEGO AI)
# ==========================================
CITY_STEMS = {
    "warszaw": ("Warszawa", "warszawa"),
    "krakow": ("Kraków", "krakow"),
    "kraków": ("Kraków", "krakow"),
    "wrocław": ("Wrocław", "wroclaw"),
    "wroclaw": ("Wrocław", "wroclaw"),
    "poznan": ("Poznań", "poznan"),
    "poznań": ("Poznań", "poznan"),
    "gdańsk": ("Gdańsk", "gdansk"),
    "gdansk": ("Gdańsk", "gdansk"),
    "gdyni": ("Gdynia", "gdynia"),
    "sopoc": ("Sopot", "sopot"),
    "sopot": ("Sopot", "sopot"),
    "katowic": ("Katowice", "katowice"),
    "łódź": ("Łódź", "lodz"),
    "łodz": ("Łódź", "lodz"),
    "lodz": ("Łódź", "lodz"),
    "szczecin": ("Szczecin", "szczecin"),
    "lublin": ("Lublin", "lublin"),
    "białystok": ("Białystok", "bialystok"),
    "białymstok": ("Białystok", "bialystok"),
    "białegostok": ("Białystok", "bialystok"),
    "bialystok": ("Białystok", "bialystok"),
    "bydgoszcz": ("Bydgoszcz", "bydgoszcz"),
    "toruń": ("Toruń", "torun"),
    "torun": ("Toruń", "torun"),
    "rzeszów": ("Rzeszów", "rzeszow"),
    "rzeszow": ("Rzeszów", "rzeszow"),
    "częstochow": ("Częstochowa", "czestochowa"),
    "czestochow": ("Częstochowa", "czestochowa"),
    "gliwic": ("Gliwice", "gliwice"),
    "zabrz": ("Zabrze", "zabrze"),
    "sosnowc": ("Sosnowiec", "sosnowiec"),
    "sosnowiec": ("Sosnowiec", "sosnowiec"),
    "tychach": ("Tychy", "tychy"),
    "tychy": ("Tychy", "tychy"),
    "kielc": ("Kielce", "kielce"),
    "olsztyn": ("Olsztyn", "olsztyn"),
    "opol": ("Opole", "opole"),
    "radom": ("Radom", "radom"),
    "bielsk": ("Bielsko-Biała", "bielsko-biala"),
    "rybnik": ("Rybnik", "rybnik"),
    "chorzow": ("Chorzów", "chorzow"),
    "chorzów": ("Chorzów", "chorzow"),
}

STOPWORDS = {
    "szukam", "kupię", "kupie", "chcę", "chce", "potrzebuję", "potrzebuje",
    "interesuje", "mnie", "znajdź", "znajdz", "pokaż", "pokaz", "fajnego",
    "fajny", "dobrego", "dobry", "taniego", "tani", "szybkiego", "szybki",
    "najlepiej", "okolicach", "okolice", "blisko", "około", "okolo", "koło",
    "kolo", "pod", "we", "ze", "w", "z", "na", "do", "od", "za", "po", "dla",
    "osoby", "wzrostu", "stan", "stanie", "idealnym", "idealny", "bardzo",
    "dobrym", "bdb", "używany", "używanego", "uzywanego", "sprawny", "sprawnego",
    "minimum", "min", "max", "maks", "poniżej", "ponizej", "powyżej", "powyzej",
    "zł", "zl", "pln", "cenie", "cena", "budżecie", "budzet", "proszę", "prosze",
    "oferty", "ofert", "ogłoszenia", "rzeczy", "kupna", "asfalt", "jazdy",
}

INFLECTION_MAP = {
    "roweru": "rower", "rowerów": "rower", "szosowego": "szosowy",
    "górskiego": "górski", "miejskiego": "miejski", "elektrycznego": "elektryczny",
    "gravelowego": "gravel", "trekkingowego": "trekkingowy",
    "laptopa": "laptop", "komputera": "komputer", "monitora": "monitor",
    "telefonu": "telefon", "smartfona": "smartfon", "tabletu": "tablet",
    "zegarka": "zegarek", "telewizora": "telewizor", "aparatu": "aparat",
    "obiektywu": "obiektyw", "drona": "dron", "głośnika": "głośnik",
    "ekspresu": "ekspres", "odkurzacza": "odkurzacz", "wzmacniacza": "wzmacniacz",
    "konsoli": "konsola", "pralki": "pralka", "lodówki": "lodówka",
    "zmywarki": "zmywarka", "suszarki": "suszarka", "kuchenki": "kuchenka",
    "karty": "karta", "graficznej": "graficzna", "kierownicy": "kierownica",
    "gitary": "gitara", "hulajnogi": "hulajnoga", "bieżni": "bieżnia",
    "fotela": "fotel", "biurka": "biurko", "łóżka": "łóżko", "stołu": "stół",
    "krzesła": "krzesło", "kanapy": "kanapa", "sofy": "sofa", "szafy": "szafa",
    "materaca": "materac", "wózka": "wózek",
    "samochodu": "samochód", "auta": "auto", "motocykla": "motocykl",
    "skutera": "skuter", "opon": "opony", "felg": "felgi",
    "mieszkania": "mieszkanie", "pokoju": "pokój", "działki": "działka",
    "poleasingowego": "poleasingowy", "ergonomicznego": "ergonomiczny",
    "gamingowego": "gamingowy", "bezprzewodowego": "bezprzewodowy",
    "męskiego": "męski", "damskiego": "damski", "dziecięcego": "dziecięcy",
}

JUNK_WORDS = [
    "uszkodzony", "uszkodzona", "uszkodzone", "na części", "na czesci",
    "nie włącza", "nie działa", "zbity", "zbita", "pęknięty", "pęknięta",
    "zablokowany", "icloud", "simlock", "etui", "pokrowiec", "szkło hartowane",
    "folia ochronna", "pudełko", " sam karton", "wynajem", "wypożyczalnia",
    "kupię", "zamienię", "atrapa",
]

SCAM_RULES = [
    (r"\bwhatsapp\b|\bwhatsup\b|\błotsap\b", "Przekierowanie na WhatsApp", 2),
    (r"kurier\s+podejmie|opłacam\s+kuriera|zamówię\s+kuriera", "Schemat oszustwa na kuriera", 3),
    (r"link\s+do\s+odbioru|odbierz\s+środki", "Fałszywy link do płatności", 3),
    (r"płatność\s+z\s+góry|tylko\s+przedpłata|przelew\s+z\s+góry|blik\s+na\s+telefon", "Żądanie przedpłaty poza systemem", 2),
    (r"poza\s+olx|nie\s+wysyłam\s+przez\s+olx", "Unikanie ochrony OLX", 1),
    (r"wyjeżdżam\s+za\s+granicę|pilny\s+wyjazd", "Podejrzana presja czasu", 1),
    (r"\breplika\b|\b1:1\b|\bjak\s+oryginał\b|\bklon\b", "Możliwa podróbka / replika", 2),
]

OLX_RADII = [0, 2, 5, 10, 15, 30, 50, 75, 100]


# ==========================================
# FUNKCJE POMOCNICZE I PARSOWANIE
# ==========================================
def _to_number(num_str: str, mult_str: str | None) -> int:
    clean = num_str.replace(" ", "").replace(",", ".")
    val = float(clean)
    if mult_str and mult_str.lower().startswith(("tys", "k")):
        val *= 1000
    return int(val)


def snap_radius(km: int) -> int:
    return min(OLX_RADII, key=lambda x: abs(x - km))


def parse_natural_query(raw: str) -> dict:
    text = raw.strip()
    min_price = None
    max_price = None
    city_name = ""
    city_slug = ""
    radius_km = 15
    excluded = []

    # 1. Promień w km (np. "w promieniu 20 km", "do 30 km")
    m_rad = re.search(r"\b(?:w\s+promieniu|promień|promien|do)\s*(\d{1,3})\s*km\b", text, re.I)
    if m_rad:
        radius_km = snap_radius(int(m_rad.group(1)))
        text = text[:m_rad.start()] + " " + text[m_rad.end():]

    # 2. Zakres cen (np. "od 1000 do 3000 zł" lub "1000-3000 zł")
    unit_guard = r"(?!\s*(?:cm|mm|m\b|km|gb|tb|cali|cala|lat|dni|r\.|roku|hz|w\b))"
    m_range = re.search(
        rf"\bod\s*(\d+(?:\s\d{{3}})*(?:[.,]\d+)?)\s*(tys\w*|k)?\s*(?:zł|zl|pln)?\s*(?:do|-)\s*(\d+(?:\s\d{{3}})*(?:[.,]\d+)?)\s*(tys\w*|k)?\s*(?:zł|zl|pln)?{unit_guard}",
        text,
        re.I,
    )
    if not m_range:
        m_range = re.search(
            r"\b(\d+(?:\s\d{3})*(?:[.,]\d+)?)\s*(tys\w*|k)?\s*-\s*(\d+(?:\s\d{3})*(?:[.,]\d+)?)\s*(tys\w*|k)?\s*(?:zł|zl|pln)\b",
            text,
            re.I,
        )
    if m_range:
        min_price = _to_number(m_range.group(1), m_range.group(2))
        max_price = _to_number(m_range.group(3), m_range.group(4))
        text = text[:m_range.start()] + " " + text[m_range.end():]
    else:
        m_max = re.search(
            rf"\b(?:do|max|maks|poniżej|ponizej|budżet|budzet)\s*(\d+(?:\s\d{{3}})*(?:[.,]\d+)?)\s*(tys\w*|k)?\s*(?:zł|zl|pln)?{unit_guard}",
            text,
            re.I,
        )
        if m_max:
            max_price = _to_number(m_max.group(1), m_max.group(2))
            text = text[:m_max.start()] + " " + text[m_max.end():]

        m_min = re.search(
            rf"\b(?:od|min|minimum|powyżej|powyzej)\s*(\d+(?:\s\d{{3}})*(?:[.,]\d+)?)\s*(tys\w*|k)?\s*(?:zł|zl|pln)?{unit_guard}",
            text,
            re.I,
        )
        if m_min:
            min_price = _to_number(m_min.group(1), m_min.group(2))
            text = text[:m_min.start()] + " " + text[m_min.end():]

    # 3. Wykluczenia ("bez uszkodzeń", "-uszkodzony")
    for m_ex in re.finditer(r"\bbez\s+([a-ząćęłńóśźż0-9]{3,})", text, re.I):
        excluded.append(m_ex.group(1).lower())
    text = re.sub(r"\bbez\s+[a-ząćęłńóśźż0-9]{3,}", " ", text, flags=re.I)

    for m_minus in re.finditer(r"(?:^|\s)-([a-ząćęłńóśźż0-9]{3,})\b", text, re.I):
        excluded.append(m_minus.group(1).lower())
    text = re.sub(r"(?:^|\s)-[a-ząćęłńóśźż0-9]{3,}\b", " ", text, flags=re.I)

    # 4. Usuwanie fraz wzrostu / wymiarów pobocznych (np. "175 cm wzrostu")
    text = re.sub(r"\b\d{2,3}\s*cm(?:\s*wzrostu)?\b", " ", text, flags=re.I)

    # 5. Rozpoznawanie polskich miast z odmianą przez przypadki
    if re.search(r"zielon\w+\s+gór\w+|zielon\w+\s+gor\w+", text, re.I):
        city_name, city_slug = "Zielona Góra", "zielona-gora"
        text = re.sub(r"(?:\b(?:w|we|z|blisko|koło|pod|okolicach)\s+)?zielon\w+\s+g[óo]r\w+", " ", text, flags=re.I)
    else:
        tokens_raw = text.split()
        kept_tokens = []
        for tok in tokens_raw:
            clean_tok = re.sub(r"[^\wąćęłńóśźżĄĆĘŁŃÓŚŹŻ-]", "", tok).lower()
            matched_city = False
            if not city_name and len(clean_tok) >= 4:
                for stem, (c_name, c_slug) in CITY_STEMS.items():
                    if clean_tok.startswith(stem):
                        city_name, city_slug = c_name, c_slug
                        matched_city = True
                        break
            if not matched_city:
                kept_tokens.append(tok)
        text = " ".join(kept_tokens)

    # 6. Czyszczenie słów potocznych i normalizacja fleksji
    words = re.findall(r"[a-zA-Z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻ.+/-]+", text)
    normalized = []
    for w in words:
        wl = w.lower().strip(".,-")
        if not wl or wl in STOPWORDS:
            continue
        normalized.append(INFLECTION_MAP.get(wl, wl))

    final_query = " ".join(normalized).strip()
    if not final_query:
        final_query = raw.strip()

    return {
        "query": final_query,
        "min_price": min_price,
        "max_price": max_price,
        "city_name": city_name,
        "city_slug": city_slug,
        "radius_km": radius_km if city_name else 0,
        "excluded": excluded,
    }


def _http_get(url: str, params: dict | None = None, timeout: int = 12):
    if HAS_CURL_CFFI:
        try:
            return http_client.get(
                url, params=params, headers=HEADERS, impersonate="chrome", timeout=timeout
            )
        except Exception:
            pass
    import requests as std_requests
    return std_requests.get(url, params=params, headers=HEADERS, timeout=timeout)


@st.cache_data(ttl=86400, show_spinner=False)
def resolve_city_id(city_slug: str) -> int | None:
    if not city_slug:
        return None
    try:
        resp = _http_get(f"https://www.olx.pl/{city_slug}/", timeout=8)
        if resp.status_code != 200:
            return None
        body = resp.text
        for pattern in (
            r"city_id=(\d+)",
            r'\\?"cityId\\?"\s*:\s*(\d+)',
            r'\\?"city\\?"\s*:\s*\{\s*\\?"id\\?"\s*:\s*(\d+)',
        ):
            m = re.search(pattern, body)
            if m:
                return int(m.group(1))
    except Exception:
        return None
    return None


@st.cache_data(ttl=300, show_spinner=False)
def fetch_olx_offers(
    query: str,
    min_price: int | None,
    max_price: int | None,
    city_slug: str,
    radius_km: int,
) -> tuple[list[dict], str | None]:
    api_url = "https://www.olx.pl/api/v1/offers/"
    city_id = resolve_city_id(city_slug) if city_slug else None

    base_params: dict[str, str | int] = {
        "query": query,
        "limit": 40,
    }
    if min_price:
        base_params["filter_float_price:from"] = int(min_price)
    if max_price:
        base_params["filter_float_price:to"] = int(max_price)
    if city_id:
        base_params["city_id"] = city_id
        base_params["dist"] = snap_radius(radius_km)

    raw_items: list[dict] = []
    seen_ids: set = set()

    try:
        for offset in (0, 40):
            params = {**base_params, "offset": offset}
            resp = _http_get(api_url, params=params)

            # Fallback, gdyby opcjonalny parametr filtra zwrócił błąd 400
            if resp.status_code != 200 and offset == 0:
                resp = _http_get(api_url, params={"query": query, "offset": 0, "limit": 50})
                if resp.status_code != 200:
                    return [], f"OLX tymczasowo odrzucił zapytanie (kod {resp.status_code}). Odczekaj chwilę i spróbuj ponownie."

            if resp.status_code != 200:
                break

            batch = resp.json().get("data") or []
            if not batch:
                break

            for item in batch:
                oid = item.get("id")
                if oid and oid not in seen_ids:
                    seen_ids.add(oid)
                    raw_items.append(item)

            if len(batch) < 40:
                break
    except Exception as exc:
        return [], f"Błąd połączenia z OLX: {exc}"

    return raw_items, None


def _parse_iso_days(iso_str: str) -> int | None:
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        return max(0, (now - dt).days)
    except Exception:
        return None


def process_and_score_offers(
    raw_items: list[dict],
    query: str,
    min_price: int | None,
    max_price: int | None,
    city_name: str,
    city_id_resolved: bool,
    excluded_words: list[str],
) -> tuple[list[dict], float | None]:
    query_lower = query.lower()
    user_wants_junk = any(jw in query_lower for jw in JUNK_WORDS)

    parsed_list: list[dict] = []

    for item in raw_items:
        title = (item.get("title") or "Brak tytułu").strip()
        desc_html = item.get("description") or ""
        desc_clean = re.sub(r"<[^>]+>", " ", desc_html)
        desc_clean = re.sub(r"\s+", " ", desc_clean).strip()
        full_text_lower = f"{title} {desc_clean}".lower()

        # Wykluczenia własne użytkownika
        if any(ex in full_text_lower for ex in excluded_words):
            continue

        # Wyciąganie ceny i stanu z params
        price_val: float | None = None
        price_label = "Brak ceny"
        negotiable = False
        condition = "Nie podano"

        for p in item.get("params") or []:
            key = p.get("key")
            val = p.get("value")
            if key == "price" and isinstance(val, dict):
                raw_v = val.get("value")
                curr = val.get("currency", "PLN")
                if isinstance(raw_v, (int, float)) and raw_v > 0:
                    price_val = float(raw_v) * (4.3 if curr == "EUR" else 1.0)
                price_label = val.get("label") or (f"{int(raw_v)} {curr}" if raw_v else "Zamiana / Za darmo")
                negotiable = bool(val.get("negotiable", False))
            elif key == "state" and isinstance(val, dict):
                condition = val.get("label") or "Nie podano"

        # Rygorystyczny filtr ceny po stronie Pythona (OLX czasem wpycha droższe promowane)
        if min_price and price_val is not None and price_val < min_price:
            continue
        if max_price and price_val is not None and price_val > max_price:
            continue

        # Lokalizacja
        loc = item.get("location") or {}
        c_name = (loc.get("city") or {}).get("name") or "Polska"
        r_name = (loc.get("region") or {}).get("name") or ""
        if city_name and not city_id_resolved:
            if city_name.lower()[:5] not in c_name.lower() and city_name.lower()[:5] not in r_name.lower():
                continue

        # Zdjęcie (naprawa szablonu {width}x{height} z API OLX)
        photos = item.get("photos") or []
        img_url = ""
        if photos and isinstance(photos[0], dict):
            raw_link = photos[0].get("link") or ""
            if raw_link:
                img_url = raw_link.replace("{width}", "500").replace("{height}", "360")

        url = item.get("url") or ""
        if url.startswith("/"):
            url = f"https://www.olx.pl{url}"

        # Dane sprzedawcy, przesyłki i wieku ogłoszenia
        user_obj = item.get("user") or {}
        account_days = _parse_iso_days(user_obj.get("created") or "")
        listed_days = _parse_iso_days(item.get("created_time") or "")
        refresh_days = _parse_iso_days(item.get("last_refresh_time") or "")

        olx_delivery = bool(((item.get("delivery") or {}).get("rock") or {}).get("active", False))
        is_business = bool(item.get("business", False))

        # Czy ogłoszenie to akcesorium / uszkodzony sprzęt?
        is_junk = (not user_wants_junk) and any(jw in title.lower() for jw in JUNK_WORDS)

        # Analiza Scam Check (pełny opis + wiek konta)
        risk_points = 0
        risk_reasons: list[str] = []
        for pattern, label, pts in SCAM_RULES:
            if re.search(pattern, full_text_lower, re.I):
                risk_points += pts
                risk_reasons.append(label)

        if account_days is not None and account_days < 21:
            risk_points += 2
            risk_reasons.append(f"Świeże konto sprzedawcy ({account_days} dni)")

        parsed_list.append({
            "id": item.get("id"),
            "title": title,
            "desc": desc_clean,
            "url": url,
            "img_url": img_url,
            "price_val": price_val,
            "price_label": price_label,
            "negotiable": negotiable,
            "condition": condition,
            "city": c_name,
            "region": r_name,
            "account_days": account_days,
            "listed_days": listed_days,
            "refresh_days": refresh_days,
            "olx_delivery": olx_delivery,
            "is_business": is_business,
            "is_junk": is_junk,
            "risk_points": risk_points,
            "risk_reasons": risk_reasons,
        })

    # Wyliczanie czystej mediany rynkowej z odrzuceniem anomalii (IQR) i akcesoriów
    clean_prices = [
        o["price_val"]
        for o in parsed_list
        if o["price_val"] is not None and not o["is_junk"]
    ]

    market_median: float | None = None
    if len(clean_prices) >= 3:
        s = pd.Series(clean_prices, dtype=float)
        raw_med = float(s.median())
        if len(s) >= 6:
            q1, q3 = float(s.quantile(0.25)), float(s.quantile(0.75))
            iqr = q3 - q1
            low_b = max(q1 - 1.5 * iqr, raw_med * 0.28)
            high_b = q3 + 1.5 * iqr
            trimmed = s[(s >= low_b) & (s <= high_b)]
            market_median = float(trimmed.median()) if not trimmed.empty else raw_med
        else:
            market_median = raw_med

    # Przypisanie Deal Score i korekta Scam Check o podejrzanie niską cenę
    for o in parsed_list:
        pv = o["price_val"]
        o["deal_tier"] = "neutral"
        o["deal_badge"] = "⚖️ Cena rynkowa"
        o["savings_pln"] = 0

        if o["is_junk"]:
            o["deal_tier"] = "junk"
            o["deal_badge"] = "🧩 Akcesorium / Uszkodzone"
        elif pv is not None and market_median and market_median > 0:
            ratio = pv / market_median
            diff = int(round(market_median - pv))
            pct = int(round((1.0 - ratio) * 100))

            if ratio < 0.42 and not o["olx_delivery"]:
                o["risk_points"] += 2
                o["risk_reasons"].append("Podejrzanie niska cena (<45% rynku) bez Przesyłki OLX")

            if ratio <= 0.82 and o["risk_points"] < 3:
                o["deal_tier"] = "hot"
                o["deal_badge"] = f"🔥 Super okazja (-{pct}% | ~{diff} zł taniej)"
                o["savings_pln"] = diff
            elif ratio <= 0.92 and o["risk_points"] < 3:
                o["deal_tier"] = "good"
                o["deal_badge"] = f"✅ Dobra cena (-{pct}%)"
                o["savings_pln"] = diff
            elif ratio >= 1.18:
                o["deal_tier"] = "overpriced"
                o["deal_badge"] = f"🚩 Zawyżona (+{abs(pct)}%)"

        if o["risk_points"] >= 3:
            o["trust_tier"] = "high_risk"
            o["trust_badge"] = "🚨 Wysokie ryzyko"
        elif o["risk_points"] >= 1:
            o["trust_tier"] = "warn"
            o["trust_badge"] = "⚠️ Zachowaj ostrożność"
        else:
            o["trust_tier"] = "safe"
            acc_years = (o["account_days"] // 365) if o["account_days"] else 0
            o["trust_badge"] = f"🛡️ Bezpiecznie ({acc_years}+ lat na OLX)" if acc_years >= 2 else "🛡️ Brak podejrzeń"

    return parsed_list, market_median


# ==========================================
# INTERFEJS UŻYTKOWNIKA (STREAMLIT)
# ==========================================
st.title("🎯 SmartOLX — Inteligentna Wyszukiwarka Okazji")
st.caption("Wpisz pełnym zdaniem czego szukasz. Aplikacja odfiltruje śmieci, wyliczy realną cenę rynkową i prześwietli opisy pod kątem oszustw.")

if "search_input" not in st.session_state:
    st.session_state.search_input = ""


def set_example(text: str):
    st.session_state.search_input = text


ex_cols = st.columns(3)
ex_cols[0].button(
    "🚴 Rower szosowy do 3000 zł Kraków",
    on_click=set_example,
    args=("Szukam szybkiego roweru szosowego do 3000 zł blisko Krakowa",),
    use_container_width=True,
)
ex_cols[1].button(
    "📱 iPhone 13 Pro 1500-2500 zł Warszawa",
    on_click=set_example,
    args=("iPhone 13 Pro od 1500 do 2500 zł w Warszawie bez uszkodzeń",),
    use_container_width=True,
)
ex_cols[2].button(
    "💻 Laptop ThinkPad do 2,5 tys Katowice",
    on_click=set_example,
    args=("Laptop poleasingowy ThinkPad T14 do 2,5 tys blisko Katowic",),
    use_container_width=True,
)

user_query = st.text_input(
    "Czego dzisiaj szukasz?",
    key="search_input",
    placeholder="np. Fotel ergonomiczny do 800 zł we Wrocławiu bez uszkodzeń...",
)

# Pasek boczny z szybkimi filtrami (działają w locie bez ponownego pobierania!)
with st.sidebar:
    st.header("⚙️ Filtry wyników")
    hide_junk = st.checkbox("Ukryj uszkodzone i akcesoria (etui, części)", value=True)
    only_deals = st.checkbox("Tylko okazje cenowe (🔥 / ✅)", value=False)
    hide_business = st.checkbox("Ukryj firmy / handlarzy (tylko prywatne)", value=False)
    only_delivery = st.checkbox("Tylko z Przesyłką OLX 📦", value=False)
    hide_risky = st.checkbox("Ukryj oferty wysokiego ryzyka 🚨", value=False)
    sort_mode = st.selectbox(
        "Sortowanie",
        [
            "Najbardziej opłacalne (Deal Score)",
            "Cena: od najniższej",
            "Cena: od najwyższej",
            "Najdłużej wiszące (łatwa negocjacja)",
        ],
    )

if user_query.strip():
    parsed = parse_natural_query(user_query)

    # Podgląd zinterpretowanych parametrów z możliwością szybkiej korekty promienia
    with st.expander("🧠 Zinterpretowane parametry zapytania (kliknij, aby podejrzeć lub skorygować)", expanded=False):
        c1, c2, c3, c4 = st.columns(4)
        q_override = c1.text_input("Fraza kluczowa", value=parsed["query"])
        min_override = c2.number_input("Cena min (zł)", value=parsed["min_price"] or 0, step=100)
        max_override = c3.number_input("Cena max (zł)", value=parsed["max_price"] or 0, step=100)
        rad_override = c4.select_slider("Promień od miasta (km)", options=OLX_RADII, value=parsed["radius_km"])

    active_query = q_override.strip() or parsed["query"]
    active_min = int(min_override) if min_override > 0 else None
    active_max = int(max_override) if max_override > 0 else None

    tags_info = [f"🔍 **Fraza:** `{active_query}`"]
    if active_min or active_max:
        tags_info.append(f"💰 **Budżet:** `{active_min or 0} – {active_max or '∞'} zł`")
    if parsed["city_name"]:
        tags_info.append(f"📍 **Lokalizacja:** `{parsed['city_name']} (+{rad_override} km)`")
    if parsed["excluded"]:
        tags_info.append(f"🚫 **Wykluczono:** `{', '.join(parsed['excluded'])}`")
    st.markdown(" &nbsp;•&nbsp; ".join(tags_info))

    with st.spinner("Pobieram ogłoszenia z API OLX i przeliczam wycenę rynkową..."):
        city_id_ok = resolve_city_id(parsed["city_slug"]) is not None if parsed["city_slug"] else False
        raw_offers, err = fetch_olx_offers(
            query=active_query,
            min_price=active_min,
            max_price=active_max,
            city_slug=parsed["city_slug"],
            radius_km=rad_override,
        )

    if err:
        st.error(err)
    elif not raw_offers:
        st.warning("Brak wyników dla tak wąskich kryteriów. Spróbuj uprościć frazę lub zwiększyć budżet.")
    else:
        offers, market_med = process_and_score_offers(
            raw_items=raw_offers,
            query=active_query,
            min_price=active_min,
            max_price=active_max,
            city_name=parsed["city_name"],
            city_id_resolved=city_id_ok,
            excluded_words=parsed["excluded"],
        )

        # Filtrowanie w pamięci RAM (natychmiastowe)
        filtered = []
        for o in offers:
            if hide_junk and o["is_junk"]:
                continue
            if only_deals and o["deal_tier"] not in ("hot", "good"):
                continue
            if hide_business and o["is_business"]:
                continue
            if only_delivery and not o["olx_delivery"]:
                continue
            if hide_risky and o["trust_tier"] == "high_risk":
                continue
            filtered.append(o)

        # Sortowanie
        if sort_mode == "Najbardziej opłacalne (Deal Score)":
            tier_rank = {"hot": 0, "good": 1, "neutral": 2, "overpriced": 3, "junk": 4}
            filtered.sort(key=lambda x: (tier_rank.get(x["deal_tier"], 9), -x["savings_pln"]))
        elif sort_mode == "Cena: od najniższej":
            filtered.sort(key=lambda x: (x["price_val"] is None, x["price_val"] or 0))
        elif sort_mode == "Cena: od najwyższej":
            filtered.sort(key=lambda x: (x["price_val"] is None, -(x["price_val"] or 0)))
        elif sort_mode == "Najdłużej wiszące (łatwa negocjacja)":
            filtered.sort(key=lambda x: -(x["listed_days"] or 0))

        # Podsumowanie statystyk na górze
        hot_count = sum(1 for o in filtered if o["deal_tier"] in ("hot", "good"))
        m1, m2, m3 = st.columns(3)
        m1.metric("Znalezione oferty", f"{len(filtered)} szt.")
        m2.metric("Mediana rynkowa (oczyszczona)", f"{int(market_med)} zł" if market_med else "Brak danych")
        m3.metric("Wykryte okazje cenowe", f"{hot_count} 🔥")

        # Opcjonalna, nienachalna monetyzacja kontekstowa (domyślnie wyłączona flagą ENABLE_MONETIZATION)
        if ENABLE_MONETIZATION:
            ql = active_query.lower()
            for partner in AFFILIATE_PARTNERS.values():
                if any(kw in ql for kw in partner["keywords"]):
                    with st.container(border=True):
                        pc1, pc2 = st.columns([4, 1])
                        pc1.markdown(f"**Podpowiedź zakupowa:** {partner['text']}")
                        pc2.link_button(partner["btn"], partner["url"], use_container_width=True)
                    break
            if hot_count > 0:
                st.info(f"☕ Narzędzie znalazło dla Ciebie **{hot_count}** ofert poniżej ceny rynkowej. Jeśli pomogło Ci zaoszczędzić, możesz [postawić wirtualną kawę]({BUY_COFFEE_URL}).")

        st.divider()

        if not filtered:
            st.info("Wszystkie pobrane oferty zostały ukryte przez wybrane filtry w pasku bocznym. Odznacz część filtrów po lewej stronie.")
        else:
            # Siatka 3 kolumn z równymi kartami odpornymi na Dark Mode
            cols = st.columns(3)
            badge_colors = {
                "hot": "rgba(22, 163, 74, 0.18); color: #22c55e; border: 1px solid rgba(34,197,94,0.4);",
                "good": "rgba(13, 148, 136, 0.18); color: #2dd4bf; border: 1px solid rgba(45,212,191,0.4);",
                "neutral": "rgba(148, 163, 184, 0.16); color: inherit; border: 1px solid rgba(148,163,184,0.3);",
                "overpriced": "rgba(220, 38, 38, 0.16); color: #f87171; border: 1px solid rgba(248,113,113,0.4);",
                "junk": "rgba(234, 179, 8, 0.16); color: #facc15; border: 1px solid rgba(250,204,21,0.4);",
            }

            for idx, offer in enumerate(filtered):
                with cols[idx % 3]:
                    with st.container(border=True):
                        # 1. Równa miniaturka (stałe 190px wysokości z object-fit: cover)
                        if offer["img_url"]:
                            safe_img = html.escape(offer["img_url"], quote=True)
                            st.markdown(
                                f'<img src="{safe_img}" loading="lazy" style="width:100%;height:190px;object-fit:cover;border-radius:8px;margin-bottom:8px;">',
                                unsafe_allow_html=True,
                            )
                        else:
                            st.markdown(
                                '<div style="width:100%;height:190px;border-radius:8px;background:rgba(148,163,184,0.12);display:flex;align-items:center;justify-content:center;margin-bottom:8px;font-size:14px;opacity:0.7;">Brak zdjęcia</div>',
                                unsafe_allow_html=True,
                            )

                        # 2. Odznaka Deal Score
                        b_style = badge_colors.get(offer["deal_tier"], badge_colors["neutral"])
                        safe_deal = html.escape(offer["deal_badge"])
                        st.markdown(
                            f'<div style="display:inline-block;padding:4px 10px;border-radius:6px;font-size:12px;font-weight:600;margin-bottom:6px;background:{b_style}">{safe_deal}</div>',
                            unsafe_allow_html=True,
                        )

                        # 3. Tytuł wyrównany do 2 linii
                        safe_title = html.escape(offer["title"])
                        st.markdown(
                            f'<div style="font-weight:600;font-size:15px;line-height:1.35;height:2.7em;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;margin-bottom:6px;">{safe_title}</div>',
                            unsafe_allow_html=True,
                        )

                        # 4. Cena + informacja o negocjacji
                        neg_tag = " *(do negocjacji)*" if offer["negotiable"] else ""
                        st.markdown(f"### {html.escape(offer['price_label'])}{neg_tag}")

                        # 5. Lokalizacja, typ sprzedawcy i ukryty wiek ogłoszenia
                        seller_type = "🏢 Firma" if offer["is_business"] else "👤 Prywatne"
                        deliv_tag = " • 📦 Przesyłka OLX" if offer["olx_delivery"] else ""
                        st.caption(f"📍 {offer['city']} • {seller_type} • Stan: {offer['condition']}{deliv_tag}")

                        # 6. Wskaźnik zaufania + podpowiedź negocjacyjna (ukryta data utworzenia!)
                        extra_notes = [offer["trust_badge"]]
                        if offer["listed_days"] is not None and offer["listed_days"] >= 30:
                            extra_notes.append(f"💡 Wisi od {offer['listed_days']} dni — targuj cenę!")
                        st.caption(" | ".join(extra_notes))

                        # 7. Rozwijane szczegóły analizy i czysty opis
                        with st.expander("🔍 Analiza i opis"):
                            if offer["risk_reasons"]:
                                st.warning("Wykryte sygnały:\n- " + "\n- ".join(offer["risk_reasons"]))
                            else:
                                st.success("Nie wykryto podejrzanych fraz w pełnym opisie ogłoszenia.")
                            snippet = offer["desc"][:380] + ("..." if len(offer["desc"]) > 380 else "")
                            st.write(snippet or "Brak opisu tekstowego.")

                        st.link_button("Zobacz ofertę na OLX ↗", offer["url"], use_container_width=True)
else:
    st.info("👆 Kliknij jedno z przykładowych zapytań powyżej lub wpisz własne zdanie, aby przetestować wyszukiwarkę.")
