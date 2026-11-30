import difflib
import hashlib
import html
import json
import math
import re
import time
from datetime import datetime, timezone
from urllib.parse import quote, urlencode

import pandas as pd
import requests as std_requests
import streamlit as st

try:
    from curl_cffi import requests as cffi_requests
    HAS_CURL_CFFI = True
except ImportError:
    cffi_requests = None
    HAS_CURL_CFFI = False

# ==========================================
# KONFIGURACJA APLIKACJI I MONETYZACJI
# ==========================================
st.set_page_config(
    page_title="SmartOLX 2.2 - Strażnik Trafności, Stanu i Anti-403",
    page_icon="🎯",
    layout="wide",
)

ENABLE_MONETIZATION = False
BUY_COFFEE_URL = "https://buycoffee.to/twojanazwa"
AFFILIATE_PARTNERS = {
    "auto": {
        "keywords": ["audi", "bmw", "volkswagen", "ford", "toyota", "skoda", "opel", "auto", "samochód", "vin"],
        "text": "🚗 Kupujesz używane auto? Sprawdź historię szkód i przebieg po VIN zanim pojedziesz na oględziny.",
        "btn": "Sprawdź raport VIN ↗",
        "url": "https://www.autodna.pl/",
    },
    "tech": {
        "keywords": ["iphone", "macbook", "laptop", "ps5", "playstation", "xbox", "karta graficzna", "rtx", "monitor", "telefon", "ipad"],
        "text": "💻 Szukasz elektroniki? Porównaj ceny nowych i odnowionych sztuk z pełną gwarancją.",
        "btn": "Porównaj ceny z gwarancją ↗",
        "url": "https://www.ceneo.pl/",
    },
}

# Nagłówki spójne z natywnym żądaniem przeglądarki (BEZ nadpisywania User-Agent i BEZ fałszywego Origin!)
API_XHR_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://www.olx.pl/oferty/",
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
}

HTML_NAV_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://www.olx.pl/",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "same-origin",
    "Upgrade-Insecure-Requests": "1",
}

FALLBACK_STD_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

NOMINATIM_HEADERS = {
    "Accept": "application/json",
    "Accept-Language": "pl",
    "User-Agent": "SmartOLX-Community-Search/2.2 (educational-streamlit-app)",
}

OLX_API_RADII = [2, 5, 10, 15, 30, 50, 75, 100]
USER_RADII_OPTIONS = [0, 2, 5, 10, 15, 20, 25, 30, 40, 50, 75, 100, 150]
BROWSER_PROFILES = ["chrome124", "chrome120", "safari17_0", "chrome"]
_PL_TRANS = str.maketrans("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ", "acelnoszzacelnoszz")


def _fold_pl(text: str) -> str:
    return text.translate(_PL_TRANS).lower()


def _get_secret(key: str) -> str:
    try:
        return str(st.secrets.get(key, "")).strip()
    except Exception:
        return ""


# ==========================================
# BAZA MIAST POLSKI (Z WBUDOWANYMI CITY_ID OLX — MNIEJ ZAPYTAŃ DO API!)
# ==========================================
# Format: klucz -> (Nazwa, slug_olx, lat, lon, verified_olx_city_id_lub_None)
PL_CITIES_DB = {
    "warszawa": ("Warszawa", "warszawa", 52.2297, 21.0122, 17871),
    "kraków": ("Kraków", "krakow", 50.0647, 19.9450, 8959),
    "krakow": ("Kraków", "krakow", 50.0647, 19.9450, 8959),
    "wrocław": ("Wrocław", "wroclaw", 51.1079, 17.0385, 19701),
    "wroclaw": ("Wrocław", "wroclaw", 51.1079, 17.0385, 19701),
    "poznań": ("Poznań", "poznan", 52.4064, 16.9252, 13983),
    "poznan": ("Poznań", "poznan", 52.4064, 16.9252, 13983),
    "gdańsk": ("Gdańsk", "gdansk", 54.3520, 18.6466, 5659),
    "gdansk": ("Gdańsk", "gdansk", 54.3520, 18.6466, 5659),
    "gdynia": ("Gdynia", "gdynia", 54.5189, 18.5305, None),
    "sopot": ("Sopot", "sopot", 54.4416, 18.5601, None),
    "szczecin": ("Szczecin", "szczecin", 53.4285, 14.5528, None),
    "łódź": ("Łódź", "lodz", 51.7592, 19.4560, 10609),
    "lodz": ("Łódź", "lodz", 51.7592, 19.4560, 10609),
    "lublin": ("Lublin", "lublin", 51.2465, 22.5684, None),
    "białystok": ("Białystok", "bialystok", 53.1325, 23.1688, None),
    "bialystok": ("Białystok", "bialystok", 53.1325, 23.1688, None),
    "bydgoszcz": ("Bydgoszcz", "bydgoszcz", 53.1235, 18.0084, None),
    "toruń": ("Toruń", "torun", 53.0138, 18.5984, None),
    "torun": ("Toruń", "torun", 53.0138, 18.5984, None),
    "katowice": ("Katowice", "katowice", 50.2649, 19.0238, 7691),
    "gliwice": ("Gliwice", "gliwice", 50.2945, 18.6714, None),
    "zabrze": ("Zabrze", "zabrze", 50.3249, 18.7857, 20327),
    "bytom": ("Bytom", "bytom", 50.3484, 18.9157, None),
    "sosnowiec": ("Sosnowiec", "sosnowiec", 50.2863, 19.1041, None),
    "chorzów": ("Chorzów", "chorzow", 50.2975, 18.9545, None),
    "chorzow": ("Chorzów", "chorzow", 50.2975, 18.9545, None),
    "tychy": ("Tychy", "tychy", 50.1372, 18.9664, None),
    "mikołów": ("Mikołów", "mikolow", 50.1695, 18.9042, None),
    "mikolow": ("Mikołów", "mikolow", 50.1695, 18.9042, None),
    "pszczyna": ("Pszczyna", "pszczyna", 49.9781, 18.9419, None),
    "rybnik": ("Rybnik", "rybnik", 50.1022, 18.5463, None),
    "dąbrowa górnicza": ("Dąbrowa Górnicza", "dabrowa-gornicza", 50.3217, 19.1949, None),
    "jaworzno": ("Jaworzno", "jaworzno", 50.2053, 19.2750, None),
    "mysłowice": ("Mysłowice", "myslowice", 50.2080, 19.1661, None),
    "tarnowskie góry": ("Tarnowskie Góry", "tarnowskie-gory", 50.4441, 18.8556, None),
    "bielsko-biała": ("Bielsko-Biała", "bielsko-biala", 49.8224, 19.0444, None),
    "bielsko": ("Bielsko-Biała", "bielsko-biala", 49.8224, 19.0444, None),
    "częstochowa": ("Częstochowa", "czestochowa", 50.8118, 19.1203, None),
    "czestochowa": ("Częstochowa", "czestochowa", 50.8118, 19.1203, None),
    "rzeszów": ("Rzeszów", "rzeszow", 50.0412, 21.9991, None),
    "rzeszow": ("Rzeszów", "rzeszow", 50.0412, 21.9991, None),
    "kielce": ("Kielce", "kielce", 50.8661, 20.6286, None),
    "olsztyn": ("Olsztyn", "olsztyn", 53.7784, 20.4801, None),
    "opole": ("Opole", "opole", 50.6751, 17.9213, None),
    "radom": ("Radom", "radom", 51.4027, 21.1471, None),
    "zielona góra": ("Zielona Góra", "zielona-gora", 51.9356, 15.5062, None),
    "gorzów wielkopolski": ("Gorzów Wielkopolski", "gorzow-wielkopolski", 52.7325, 15.2369, None),
    "płock": ("Płock", "plock", 52.5463, 19.7065, None),
    "koszalin": ("Koszalin", "koszalin", 54.1943, 16.1715, None),
    "kalisz": ("Kalisz", "kalisz", 51.7673, 18.0853, None),
    "legnica": ("Legnica", "legnica", 51.2070, 16.1553, None),
    "tarnów": ("Tarnów", "tarnow", 50.0121, 20.9858, None),
    "nowy sącz": ("Nowy Sącz", "nowy-sacz", 49.6175, 20.7153, None),
}

CITY_STEMS = {
    "warszaw": "warszawa", "krakow": "kraków", "kraków": "kraków",
    "wrocław": "wrocław", "wroclaw": "wrocław", "poznan": "poznań", "poznań": "poznań",
    "gdańsk": "gdańsk", "gdansk": "gdańsk", "gdyni": "gdynia", "sopoc": "sopot",
    "szczecin": "szczecin", "lublin": "lublin", "białystok": "białystok",
    "białymstok": "białystok", "białegostok": "białystok", "bialystok": "białystok",
    "bydgoszcz": "bydgoszcz", "toruń": "toruń", "torun": "toruń",
    "katowic": "katowice", "gliwic": "gliwice", "zabrz": "zabrze", "bytom": "bytom",
    "sosnowc": "sosnowiec", "sosnowiec": "sosnowiec", "chorzow": "chorzów", "chorzów": "chorzów",
    "tychach": "tychy", "tychów": "tychy", "tychy": "tychy",
    "mikołow": "mikołów", "mikolow": "mikołów", "pszczyn": "pszczyna",
    "rybnik": "rybnik", "jaworzn": "jaworzno", "mysłowic": "mysłowice",
    "bielsk": "bielsko-biała", "częstochow": "częstochowa", "czestochow": "częstochowa",
    "rzeszow": "rzeszów", "rzeszów": "rzeszów", "kielc": "kielce",
    "olsztyn": "olsztyn", "opol": "opole", "radom": "radom",
    "łódź": "łódź", "łodz": "łódź", "lodz": "łódź", "płock": "płock",
    "koszalin": "koszalin", "kalisz": "kalisz", "legnic": "legnica", "tarnow": "tarnów",
}

# ==========================================
# SŁOWNIKI JĘZYKOWE, SYNONIMY I REGUŁY TRAFNOŚCI
# ==========================================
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
    "oferty", "ofert", "ogłoszenia", "rzeczy", "kupna", "asfalt", "jazdy", "promieniu",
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
    "materaca": "materac", "wózka": "wózek", "wiertarki": "wiertarka",
    "wkrętarki": "wkrętarka", "szlifierki": "szlifierka", "myjki": "myjka",
    "samochodu": "samochód", "auta": "auto", "motocykla": "motocykl",
    "skutera": "skuter", "opon": "opony", "felg": "felgi",
    "mieszkania": "mieszkanie", "pokoju": "pokój", "działki": "działka",
    "poleasingowego": "poleasingowy", "ergonomicznego": "ergonomiczny",
    "gamingowego": "gamingowy", "bezprzewodowego": "bezprzewodowy",
}

TOKEN_EQUIVALENTS = {
    "rower": ["kolarzowka", "szosowka", "szosa", "gravel", "mtb", "damka", "bmx"],
    "szosowy": ["kolarzowka", "szosowka", "szosa"],
    "gorski": ["mtb", "enduro", "hardtail"],
    "fotel": ["krzeslo"],
    "krzeslo": ["fotel"],
    "kanapa": ["sofa", "naroznik", "wersalka"],
    "sofa": ["kanapa", "naroznik"],
    "telefon": ["smartfon", "iphone", "galaxy", "xiaomi", "redmi", "pixel", "motorola", "realme", "oneplus"],
    "smartfon": ["telefon", "iphone", "galaxy", "xiaomi", "redmi", "pixel", "motorola", "realme", "oneplus"],
    "laptop": ["notebook", "ultrabook", "macbook", "thinkpad", "ideapad", "legion", "zenbook", "vivobook", "latitude", "elitebook"],
    "notebook": ["laptop", "ultrabook", "macbook", "thinkpad"],
    "konsola": ["playstation", "ps5", "ps4", "xbox", "nintendo", "switch", "steam deck", "steamdeck"],
    "ps5": ["playstation 5", "playstation5", "ps 5"],
    "ps4": ["playstation 4", "playstation4", "ps 4"],
    "telewizor": ["tv", "oled", "qled", "ambilight", "bravia"],
    "tv": ["telewizor"],
    "samochod": ["auto", "osobowy", "kombi", "sedan", "suv", "hatchback"],
    "auto": ["samochod", "osobowy", "kombi", "sedan", "suv", "hatchback"],
    "graficzna": ["gpu", "rtx", "gtx", "radeon", "geforce", "rx"],
    "karta": ["gpu", "rtx", "gtx", "radeon", "geforce"],
}

OPTIONAL_CATEGORY_WORDS = {
    "telefon", "smartfon", "komorka", "laptop", "notebook", "ultrabook",
    "komputer", "konsola", "samochod", "auto", "telewizor", "tv",
    "zegarek", "smartwatch", "aparat", "urzadzenie", "sprzet", "karta", "graficzna",
}

HEAD_ITEM_NOUNS = {
    "rower", "kolarzowka", "hulajnoga", "fotel", "krzeslo", "biurko", "stol",
    "lozko", "kanapa", "sofa", "szafa", "komoda", "materac", "wozek",
    "pralka", "lodowka", "zmywarka", "suszarka", "kuchenka", "piekarnik",
    "ekspres", "odkurzacz", "monitor", "tablet", "ipad", "obiektyw", "dron",
    "glosnik", "wzmacniacz", "sluchawki", "kierownica", "gitara", "pianino",
    "bieznia", "orbitrek", "wiertarka", "wkretarka", "szlifierka", "myjka",
    "kosiarka", "pila", "opony", "felgi", "kola", "motocykl", "skuter", "quad",
    "narty", "deska", "snowboard", "namiot", "mieszkanie", "pokoj", "dzialka",
}

DESCRIPTIVE_MODIFIERS = {
    "szosowy", "gorski", "miejski", "trekkingowy", "crossowy", "elektryczny",
    "ergonomiczny", "biurowy", "obrotowy", "gamingowy", "poleasingowy",
    "cisnieniowy", "automatyczny", "kolbowy", "bezprzewodowy", "pionowy",
    "rozkladany", "narozny", "skorzany", "drewniany", "metalowy",
    "meski", "damski", "dzieciecy", "mlodziezowy", "zimowe", "letnie",
    "caloroczne", "aluminiowe", "stalowe", "spalinowa", "akumulatorowa",
}

ACCESSORY_GUARD_WORDS = {
    "etui", "pokrowiec", "futeral", "case", "szklo", "folia", "uchwyt",
    "ladowarka", "zasilacz", "kabel", "przewod", "adapter", "przejsciowka",
    "pasek", "bransoleta", "torba", "plecak", "pudelko", "karton",
    "instrukcja", "atrapa", "czesci", "bateria", "akumulator", "matryca",
    "obudowa", "klawiatura", "koszyk", "blotnik", "bagaznik", "fotelik",
    "licznik", "kask", "spodenki", "buty", "rekawiczki", "stojak", "wieszak",
}

PHONETIC_TYPOS = {
    "iphone": ["ajfon", "ipone"],
    "macbook": ["makbuk", "mackbook"],
    "shimano": ["szimano", "schimano"],
    "playstation": ["plejstejszyn", "pleystation"],
    "xiaomi": ["siaomi", "ksiaomi"],
    "samsung": ["samung"],
    "huawei": ["hauwei"],
    "lenovo": ["lenowo"],
    "thinkpad": ["thikpad"],
    "bosch": ["bosh", "bosz"],
    "karcher": ["kercher", "karszer"],
    "dyson": ["dayson"],
    "garmin": ["gramin"],
    "nintendo": ["nitendo"],
    "kolarzówka": ["kolarzuwka", "kolazowka"],
    "hulajnoga": ["hulajonga"],
    "ekspres": ["ekspress", "expres"],
    "odkurzacz": ["odkuzacz"],
}

HARD_DEFECT_RULES = [
    (r"\buszkodzon[yae]\b", "Oznaczony jako uszkodzony"),
    (r"\bna\s+części\b|\bna\s+czesci\b|\bdawca\s+części\b", "Sprzedawany na części / dawca"),
    (r"\bnie\s+włącza\s+się\b|\bnie\s+odpala\b|\bnie\s+uruchamia\b|\bmartw[ya]\b", "Nie włącza się / nie odpala"),
    (r"\bnie\s+działa\b|\bprzestał[ao]?\s+działać\b", "Niedziałający podzespół"),
    (r"\bpęknięt[yae]\b|\bzbit[yae]\b|\brozbit[yae]\b|\bpajączek\b|\bwylany\s+ekran\b", "Pęknięcie / zbita szybka lub matryca"),
    (r"\bzalan[yae]\b|\bpo\s+zalaniu\b|\bwilgoć\b", "Ślady po zalaniu"),
    (r"\bzablokowan[yae]\b|\bicloud\b|\bblokada\s+frp\b|\bblokada\s+simlock\b|\bbrak\s+hasła\b", "Blokada konta (np. iCloud / FRP)"),
    (r"\bzatart[yae]\b|\bbrak\s+kompresji\b|\buszczelka\s+pod\s+głowicą\b", "Poważna awaria mechaniczna"),
]

MINOR_DEFECT_RULES = [
    (r"\bdo\s+wymiany\b|\bwymaga\s+wymiany\b", "Element wymaga wymiany"),
    (r"\bdo\s+naprawy\b|\bdo\s+poprawek\b|\bdo\s+regulacji\b|\bwymaga\s+wkładu\b", "Wymaga regulacji lub poprawek"),
    (r"\bszwankuje\b|\bprzerywa\b|\bczasem\s+gaśnie\b|\bgrzeje\s+się\b|\bgłośno\s+chodzi\b", "Niestabilna praca / objawy zużycia"),
    (r"\bsłaba\s+bateria\b|\bkrótko\s+trzyma\b|\bbateria\s+nie\s+trzyma\b", "Zużyta bateria"),
    (r"\bbrak\s+(?:ładowarki|zasilacza|kabla|pilota|akumulatora|baterii|dokumentów|papierów)\b", "Brak ważnego akcesorium lub dokumentów"),
    (r"\bbez\s+(?:ładowarki|zasilacza|akumulatora|baterii|pilota|obiektywu)\b", "Sprzedawany bez zasilacza / akumulatora / osprzętu"),
    (r"\bwgnieceni[ea]\b|\bobtart[yae]\b|\bporysowan[yae]\b|\bgłęboka\s+rysa\b", "Widoczne wgniecenia lub głębokie zarysowania"),
    (r"\bplam[ay]\s+na\s+(?:matrycy|ekranie)\b|\bmartwe\s+piksele\b|\bwypaleni[ea]\b|\bburn[- ]?in\b", "Wada wyświetlacza (plamy / wypalenia / piksele)"),
    (r"\bbrak\s+face\s*id\b|\bbrak\s+touch\s*id\b", "Brak biometrii (FaceID / TouchID)"),
]

PRICE_TRAP_RULES = [
    (r"\bodstępn[ego]+\b|\bprzejęcie\s+leasingu\b|\bcesja\s+leasingu\b|\bpozostało\s+rat\b", "Cena dotyczy odstępnego / cesji leasingu"),
    (r"\bcena\s+(?:dotyczy|za)\s+(?:rat[ęy]|wynaj|wypożycz|dobę|dzień|miesiąc|godzinę)\b|\bwynajem\b|\bwypożyczalnia\b", "Cena dotyczy wynajmu lub pojedynczej raty"),
    (r"\bcena\s+netto\b|\+\s*23\s*%\s*vat\b|\bnależy\s+doliczyć\s+vat\b", "Podana kwota to cena netto (+23% VAT)"),
    (r"\bcena\s+(?:przykładowa|orientacyjna|symboliczna|do\s+uzgodnienia)\b|\bzaproponuj\s+cenę\b", "Sztuczna cena wywoławcza (faktyczna cena do ustalenia)"),
    (r"\bcena\s+przy\s+zakupie\s+(?:całości|hurtowym)\b", "Cena obowiązuje wyłącznie przy zakupie hurtowym"),
    (r"\bcena\s+za\s+sam[oa]?\s+(?:body|ramę|bazę)\b", "Cena za sam korpus/bazę bez osprzętu"),
]

SCAM_RULES = [
    (r"\bwhatsapp\b|\bwhatsup\b|\błotsap\b", "Próba przekierowania kontaktu na WhatsApp", 2),
    (r"kurier\s+podejmie|opłacam\s+kuriera|zamówię\s+kuriera", "Klasyczny schemat oszustwa na kuriera", 3),
    (r"link\s+do\s+odbioru|odbierz\s+środki", "Wzmianka o fałszywym linku do odbioru pieniędzy", 3),
    (r"płatność\s+z\s+góry|tylko\s+przedpłata|przelew\s+z\s+góry|blik\s+na\s+telefon", "Żądanie przedpłaty poza ochroną kupujących", 2),
    (r"poza\s+olx|nie\s+wysyłam\s+przez\s+olx", "Odmowa bezpiecznej Przesyłki OLX", 1),
    (r"wyjeżdżam\s+za\s+granicę|pilny\s+wyjazd", "Podejrzana presja czasu w opisie", 1),
    (r"\breplika\b|\b1:1\b|\bjak\s+oryginał\b|\bklon\b|\bodpowiednik\b", "Ryzyko nieoryginalnego produktu (replika / 1:1)", 2),
    (r"zdjęci[ea]\s+poglądowe|zdjęci[ea]\s+z\s+internetu", "Brak realnych zdjęć przedmiotu (zdjęcia poglądowe)", 1),
]

POSITIVE_SIGNALS = [
    (r"\bgwarancj[aię]\b|\brękojmi[ai]\b|\bapple\s*care\b", "🧾 Gwarancja"),
    (r"\bparagon\b|\bfaktur[aęy]\b|\bdowód\s+zakupu\b", "🧾 Dowód zakupu"),
    (r"\boryginalne\s+(?:pudełko|opakowanie)\b|\bpełen\s+komplet\b|\bw\s+komplecie\s+pudełko\b", "📦 Pełen komplet / pudełko"),
    (r"\bpierwszy\s+właściciel\b|\bod\s+nowości\b|\bsalon\s+polska\b", "👤 Od 1. właściciela"),
    (r"\bpo\s+serwisie\b|\bświeżo\s+po\s+przeglądzie\b|\bpo\s+wymianie\s+rozrządu\b", "🛠️ Po serwisie"),
]

CONDITION_META = {
    "new": ("💎 Nowy / Fabryczny", 0),
    "like_new": ("✨ Jak nowy / Idealny", 1),
    "very_good": ("👍 Bardzo dobry", 2),
    "good": ("👌 Dobry (używany)", 3),
    "needs_work": ("🔧 Z mankamentem / Wkład", 4),
    "damaged": ("🛠️ Uszkodzony / Na części", 5),
}


# ==========================================
# SILNIK POŁĄCZEŃ ANTY-403 (3 WARSTWY)
# ==========================================
def _create_cffi_session(profile_name: str, proxy_url: str = ""):
    if not HAS_CURL_CFFI:
        return None
    proxies = {"http": proxy_url, "https": proxy_url} if proxy_url else None
    for candidate in (profile_name, "chrome"):
        try:
            sess = cffi_requests.Session(impersonate=candidate, proxies=proxies)
            # Rozgrzewanie ciasteczek CloudFront / OLX na stronie głównej
            sess.get("https://www.olx.pl/", headers=HTML_NAV_HEADERS, timeout=10)
            return sess
        except Exception:
            continue
    return None


@st.cache_resource(show_spinner=False)
def _get_cached_session_box() -> dict:
    return {"session": None, "profile_idx": 0, "proxy": ""}


def _direct_or_proxy_get(url: str, params: dict | None, is_html: bool, proxy_url: str = "", timeout: int = 14):
    headers = HTML_NAV_HEADERS if is_html else API_XHR_HEADERS

    if HAS_CURL_CFFI:
        box = _get_cached_session_box()
        if box["session"] is None or box["proxy"] != proxy_url:
            prof = BROWSER_PROFILES[box["profile_idx"] % len(BROWSER_PROFILES)]
            box["session"] = _create_cffi_session(prof, proxy_url)
            box["proxy"] = proxy_url

        # Próba z obecną sesją, a w razie 403 rotacja profilu TLS i świeże ciasteczka
        for attempt in range(2):
            sess = box["session"]
            if sess is not None:
                try:
                    resp = sess.get(url, params=params, headers=headers, timeout=timeout)
                    if resp.status_code != 403 or attempt == 1:
                        return resp
                except Exception:
                    pass
            # Rotacja profilu przeglądarki po 403
            box["profile_idx"] = (box["profile_idx"] + 1) % len(BROWSER_PROFILES)
            new_prof = BROWSER_PROFILES[box["profile_idx"]]
            box["session"] = _create_cffi_session(new_prof, proxy_url)

    # Ostateczny fallback do standardowego requests (gdy brak curl_cffi)
    proxies = {"http": proxy_url, "https": proxy_url} if proxy_url else None
    std_hdrs = {**headers, "User-Agent": FALLBACK_STD_UA}
    return std_requests.get(url, params=params, headers=std_hdrs, proxies=proxies, timeout=timeout)


def _relay_get(target_url: str, scrape_do_token: str, scraperapi_key: str, is_html: bool):
    """Warstwa 3: Wywoływana TYLKO wtedy, gdy bezpośrednie zapytanie dostanie 403 (blokada IP chmury)."""
    if scrape_do_token:
        # Najpierw zwykłe proxy Scrape.do (1 kredyt), a jeśli WAF nadal blokuje — polskie IP residential (super=true)
        for extra_params in (
            {"token": scrape_do_token, "url": target_url},
            {"token": scrape_do_token, "url": target_url, "super": "true", "geoCode": "pl"},
        ):
            try:
                r = std_requests.get("https://api.scrape.do/", params=extra_params, timeout=25)
                if r.status_code == 200:
                    return r
            except Exception:
                continue

    if scraperapi_key:
        try:
            r = std_requests.get(
                "https://api.scraperapi.com/",
                params={"api_key": scraperapi_key, "url": target_url, "country_code": "pl"},
                timeout=25,
            )
            if r.status_code == 200:
                return r
        except Exception:
            pass

    return None


def smart_olx_get(
    url: str,
    params: dict | None = None,
    is_html: bool = False,
    proxy_url: str = "",
    scrape_do_token: str = "",
    scraperapi_key: str = "",
):
    resp = _direct_or_proxy_get(url, params=params, is_html=is_html, proxy_url=proxy_url)
    if resp is not None and resp.status_code == 200:
        return resp, "direct"

    # Jeśli dostaliśmy 403 i skonfigurowano darmową bramkę anty-WAF -> automatyczne przełączenie
    if (resp is None or resp.status_code in (403, 429, 503)) and (scrape_do_token or scraperapi_key):
        full_target = f"{url}?{urlencode(params)}" if params else url
        relay_resp = _relay_get(full_target, scrape_do_token, scraperapi_key, is_html=is_html)
        if relay_resp is not None and relay_resp.status_code == 200:
            return relay_resp, "relay"

    return resp, "failed"


# ==========================================
# WARSTWA 2: PARSER HTML (__PRERENDERED_STATE__)
# ==========================================
def _normalize_prerendered_ad(ad: dict) -> dict:
    """Konwertuje ogłoszenie z HTML window.__PRERENDERED_STATE__ do formatu identycznego z /api/v1/offers/."""
    loc = ad.get("location") or {}
    city_n = (loc.get("city") or {}).get("name") if isinstance(loc.get("city"), dict) else (loc.get("cityName") or "")
    dist_n = (loc.get("district") or {}).get("name") if isinstance(loc.get("district"), dict) else (loc.get("districtName") or "")
    reg_n = (loc.get("region") or {}).get("name") if isinstance(loc.get("region"), dict) else (loc.get("regionName") or "")

    norm_params = []
    price_obj = ad.get("price") or {}
    if isinstance(price_obj, dict):
        reg_p = price_obj.get("regularPrice") or {}
        val = reg_p.get("value")
        curr = reg_p.get("currencyCode") or "PLN"
        disp = price_obj.get("displayValue") or (f"{val} {curr}" if val else "Brak ceny")
        neg = bool(reg_p.get("negotiable") or price_obj.get("negotiable"))
        if val is None and disp:
            nums = re.findall(r"\d+", disp.replace(" ", ""))
            if nums:
                val = float(nums[0])
        norm_params.append({
            "key": "price",
            "value": {"value": val, "currency": curr, "label": disp, "negotiable": neg},
        })

    for p in ad.get("params") or []:
        if p.get("key") == "state":
            v = p.get("value")
            if isinstance(v, dict):
                norm_params.append(p)
            else:
                norm_params.append({
                    "key": "state",
                    "value": {
                        "label": str(v or "Nie podano"),
                        "key": str(p.get("normalizedValue") or "").lower(),
                    },
                })

    norm_photos = []
    for ph in ad.get("photos") or []:
        if isinstance(ph, str):
            norm_photos.append({"link": ph.replace(";s=", ";s=")})
        elif isinstance(ph, dict):
            norm_photos.append(ph)

    return {
        "id": ad.get("id"),
        "title": ad.get("title") or "",
        "description": ad.get("description") or "",
        "url": ad.get("url") or "",
        "created_time": ad.get("createdTime") or ad.get("created_time") or "",
        "business": bool(ad.get("isBusiness") or ad.get("business")),
        "delivery": ad.get("delivery") or {},
        "map": ad.get("map") or {},
        "user": ad.get("user") or {},
        "location": {
            "city": {"name": city_n or "Polska"},
            "district": {"name": dist_n},
            "region": {"name": reg_n},
        },
        "photos": norm_photos,
        "params": norm_params,
    }


def extract_offers_from_html_state(html_body: str) -> list[dict]:
    marker = "window.__PRERENDERED_STATE__"
    idx = html_body.find(marker)
    if idx == -1:
        return []
    eq_idx = html_body.find("=", idx + len(marker))
    if eq_idx == -1:
        return []

    sub = html_body[eq_idx + 1:].lstrip()
    try:
        decoder = json.JSONDecoder()
        first_pass, _ = decoder.raw_decode(sub)
        state = json.loads(first_pass) if isinstance(first_pass, str) else first_pass
        listing_root = (state.get("listing") or {}).get("listing") or {}
        # Blokada pustych wyszukiwań zastępczych w HTML
        total_ads = listing_root.get("totalElements")
        if total_ads is not None and int(total_ads) == 0:
            return []
        ads = listing_root.get("ads") or []
        return [_normalize_prerendered_ad(ad) for ad in ads if isinstance(ad, dict) and ad.get("id")]
    except Exception:
        return []


# ==========================================
# STRAŻNIK TRAFNOŚCI PRZEDMIOTU (RELEVANCE GATE)
# ==========================================
def _strip_title_spam(title_folded: str) -> str:
    cleaned = re.sub(
        r"\b(?:zamienie|zamiana|mozliwa\s+zamiana|lub\s+zamiana)\s+(?:na|za)\b.*$",
        " ",
        title_folded,
    )
    cleaned = re.sub(
        r"(?:\(|\[|-|,|/|\b)\s*nie\s+(?:iphone|samsung|xiaomi|apple|audi|bmw|macbook|ps5|ps4|garmin|dyson|bosch|makita)\b.*$",
        " ",
        cleaned,
    )
    return cleaned.strip()


def _single_variant_matches(variant: str, text_folded: str, text_words: list[str], allow_fuzzy: bool) -> bool:
    if not variant:
        return True
    if " " in variant:
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(variant)}(?![a-z0-9])", text_folded))
    if variant.isdigit():
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(variant)}(?![0-9])", text_folded))

    m_code = re.match(r"^([a-z]{1,4})(\d{1,4})([a-z]{0,3})$", variant)
    if m_code:
        p1, digits, p2 = m_code.groups()
        pat = rf"(?<![a-z0-9]){re.escape(p1)}[- ]?{re.escape(digits)}{re.escape(p2)}(?![a-z0-9])"
        return bool(re.search(pat, text_folded))

    if any(ch.isdigit() for ch in variant):
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(variant)}(?![a-z0-9])", text_folded))

    if len(variant) <= 3:
        return variant in text_words

    stem = re.sub(
        r"(?:ami|ach|ego|emu|iej|ych|ymi|iom|om|ow|ie|ze|em|iu|ia|y|i|a|e|u|o)$",
        "",
        variant,
    )
    min_stem_len = max(4, int(len(variant) * 0.68))
    if len(stem) < min_stem_len:
        stem = variant[:min_stem_len]

    has_ow_in_query = "ow" in variant
    has_icz_in_query = "icz" in variant

    for w in text_words:
        if not has_ow_in_query and re.search(r"(?:owy|owa|owe|owego|owej|owemu|owym|owych)$", w):
            continue
        if not has_icz_in_query and re.search(r"(?:iczny|iczna|iczne|icznego|icznej|icznym|icznych)$", w):
            continue
        if w == variant:
            return True
        if w.startswith(stem) and len(w) <= len(variant) + 4:
            return True
        if allow_fuzzy and len(variant) >= 6 and len(w) >= 5 and w[:2] == variant[:2]:
            if difflib.SequenceMatcher(None, variant, w).ratio() >= 0.86:
                return True

    return False


def token_matches_in_text(tok_folded: str, text_folded: str, text_words: list[str], allow_fuzzy: bool = True) -> bool:
    candidates = [tok_folded] + TOKEN_EQUIVALENTS.get(tok_folded, [])
    return any(_single_variant_matches(c, text_folded, text_words, allow_fuzzy) for c in candidates)


def is_offer_relevant(
    title: str,
    desc: str,
    url: str,
    has_salary_param: bool,
    active_query: str,
    typo_info: tuple[str, str] | None = None,
) -> bool:
    q_folded = _fold_pl(active_query)
    raw_title_folded = _fold_pl(title)
    eff_title = _strip_title_spam(raw_title_folded)
    eff_title_words = re.findall(r"[a-z0-9]+", eff_title)

    full_folded = f"{eff_title} {_fold_pl(desc)}"
    full_words = re.findall(r"[a-z0-9]+", full_folded)
    url_low = url.lower()

    if has_salary_param and "praca" not in q_folded:
        return False
    for bad_seg, trigger_word in (
        ("/praca/", "praca"),
        ("/uslugi/", "uslug"),
        ("/noclegi/", "nocleg"),
        ("/wypozyczalnia/", "wypozycz"),
        ("/korepetycje/", "korepetycj"),
    ):
        if bad_seg in url_low and trigger_word not in q_folded:
            return False

    if not re.search(r"\b(?:kupie|szukam|wynajem|wypozycz|naprawa|serwis|skup)\b", q_folded):
        if re.search(
            r"\b(?:kupie|poszukuje|przyjm[e]|wypozyczalni[ae]|wynajem|naprawa\s+|serwis\s+|skup\s+)\b",
            eff_title,
        ):
            return False

    user_searches_accessory = any(aw in q_folded.split() for aw in ACCESSORY_GUARD_WORDS)
    if not user_searches_accessory:
        if eff_title_words and eff_title_words[0] in ACCESSORY_GUARD_WORDS:
            return False
        if re.search(
            r"\b(?:etui|pokrowiec|futeral|szklo|folia|uchwyt|ladowarka|zasilacz|kabel|pasek|torba|pudelko|karton|obudowa|czesci|bateria|matryca|koszyk|bagaznik|fotelik|kask)\s+(?:do|na|pod|dla)\b",
            eff_title,
        ):
            return False

    orig_word_f, typo_word_f = ("", "")
    if typo_info:
        orig_word_f = _fold_pl(typo_info[0])
        typo_word_f = _fold_pl(typo_info[1])
        if typo_word_f not in eff_title_words and typo_word_f not in eff_title:
            return False

    normalized_q = re.sub(r"\bplaystation\s*5\b", "ps5", q_folded)
    normalized_q = re.sub(r"\bplaystation\s*4\b", "ps4", normalized_q)
    q_tokens = [t for t in re.findall(r"[a-z0-9.+/-]+", normalized_q) if len(t) >= 2 or t.isdigit()]
    if not q_tokens:
        return True

    if typo_info:
        q_tokens = [typo_word_f if t == orig_word_f else t for t in q_tokens]

    non_optional = [t for t in q_tokens if t not in OPTIONAL_CATEGORY_WORDS]
    has_specific_brand_or_model = any(
        (t not in OPTIONAL_CATEGORY_WORDS and t not in DESCRIPTIVE_MODIFIERS and t not in HEAD_ITEM_NOUNS)
        for t in q_tokens
    )

    head_nouns = [t for t in q_tokens if t in HEAD_ITEM_NOUNS]
    modifiers = [t for t in q_tokens if t in DESCRIPTIVE_MODIFIERS]
    strict_ids = [
        t for t in q_tokens
        if t not in HEAD_ITEM_NOUNS
        and t not in DESCRIPTIVE_MODIFIERS
        and (t not in OPTIONAL_CATEGORY_WORDS or not has_specific_brand_or_model)
    ]

    for hn in head_nouns:
        if not token_matches_in_text(hn, eff_title, eff_title_words, allow_fuzzy=True):
            return False

    if not head_nouns and strict_ids:
        for sid in strict_ids:
            is_typo_tok = bool(typo_info and sid == typo_word_f)
            if not token_matches_in_text(sid, eff_title, eff_title_words, allow_fuzzy=not is_typo_tok):
                return False
    elif head_nouns and strict_ids:
        for sid in strict_ids:
            is_typo_tok = bool(typo_info and sid == typo_word_f)
            if not token_matches_in_text(sid, full_folded, full_words, allow_fuzzy=not is_typo_tok):
                return False

    for mod in modifiers:
        if not token_matches_in_text(mod, full_folded, full_words, allow_fuzzy=True):
            return False

    anchor_pool = non_optional if non_optional else q_tokens
    if not any(token_matches_in_text(t, eff_title, eff_title_words, allow_fuzzy=True) for t in anchor_pool):
        return False

    return True


# ==========================================
# FUNKCJE GEOLOKALIZACJI I ODLEGŁOŚCI (KM)
# ==========================================
def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def next_olx_radius(user_km: int) -> int:
    if user_km <= 0:
        return 0
    for r in OLX_API_RADII:
        if r >= user_km:
            return r
    return 100


def _slugify_pl(name: str) -> str:
    s = _fold_pl(name.strip()).replace(" ", "-")
    return re.sub(r"[^a-z0-9-]", "", s)


@st.cache_data(ttl=86400, show_spinner=False)
def geocode_polish_place(place_input: str) -> dict | None:
    if not place_input or not place_input.strip():
        return None

    clean = place_input.strip()
    key = clean.lower()

    if key in PL_CITIES_DB:
        c_name, c_slug, lat, lon, known_cid = PL_CITIES_DB[key]
        return {
            "display_name": c_name,
            "city_name": c_name,
            "slug": c_slug,
            "lat": lat,
            "lon": lon,
            "county": c_name,
            "known_city_id": known_cid,
        }

    for stem, db_key in CITY_STEMS.items():
        if key.startswith(stem) and len(key) <= len(stem) + 4 and db_key in PL_CITIES_DB:
            c_name, c_slug, lat, lon, known_cid = PL_CITIES_DB[db_key]
            return {
                "display_name": c_name,
                "city_name": c_name,
                "slug": c_slug,
                "lat": lat,
                "lon": lon,
                "county": c_name,
                "known_city_id": known_cid,
            }

    try:
        resp = std_requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={
                "q": clean,
                "countrycodes": "pl",
                "format": "jsonv2",
                "addressdetails": 1,
                "limit": 1,
            },
            headers=NOMINATIM_HEADERS,
            timeout=6,
        )
        if resp.status_code == 200:
            data = resp.json()
            if data:
                hit = data[0]
                addr = hit.get("address") or {}
                town = (
                    addr.get("city")
                    or addr.get("town")
                    or addr.get("village")
                    or addr.get("municipality")
                    or hit.get("name")
                    or clean
                )
                suburb = addr.get("suburb") or addr.get("neighbourhood") or ""
                county = re.sub(r"^powiat\s+", "", addr.get("county") or "", flags=re.I).strip()
                disp = f"{town}, {suburb}" if suburb and suburb.lower() != town.lower() else town
                known_cid = PL_CITIES_DB.get(town.lower(), (None, None, None, None, None))[4]
                return {
                    "display_name": disp,
                    "city_name": town,
                    "slug": _slugify_pl(town),
                    "lat": float(hit["lat"]),
                    "lon": float(hit["lon"]),
                    "county": county,
                    "known_city_id": known_cid,
                }
    except Exception:
        pass

    return {
        "display_name": clean.title(),
        "city_name": clean.title(),
        "slug": _slugify_pl(clean),
        "lat": None,
        "lon": None,
        "county": "",
        "known_city_id": None,
    }


@st.cache_data(ttl=86400, show_spinner=False)
def resolve_olx_city_id(
    city_name: str,
    slug: str,
    known_city_id: int | None,
    county: str,
    proxy_url: str,
    scrape_do_token: str,
    scraperapi_key: str,
) -> tuple[int | None, bool]:
    if known_city_id:
        return int(known_city_id), True

    # Sprawdź, czy powiat ma wbudowane ID (0 dodatkowych zapytań HTTP!)
    if county and county.lower() in PL_CITIES_DB and PL_CITIES_DB[county.lower()][4]:
        return int(PL_CITIES_DB[county.lower()][4]), False

    if slug:
        resp, _ = smart_olx_get(
            f"https://www.olx.pl/{slug}/",
            is_html=True,
            proxy_url=proxy_url,
            scrape_do_token=scrape_do_token,
            scraperapi_key=scraperapi_key,
        )
        if resp is not None and resp.status_code == 200:
            for pat in (
                r"city_id=(\d+)",
                r'\\?"cityId\\?"\s*:\s*(\d+)',
                r'\\?"city\\?"\s*:\s*\{\s*\\?"id\\?"\s*:\s*(\d+)',
            ):
                m = re.search(pat, resp.text)
                if m:
                    return int(m.group(1)), True

    return None, False


# ==========================================
# PARSER ZAPYTAŃ I GENERATOR LITERÓWEK
# ==========================================
def _to_number(num_str: str, mult_str: str | None) -> int:
    clean = num_str.replace(" ", "").replace(",", ".")
    val = float(clean)
    if mult_str and mult_str.lower().startswith(("tys", "k")):
        val *= 1000
    return int(val)


def _lemmatize_place_token(raw_place: str) -> str:
    low = raw_place.lower().strip()
    for stem, db_key in CITY_STEMS.items():
        if low.startswith(stem) and len(low) <= len(stem) + 4:
            return PL_CITIES_DB[db_key][0]
    if low.endswith("owa") and len(low) > 5:
        return raw_place[:-3] + "ów"
    if low.endswith("owie") and len(low) > 6:
        return raw_place[:-4] + "ów"
    return raw_place


def parse_natural_query(raw: str) -> dict:
    text = raw.strip()
    min_price = None
    max_price = None
    detected_place = ""
    detected_km: int | None = None
    excluded: list[str] = []

    m_rad = re.search(r"\b(?:w\s+promieniu|promień|promien|do)\s*(\d{1,3})\s*km\b", text, re.I)
    if m_rad:
        detected_km = min(150, max(0, int(m_rad.group(1))))
        text = text[:m_rad.start()] + " " + text[m_rad.end():]

    unit_guard = r"(?!\s*(?:cm|mm|m\b|km|gb|tb|cali|cala|lat|dni|r\.|roku|hz|w\b|%))"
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

    for m_ex in re.finditer(r"\bbez\s+([a-ząćęłńóśźż0-9]{3,})", text, re.I):
        excluded.append(m_ex.group(1).lower())
    text = re.sub(r"\bbez\s+[a-ząćęłńóśźż0-9]{3,}", " ", text, flags=re.I)

    for m_minus in re.finditer(r"(?:^|\s)-([a-ząćęłńóśźż0-9]{3,})\b", text, re.I):
        excluded.append(m_minus.group(1).lower())
    text = re.sub(r"(?:^|\s)-[a-ząćęłńóśźż0-9]{3,}\b", " ", text, flags=re.I)

    text = re.sub(r"\b\d{2,3}\s*cm(?:\s*wzrostu)?\b", " ", text, flags=re.I)

    multi_cities = [
        (r"zielon\w+\s+g[óo]r\w+", "Zielona Góra"),
        (r"tarnowski\w+\s+g[óo]r\w+", "Tarnowskie Góry"),
        (r"dąbrow\w+\s+górnicz\w+", "Dąbrowa Górnicza"),
        (r"gorzow\w+\s+wielkopolsk\w+", "Gorzów Wielkopolski"),
        (r"now\w+\s+sącz\w*", "Nowy Sącz"),
        (r"bielsk\w*[- ]biał\w*", "Bielsko-Biała"),
    ]
    for pat, cname in multi_cities:
        if re.search(pat, text, re.I):
            detected_place = cname
            text = re.sub(rf"(?:\b(?:w|we|z|od|blisko|koło|pod|okolicach)\s+)?{pat}", " ", text, flags=re.I)
            break

    if not detected_place:
        m_zip = re.search(r"\b(\d{2}-\d{3})\b", text)
        if m_zip:
            detected_place = m_zip.group(1)
            text = text[:m_zip.start()] + " " + text[m_zip.end():]

    if not detected_place:
        m_prep = re.search(
            r"\b(?:w|we|blisko|koło|kolo|okolicach|okolice|pod|od)\s+([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż-]{3,})\b",
            text,
        )
        if m_prep:
            cand = m_prep.group(1)
            if cand.lower() not in STOPWORDS and cand.lower() not in INFLECTION_MAP:
                detected_place = _lemmatize_place_token(cand)
                text = text[:m_prep.start()] + " " + text[m_prep.end():]

    if not detected_place:
        tokens_raw = text.split()
        kept_tokens = []
        for tok in tokens_raw:
            clean_tok = re.sub(r"[^\wąćęłńóśźżĄĆĘŁŃÓŚŹŻ-]", "", tok).lower()
            matched = False
            if not detected_place and len(clean_tok) >= 4:
                for stem, db_key in CITY_STEMS.items():
                    if clean_tok.startswith(stem) and len(clean_tok) <= len(stem) + 4:
                        detected_place = PL_CITIES_DB[db_key][0]
                        matched = True
                        break
            if not matched:
                kept_tokens.append(tok)
        text = " ".join(kept_tokens)

    words = re.findall(r"[a-zA-Z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻ.+/-]+", text)
    normalized = []
    for w in words:
        wl = w.lower().strip(".,-")
        if not wl or wl in STOPWORDS:
            continue
        normalized.append(INFLECTION_MAP.get(wl, wl))

    final_query = " ".join(normalized).strip() or raw.strip()

    return {
        "query": final_query,
        "min_price": min_price,
        "max_price": max_price,
        "detected_place": detected_place,
        "detected_km": detected_km,
        "excluded": excluded,
    }


def generate_typo_queries(base_query: str) -> list[tuple[str, str, str]]:
    tokens = base_query.split()
    if not tokens:
        return []

    variants: list[tuple[str, str, str]] = []
    for idx, tok in enumerate(tokens):
        tl = tok.lower()
        if tl in PHONETIC_TYPOS:
            for wrong in PHONETIC_TYPOS[tl][:2]:
                new_q = " ".join(tokens[:idx] + [wrong] + tokens[idx + 1:])
                variants.append((new_q, tok, wrong))
            if len(variants) >= 2:
                return variants[:2]

    longest_idx = max(range(len(tokens)), key=lambda i: len(tokens[i]))
    word = tokens[longest_idx]
    if len(word) >= 7 and word.isalpha():
        mid = len(word) // 2
        if word[mid].lower() != word[mid - 1].lower():
            swapped = word[:mid - 1] + word[mid] + word[mid - 1] + word[mid + 1:]
            cand = " ".join(tokens[:longest_idx] + [swapped] + tokens[longest_idx + 1:])
            variants.append((cand, word, swapped))

    return variants[:2]


# ==========================================
# ANALIZA STANU I BŁĘDÓW W TREŚCI OGŁOSZENIA
# ==========================================
NEGATION_PREFIX_RE = re.compile(
    r"\b(?:brak|zero|bez|nie|nigdy\s+nie|żadnych|żadnej|żadnego|ani\s+jednej|ani\s+jednego|woln[yae]\s+od|nie\s+posiada|nie\s+ma)\b",
    re.I,
)
CLAUSE_SPLIT_RE = re.compile(
    r"[.!?;:\n]|,\s*(?:ale|jednak|lecz|choć|chociaż|tylko|natomiast|niestety)\b|\b(?:ale|jednak|lecz|niestety|poza\s+tym)\b",
    re.I,
)


def has_unnegated_match(text: str, pattern: str) -> bool:
    for m in re.finditer(pattern, text, re.I):
        matched_str = m.group(0).lower()
        if matched_str.startswith(("nie ", "brak ", "bez ")):
            return True
        window = text[max(0, m.start() - 42):m.start()]
        clauses = CLAUSE_SPLIT_RE.split(window)
        immediate_prefix = clauses[-1] if clauses else window
        if not NEGATION_PREFIX_RE.search(immediate_prefix):
            return True
    return False


def analyze_listing_condition_and_errors(
    title: str,
    desc: str,
    olx_state_label: str,
    olx_state_code: str,
    photo_count: int,
    account_days: int | None,
    olx_delivery: bool,
    price_val: float | None,
    max_price: int | None,
) -> dict:
    full_text = f"{title} . {desc}"
    title_low = title.lower()
    full_low = full_text.lower()

    hard_defects: list[str] = []
    minor_defects: list[str] = []
    price_traps: list[str] = []
    positives: list[str] = []
    anomalies: list[str] = []

    for pat, label in HARD_DEFECT_RULES:
        if has_unnegated_match(full_text, pat) and label not in hard_defects:
            hard_defects.append(label)

    for pat, label in MINOR_DEFECT_RULES:
        if has_unnegated_match(full_text, pat) and label not in minor_defects:
            minor_defects.append(label)

    for pat, label in PRICE_TRAP_RULES:
        if re.search(pat, full_low, re.I) and label not in price_traps:
            price_traps.append(label)

    if price_val is not None and price_val <= 5.0 and (max_price is None or max_price >= 150):
        price_traps.append("Sztuczna cena wywoławcza 1–5 zł (faktyczna kwota ukryta w opisie lub na telefon)")

    for pat, badge in POSITIVE_SIGNALS:
        if has_unnegated_match(full_text, pat) and badge not in positives:
            positives.append(badge)

    battery_pct: int | None = None
    m_bat = re.search(
        r"(?:kondycja(?:\s+baterii)?|sprawność\s+baterii|battery\s+health)\s*[:=-]?\s*(\d{2,3})\s*%",
        full_low,
    )
    if m_bat:
        val = int(m_bat.group(1))
        if 40 <= val <= 100:
            battery_pct = val
            if val < 80:
                minor_defects.append(f"Zużyta bateria — kondycja {val}% (serwis zaleca wymianę)")
            elif val >= 90:
                positives.append(f"🔋 Bateria {val}%")

    contradiction: str | None = None
    claims_perfect_in_title = bool(
        re.search(r"\b(?:now[yae]|jak\s+now[yae]|stan\s+idealn\w*|igła|fabryczn\w*|10/10)\b", title_low)
        and not re.search(r"\b(?:prawie|nie\s+jest)\b", title_low)
    )
    is_param_new = olx_state_code == "new" or "now" in olx_state_label.lower()
    is_param_damaged = olx_state_code == "damaged" or "uszkodz" in olx_state_label.lower()

    if is_param_new and (hard_defects or minor_defects):
        first_issue = (hard_defects + minor_defects)[0]
        contradiction = f"Parametr OLX mówi „{olx_state_label}”, ale w opisie wykryto: {first_issue}"
        anomalies.append(f"🚨 Sprzeczność stanu: {contradiction}")
    elif claims_perfect_in_title and (hard_defects or minor_defects):
        first_issue = (hard_defects + minor_defects)[0]
        contradiction = f"Tytuł sugeruje stan idealny/nowy, ale opis zawiera wadę: {first_issue}"
        anomalies.append(f"🚨 Sprzeczność z tytułem: {contradiction}")
    elif not is_param_damaged and olx_state_label != "Nie podano" and hard_defects:
        contradiction = f"Oznaczono jako „{olx_state_label}” mimo poważnej usterki w opisie ({hard_defects[0]})"
        anomalies.append(f"🚨 Ukryta usterka w opisie: {contradiction}")

    for pt in price_traps:
        anomalies.append(f"🪤 Pułapka cenowa: {pt}")

    if photo_count == 0:
        anomalies.append("📷 Brak zdjęć przedmiotu w ogłoszeniu")
    elif photo_count == 1:
        anomalies.append("📷 Tylko 1 zdjęcie — poproś o dodatkowe fotografie")

    if len(desc.strip()) < 35:
        anomalies.append("📝 Skrajnie krótki opis (poniżej 35 znaków)")

    if is_param_damaged or hard_defects:
        real_key = "damaged"
    elif minor_defects:
        real_key = "needs_work"
    elif is_param_new or has_unnegated_match(
        full_text,
        r"\bfabrycznie\s+now\w*|\bzafoliowan\w*|\bzaplombowan\w*|\bnieotwieran\w*|\bnieużywan\w*",
    ):
        real_key = "new"
    elif has_unnegated_match(
        full_text,
        r"\bstan\s+idealn\w*|\bjak\s+now\w*|\bstan\s+sklepow\w*|\bigła\b|\b10/10\b|\bzero\s+śladów\b|\bużyt[yae]\s+(?:raz|dwa\s+razy|kilka\s+razy)\b",
    ):
        real_key = "like_new"
    elif has_unnegated_match(
        full_text,
        r"\bstan\s+bardzo\s+dobr\w*|\bstan\s+bdb\b|\bw\s+pełni\s+sprawn\w*|\b100\s*%\s*sprawn\w*|\bzadban\w*",
    ):
        real_key = "very_good"
    else:
        real_key = "good"

    risk_points = 0
    risk_reasons: list[str] = []
    for pat, label, pts in SCAM_RULES:
        if re.search(pat, full_low, re.I):
            risk_points += pts
            risk_reasons.append(label)

    if account_days is not None and account_days < 21:
        risk_points += 2
        risk_reasons.append(f"Bardzo świeże konto sprzedawcy ({account_days} dni)")

    if contradiction:
        risk_points += 1

    quality_score = 80
    quality_score += min(15, photo_count * 3)
    quality_score += 5 if olx_delivery else 0
    quality_score += min(10, len(positives) * 5)
    quality_score -= len(anomalies) * 12
    quality_score -= risk_points * 15
    quality_score = max(5, min(100, quality_score))

    cond_label, cond_rank = CONDITION_META[real_key]

    return {
        "real_state_key": real_key,
        "real_state_label": cond_label,
        "real_state_rank": cond_rank,
        "hard_defects": hard_defects,
        "minor_defects": minor_defects,
        "price_traps": price_traps,
        "positives": positives,
        "battery_pct": battery_pct,
        "contradiction": contradiction,
        "anomalies": anomalies,
        "risk_points": risk_points,
        "risk_reasons": risk_reasons,
        "quality_score": quality_score,
    }


# ==========================================
# POBIERANIE DANYCH Z OLX (API + FALLBACK HTML + RELAY)
# ==========================================
@st.cache_data(ttl=600, show_spinner=False)
def fetch_olx_offers(
    query: str,
    min_price: int | None,
    max_price: int | None,
    city_id: int | None,
    city_slug: str,
    olx_dist_km: int,
    proxy_url: str,
    scrape_do_token: str,
    scraperapi_key: str,
) -> tuple[list[dict], str | None, str]:
    api_url = "https://www.olx.pl/api/v1/offers/"
    params: dict[str, str | int] = {"query": query, "offset": 0, "limit": 50}

    if min_price:
        params["filter_float_price:from"] = int(min_price)
    if max_price:
        params["filter_float_price:to"] = int(max_price)
    if city_id:
        params["city_id"] = int(city_id)
        if olx_dist_km > 0:
            params["dist"] = int(olx_dist_km)

    try:
        # 1. Próba przez JSON API (z automatycznym użyciem bramki przy 403, jeśli podano token)
        resp, mode = smart_olx_get(
            api_url,
            params=params,
            is_html=False,
            proxy_url=proxy_url,
            scrape_do_token=scrape_do_token,
            scraperapi_key=scraperapi_key,
        )

        if resp is not None and resp.status_code == 200:
            payload = resp.json()
            meta = payload.get("metadata") or {}

            total_el = meta.get("total_elements")
            vis_el = meta.get("visible_total_count")
            if (total_el is not None and int(total_el) == 0) or (vis_el is not None and int(vis_el) == 0):
                return [], None, mode

            suggestion = meta.get("search_suggestion")
            if isinstance(suggestion, dict):
                sug_type = str(suggestion.get("type") or "").lower()
                changes = suggestion.get("changes") or {}
                if sug_type in ("no_results", "empty", "fallback", "extended_distance"):
                    return [], None, mode
                if isinstance(changes, dict) and ("query" in changes or "city_id" in changes):
                    return [], None, mode

            batch = payload.get("data") or []
            return batch, None, mode

        # 2. Warstwa 2: Fallback do strony HTML (window.__PRERENDERED_STATE__)
        q_slug = quote(query.strip().replace(" ", "-"))
        loc_part = f"{city_slug}/" if city_slug else "oferty/"
        html_url = f"https://www.olx.pl/{loc_part}q-{q_slug}/"
        html_params: dict[str, str | int] = {}
        if min_price:
            html_params["search[filter_float_price:from]"] = int(min_price)
        if max_price:
            html_params["search[filter_float_price:to]"] = int(max_price)
        if city_slug and olx_dist_km > 0:
            html_params["search[dist]"] = int(olx_dist_km)

        html_resp, html_mode = smart_olx_get(
            html_url,
            params=html_params or None,
            is_html=True,
            proxy_url=proxy_url,
            scrape_do_token=scrape_do_token,
            scraperapi_key=scraperapi_key,
        )
        if html_resp is not None and html_resp.status_code == 200:
            extracted = extract_offers_from_html_state(html_resp.text)
            return extracted, None, f"html_{html_mode}"

        code = resp.status_code if resp is not None else "brak odpowiedzi"
        if code == 403:
            cffi_note = (
                "Biblioteka `curl_cffi` jest aktywna, więc zapora Amazon CloudFront zablokowała bezpośrednio amerykański adres IP serwera Streamlit Cloud."
                if HAS_CURL_CFFI
                else "UWAGA: Biblioteka `curl_cffi` NIE jest zainstalowana w kontenerze! Kliknij 'Manage app -> Reboot app' w Streamlit Cloud."
            )
            return (
                [],
                f"OLX zablokował adres IP serwera (HTTP 403). {cffi_note} "
                "Rozwiń sekcję '🛡️ Obejście błędu 403' w lewym pasku bocznym i wklej darmowy token Scrape.do (0 zł, bez karty), aby odblokować ruch na stałe.",
                "blocked_403",
            )
        return [], f"OLX odrzucił zapytanie (kod HTTP {code}). Spróbuj ponownie za chwilę.", "error"
    except Exception as exc:
        return [], f"Błąd połączenia z OLX: {exc}", "exception"


def _parse_iso_days(iso_str: str) -> int | None:
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return max(0, (datetime.now(timezone.utc) - dt).days)
    except Exception:
        return None


def build_scored_dataset(
    main_raw: list[dict],
    typo_batches: list[tuple[str, str, str, list[dict]]],
    query: str,
    min_price: int | None,
    max_price: int | None,
    excluded_words: list[str],
    geo_info: dict | None,
    user_radius_km: int,
) -> tuple[list[dict], float | None, int]:
    q_low = query.lower()
    user_wants_broken = any(w in q_low for w in ("uszkodzon", "na części", "na czesci"))
    user_wants_free_or_swap = any(w in q_low for w in ("za darmo", "oddam", "zamiana", "zamienię"))

    combined: list[tuple[dict, str | None, tuple[str, str] | None]] = [(it, None, None) for it in main_raw]
    seen_ids = {it.get("id") for it in main_raw if it.get("id")}

    for typo_q, orig_w, wrong_w, t_items in typo_batches:
        for it in t_items:
            oid = it.get("id")
            if oid and oid not in seen_ids:
                seen_ids.add(oid)
                combined.append((it, typo_q, (orig_w, wrong_w)))

    ref_lat = geo_info["lat"] if geo_info else None
    ref_lon = geo_info["lon"] if geo_info else None
    target_city_folded = _fold_pl(geo_info["city_name"]) if geo_info else ""

    parsed_offers: list[dict] = []
    rejected_irrelevant_count = 0

    for item, typo_source, typo_pair in combined:
        title = (item.get("title") or "").strip()
        if not title:
            rejected_irrelevant_count += 1
            continue

        desc_html = item.get("description") or ""
        desc_clean = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", desc_html)).strip()
        full_low = f"{title} {desc_clean}".lower()

        if any(ex in full_low for ex in excluded_words):
            continue

        url = item.get("url") or ""
        if url.startswith("/"):
            url = f"https://www.olx.pl{url}"

        price_val: float | None = None
        price_label = "Brak ceny"
        negotiable = False
        olx_state_label = "Nie podano"
        olx_state_code = ""
        has_salary_param = False

        for p in item.get("params") or []:
            k = p.get("key")
            v = p.get("value")
            if k == "salary":
                has_salary_param = True
            elif k == "price" and isinstance(v, dict):
                raw_v = v.get("value")
                curr = v.get("currency", "PLN")
                if isinstance(raw_v, (int, float)) and raw_v > 0:
                    price_val = float(raw_v) * (4.3 if curr == "EUR" else 1.0)
                price_label = v.get("label") or (f"{int(raw_v)} {curr}" if raw_v else "Zamiana / Za darmo")
                negotiable = bool(v.get("negotiable", False))
            elif k == "state" and isinstance(v, dict):
                olx_state_label = v.get("label") or "Nie podano"
                olx_state_code = str(v.get("key") or "").lower()

        # 1. TWARDY STRAŻNIK TRAFNOŚCI PRZEDMIOTU
        if not is_offer_relevant(
            title=title,
            desc=desc_clean,
            url=url,
            has_salary_param=has_salary_param,
            active_query=query,
            typo_info=typo_pair,
        ):
            rejected_irrelevant_count += 1
            continue

        # 2. TWARDA WERYFIKACJA CENY
        if not user_wants_free_or_swap and (price_val is None or price_val <= 0):
            rejected_irrelevant_count += 1
            continue
        if min_price is not None and (price_val is None or price_val < min_price):
            rejected_irrelevant_count += 1
            continue
        if max_price is not None and (price_val is None or price_val > max_price):
            rejected_irrelevant_count += 1
            continue

        # 3. TWARDA WERYFIKACJA LOKALIZACJI I DYSTANSU W KM
        loc = item.get("location") or {}
        c_name = (loc.get("city") or {}).get("name") or "Polska"
        c_folded = _fold_pl(c_name)
        d_name = (loc.get("district") or {}).get("name") or ""
        r_name = (loc.get("region") or {}).get("name") or ""

        map_obj = item.get("map") or {}
        item_lat = float(map_obj["lat"]) if map_obj.get("lat") is not None else None
        item_lon = float(map_obj["lon"]) if map_obj.get("lon") is not None else None
        pin_blur_radius = int(map_obj.get("radius") or 0)

        dist_km: float | None = None
        if geo_info:
            if ref_lat is not None and ref_lon is not None and item_lat is not None and item_lon is not None:
                dist_km = round(haversine_km(ref_lat, ref_lon, item_lat, item_lon), 1)
                if user_radius_km == 0:
                    if c_folded != target_city_folded:
                        rejected_irrelevant_count += 1
                        continue
                elif dist_km > user_radius_km + 0.8:
                    rejected_irrelevant_count += 1
                    continue
            else:
                if c_folded != target_city_folded:
                    rejected_irrelevant_count += 1
                    continue

        full_location_str = c_name
        if d_name:
            full_location_str += f", {d_name}"
        if r_name:
            full_location_str += f" ({r_name})"

        photos = item.get("photos") or []
        photo_count = len(photos)
        img_url = ""
        if photos and isinstance(photos[0], dict):
            raw_link = photos[0].get("link") or ""
            if raw_link:
                img_url = raw_link.replace("{width}", "500").replace("{height}", "360")

        user_obj = item.get("user") or {}
        account_days = _parse_iso_days(user_obj.get("created") or "")
        listed_days = _parse_iso_days(item.get("created_time") or "")
        olx_delivery = bool(((item.get("delivery") or {}).get("rock") or {}).get("active", False))
        is_business = bool(item.get("business", False))

        audit = analyze_listing_condition_and_errors(
            title=title,
            desc=desc_clean,
            olx_state_label=olx_state_label,
            olx_state_code=olx_state_code,
            photo_count=photo_count,
            account_days=account_days,
            olx_delivery=olx_delivery,
            price_val=price_val,
            max_price=max_price,
        )

        if typo_source:
            audit["anomalies"].insert(0, f"🔤 Literówka sprzedawcy w tytule (znaleziono pod frazą: „{typo_source}”)")

        exclude_from_median = (
            bool(audit["price_traps"])
            or (not user_wants_broken and audit["real_state_key"] == "damaged")
        )

        parsed_offers.append({
            "id": item.get("id"),
            "title": title,
            "desc": desc_clean,
            "url": url,
            "img_url": img_url,
            "photo_count": photo_count,
            "price_val": price_val,
            "price_label": price_label,
            "negotiable": negotiable,
            "olx_state_label": olx_state_label,
            "city": c_name,
            "district": d_name,
            "region": r_name,
            "full_location": full_location_str,
            "lat": item_lat,
            "lon": item_lon,
            "pin_blur_radius": pin_blur_radius,
            "dist_km": dist_km,
            "account_days": account_days,
            "listed_days": listed_days,
            "olx_delivery": olx_delivery,
            "is_business": is_business,
            "typo_source": typo_source,
            "exclude_from_median": exclude_from_median,
            **audit,
        })

    clean_prices = [
        o["price_val"]
        for o in parsed_offers
        if o["price_val"] is not None and not o["exclude_from_median"]
    ]

    market_median: float | None = None
    if len(clean_prices) >= 3:
        s = pd.Series(clean_prices, dtype=float)
        raw_med = float(s.median())
        if len(s) >= 6:
            q1, q3 = float(s.quantile(0.25)), float(s.quantile(0.75))
            iqr = q3 - q1
            low_b = max(q1 - 1.5 * iqr, raw_med * 0.30)
            high_b = q3 + 1.5 * iqr
            trimmed = s[(s >= low_b) & (s <= high_b)]
            market_median = float(trimmed.median()) if not trimmed.empty else raw_med
        else:
            market_median = raw_med

    for o in parsed_offers:
        pv = o["price_val"]
        o["deal_tier"] = "neutral"
        o["deal_badge"] = "⚖️ Cena rynkowa"
        o["savings_pln"] = 0
        o["underpriced_gem"] = False

        if o["price_traps"]:
            o["deal_tier"] = "trap"
            o["deal_badge"] = "🪤 Pułapka cenowa w opisie"
        elif not user_wants_broken and o["real_state_key"] == "damaged":
            o["deal_tier"] = "junk"
            o["deal_badge"] = "🛠️ Egzemplarz uszkodzony"
        elif pv is not None and market_median and market_median > 0:
            ratio = pv / market_median
            diff = int(round(market_median - pv))
            pct = int(round((1.0 - ratio) * 100))

            if ratio < 0.42 and not o["olx_delivery"]:
                o["risk_points"] += 2
                o["risk_reasons"].append("Podejrzanie niska cena (poniżej 42% rynku) bez Przesyłki OLX")

            if ratio <= 0.80 and o["risk_points"] < 3:
                o["deal_tier"] = "hot"
                o["deal_badge"] = f"🔥 Super okazja (-{pct}% | ~{diff} zł taniej)"
                o["savings_pln"] = diff
                if o["real_state_key"] in ("new", "like_new", "very_good") and not o["contradiction"]:
                    o["underpriced_gem"] = True
            elif ratio <= 0.91 and o["risk_points"] < 3:
                o["deal_tier"] = "good"
                o["deal_badge"] = f"✅ Dobra cena (-{pct}%)"
                o["savings_pln"] = diff
            elif ratio >= 1.18:
                o["deal_tier"] = "overpriced"
                o["deal_badge"] = f"🚩 Zawyżona (+{abs(pct)}%)"

        if o["risk_points"] >= 3:
            o["trust_tier"] = "high_risk"
            o["trust_badge"] = "🚨 Wysokie ryzyko"
        elif o["risk_points"] >= 1 or o["contradiction"]:
            o["trust_tier"] = "warn"
            o["trust_badge"] = "⚠️ Sprawdź uwagi w audycie"
        else:
            o["trust_tier"] = "safe"
            acc_years = (o["account_days"] // 365) if o["account_days"] else 0
            o["trust_badge"] = f"🛡️ Bezpiecznie ({acc_years}+ lat)" if acc_years >= 2 else "🛡️ Spójne ogłoszenie"

    return parsed_offers, market_median, rejected_irrelevant_count


# ==========================================
# INTERFEJS UŻYTKOWNIKA (STREAMLIT)
# ==========================================
st.title("🎯 SmartOLX 2.2 — Audyt Stanu, Trafności i Lokalizacji")
st.caption(
    "Wyszukiwarka blokuje losowe ogłoszenia zastępcze z OLX, rozpoznaje rzeczywisty stan z pełnego opisu "
    "oraz wylicza dokładny dystans w kilometrach od wybranego miejsca."
)

if "search_input" not in st.session_state:
    st.session_state.search_input = ""
if "place_input" not in st.session_state:
    st.session_state.place_input = ""
if "radius_input" not in st.session_state:
    st.session_state.radius_input = 25


def apply_preset(q_text: str, place_text: str, km_val: int):
    st.session_state.search_input = q_text
    st.session_state.place_input = place_text
    st.session_state.radius_input = km_val


p_cols = st.columns(3)
p_cols[0].button(
    "🚴 Rower szosowy • Kraków +30 km",
    on_click=apply_preset,
    args=("Szukam roweru szosowego Shimano do 3500 zł", "Kraków", 30),
    use_container_width=True,
)
p_cols[1].button(
    "📱 iPhone 13 Pro • Katowice +20 km",
    on_click=apply_preset,
    args=("iPhone 13 Pro od 1400 do 2500 zł", "Katowice", 20),
    use_container_width=True,
)
p_cols[2].button(
    "💻 ThinkPad T14 • Warszawa +15 km",
    on_click=apply_preset,
    args=("Laptop ThinkPad T14 do 2,5 tys", "Warszawa", 15),
    use_container_width=True,
)

s_col1, s_col2, s_col3 = st.columns([5, 3, 2])
user_query = s_col1.text_input(
    "🔍 Czego szukasz? (możesz wpisać całe zdanie z budżetem)",
    key="search_input",
    placeholder="np. ekspres ciśnieniowy do 1200 zł bez uszkodzeń...",
)
manual_place = s_col2.text_input(
    "📍 Miejscowość, dzielnica lub kod pocztowy",
    key="place_input",
    placeholder="np. Katowice, Mikołów, 40-001 (puste = cała Polska)",
)
selected_km = s_col3.select_slider(
    "📏 Promień (km)",
    options=USER_RADII_OPTIONS,
    key="radius_input",
)

# Domyślnie wyłączone, aby pojedyncze wyszukiwanie wykonywało tylko 1 strzał HTTP (mniejsze ryzyko blokady 403)
enable_typo_hunter = st.toggle(
    "🔤 Łowca literówek sprzedawców (szukaj też błędów pisowni w tytułach)",
    value=False,
    help="Sprawdza najczęstsze literówki (np. 'szimano', 'ajfon', 'kercher') i akceptuje ofertę wyłącznie wtedy, gdy ten błąd faktycznie jest w tytule.",
)

# Pobieranie opcjonalnych kluczy anty-403 ze Streamlit Secrets
secret_scrape_do = _get_secret("SCRAPE_DO_TOKEN")
secret_scraperapi = _get_secret("SCRAPERAPI_KEY")
secret_proxy = _get_secret("PROXY_URL")

with st.sidebar:
    st.header("⚙️ Filtry analizy i stanu")
    allowed_states = st.multiselect(
        "Rozpoznany stan rzeczywisty",
        options=list(CONDITION_META.keys()),
        default=["new", "like_new", "very_good", "good", "needs_work"],
        format_func=lambda k: CONDITION_META[k][0],
    )
    hide_traps = st.checkbox("Ukryj pułapki cenowe (leasing, 1 zł, wynajem)", value=True)
    hide_contradictions = st.checkbox("Ukryj ogłoszenia ze sprzecznością stanu 🚨", value=False)
    only_deals = st.checkbox("Tylko okazje cenowe (🔥 / ✅)", value=False)
    only_typos_or_gems = st.checkbox("Tylko błędy sprzedawców (literówki / niedoszacowane)", value=False)
    hide_business = st.checkbox("Ukryj firmy / handlarzy (tylko prywatne)", value=False)
    only_delivery = st.checkbox("Tylko z Przesyłką OLX 📦", value=False)

    sort_mode = st.selectbox(
        "Sortowanie wyników",
        [
            "Najbardziej opłacalne (Deal Score)",
            "Najbliżej wybranego miejsca (w km)",
            "Najlepszy rozpoznany stan",
            "Cena: od najniższej",
            "Cena: od najwyższej",
            "Najdłużej wiszące (łatwa negocjacja)",
        ],
    )

    st.divider()
    with st.expander("🛡️ Obejście błędu 403 (Streamlit Cloud)", expanded=False):
        st.caption(
            "Jeśli OLX blokuje amerykańskie IP serwera Streamlit, wklej tu darmowy token z **scrape.do** "
            "(1000 zapytań/mies. za 0 zł bez karty) lub zapisz go na stałe w **Streamlit Secrets** jako `SCRAPE_DO_TOKEN`."
        )
        ui_scrape_do = st.text_input("Darmowy token Scrape.do", value="", type="password")
        ui_proxy = st.text_input("Lub własne Proxy (http://...)", value="", type="password")

    cffi_status = "✅ curl_cffi aktywne" if HAS_CURL_CFFI else "❌ Brak curl_cffi (zrób Reboot app!)"
    relay_status = "✅ Bramka anty-403 gotowa" if (secret_scrape_do or ui_scrape_do or secret_scraperapi) else "⚪ Tryb bezpośredni"
    st.caption(f"Silnik TLS: {cffi_status}\nPołączenie: {relay_status}")

active_scrape_do = ui_scrape_do.strip() or secret_scrape_do
active_proxy = ui_proxy.strip() or secret_proxy
active_scraperapi = secret_scraperapi

if user_query.strip():
    parsed = parse_natural_query(user_query)
    q_sig = hashlib.md5(user_query.strip().lower().encode("utf-8")).hexdigest()[:8]

    effective_place = manual_place.strip() or parsed["detected_place"]
    effective_km = parsed["detected_km"] if (parsed["detected_km"] is not None and not manual_place.strip()) else selected_km

    with st.expander("🧠 Parametry zapytania i ręczna korekta budżetu", expanded=False):
        e1, e2, e3 = st.columns(3)
        q_override = e1.text_input("Oczyszczona fraza dla OLX", value=parsed["query"], key=f"q_{q_sig}")
        min_override = e2.number_input("Cena minimalna (zł)", value=parsed["min_price"] or 0, step=100, key=f"min_{q_sig}")
        max_override = e3.number_input("Cena maksymalna (zł)", value=parsed["max_price"] or 0, step=100, key=f"max_{q_sig}")

    active_query = q_override.strip() or parsed["query"]
    active_min = int(min_override) if min_override > 0 else None
    active_max = int(max_override) if max_override > 0 else None

    geo_info = geocode_polish_place(effective_place) if effective_place else None
    city_id: int | None = None
    olx_api_dist = 0

    if geo_info:
        city_id, is_exact_city = resolve_olx_city_id(
            city_name=geo_info["city_name"],
            slug=geo_info["slug"],
            known_city_id=geo_info.get("known_city_id"),
            county=geo_info.get("county", ""),
            proxy_url=active_proxy,
            scrape_do_token=active_scrape_do,
            scraperapi_key=active_scraperapi,
        )
        padded_km = effective_km if is_exact_city else min(100, effective_km + 20)
        olx_api_dist = next_olx_radius(padded_km)

    typo_specs = generate_typo_queries(active_query) if enable_typo_hunter else []

    info_pills = [f"🔍 **Fraza:** `{active_query}`"]
    if typo_specs:
        info_pills.append(f"🔤 **Sprawdzane literówki:** `{', '.join(t[0] for t in typo_specs)}`")
    if active_min or active_max:
        info_pills.append(f"💰 **Budżet:** `{active_min or 0} – {active_max or '∞'} zł`")
    if geo_info:
        km_txt = "tylko wybrane miasto" if effective_km == 0 else f"+{effective_km} km"
        info_pills.append(f"📍 **Obszar:** `{geo_info['display_name']} ({km_txt})`")
    else:
        info_pills.append("📍 **Obszar:** `Cała Polska`")
    st.markdown(" &nbsp;•&nbsp; ".join(info_pills))

    with st.spinner("Pobieram ogłoszenia i weryfikuję zgodność przedmiotów z zapytaniem..."):
        main_raw, err, conn_mode = fetch_olx_offers(
            query=active_query,
            min_price=active_min,
            max_price=active_max,
            city_id=city_id,
            city_slug=geo_info["slug"] if geo_info else "",
            olx_dist_km=olx_api_dist,
            proxy_url=active_proxy,
            scrape_do_token=active_scrape_do,
            scraperapi_key=active_scraperapi,
        )

        typo_batches: list[tuple[str, str, str, list[dict]]] = []
        if not err and typo_specs:
            for typo_q, orig_w, wrong_w in typo_specs:
                time.sleep(0.35)
                t_items, _, _ = fetch_olx_offers(
                    query=typo_q,
                    min_price=active_min,
                    max_price=active_max,
                    city_id=city_id,
                    city_slug=geo_info["slug"] if geo_info else "",
                    olx_dist_km=olx_api_dist,
                    proxy_url=active_proxy,
                    scrape_do_token=active_scrape_do,
                    scraperapi_key=active_scraperapi,
                )
                if t_items:
                    typo_batches.append((typo_q, orig_w, wrong_w, t_items))

    if err:
        st.error(err)
    else:
        all_offers, market_med, rejected_junk = build_scored_dataset(
            main_raw=main_raw,
            typo_batches=typo_batches,
            query=active_query,
            min_price=active_min,
            max_price=active_max,
            excluded_words=parsed["excluded"],
            geo_info=geo_info,
            user_radius_km=effective_km,
        )

        if not all_offers:
            with st.container(border=True):
                st.warning("🚫 **Brak ofert** — nie znaleziono odpowiedniego przedmiotu w zadanym obszarze i budżecie.")
                if rejected_junk > 0:
                    st.caption(
                        f"🛡️ Strażnik trafności zablokował **{rejected_junk}** niepowiązanych ogłoszeń zastępczych z OLX "
                        "(przypadkowych rzeczy z miasta, akcesoriów lub ofert spoza widełek cenowych)."
                    )
                st.markdown(
                    "**Co możesz zrobić?** Zwiększ promień kilometrów, podnieś maksymalny budżet lub wpisz krótszą nazwę modelu."
                )
        else:
            filtered: list[dict] = []
            for o in all_offers:
                if o["real_state_key"] not in allowed_states:
                    continue
                if hide_traps and bool(o["price_traps"]):
                    continue
                if hide_contradictions and o["contradiction"]:
                    continue
                if only_deals and o["deal_tier"] not in ("hot", "good"):
                    continue
                if only_typos_or_gems and not (o["typo_source"] or o["underpriced_gem"]):
                    continue
                if hide_business and o["is_business"]:
                    continue
                if only_delivery and not o["olx_delivery"]:
                    continue
                filtered.append(o)

            if not filtered:
                st.warning(
                    f"🚫 **Brak ofert po nałożeniu filtrów bocznych** (znaleziono {len(all_offers)} pasujących przedmiotów, "
                    "ale zostały odfiltrowane np. jako uszkodzone lub pułapki cenowe — zmień ustawienia w pasku po lewej)."
                )
            else:
                if sort_mode == "Najbardziej opłacalne (Deal Score)":
                    t_rank = {"hot": 0, "good": 1, "neutral": 2, "overpriced": 3, "trap": 4, "junk": 5}
                    filtered.sort(key=lambda x: (t_rank.get(x["deal_tier"], 9), -x["savings_pln"]))
                elif sort_mode == "Najbliżej wybranego miejsca (w km)":
                    filtered.sort(key=lambda x: (x["dist_km"] is None, x["dist_km"] if x["dist_km"] is not None else 9999.0))
                elif sort_mode == "Najlepszy rozpoznany stan":
                    filtered.sort(key=lambda x: (x["real_state_rank"], x["price_val"] or 999999))
                elif sort_mode == "Cena: od najniższej":
                    filtered.sort(key=lambda x: (x["price_val"] is None, x["price_val"] or 0))
                elif sort_mode == "Cena: od najwyższej":
                    filtered.sort(key=lambda x: (x["price_val"] is None, -(x["price_val"] or 0)))
                elif sort_mode == "Najdłużej wiszące (łatwa negocjacja)":
                    filtered.sort(key=lambda x: -(x["listed_days"] or 0))

                hot_count = sum(1 for o in filtered if o["deal_tier"] in ("hot", "good"))
                typo_found_count = sum(1 for o in filtered if o["typo_source"])
                contradiction_count = sum(1 for o in all_offers if o["contradiction"] or o["price_traps"])

                k1, k2, k3, k4 = st.columns(4)
                k1.metric("Trafne oferty", f"{len(filtered)} szt.")
                k2.metric("Mediana rynkowa (czysta)", f"{int(market_med)} zł" if market_med else "Za mało ofert")
                k3.metric("Okazje cenowe / Literówki", f"{hot_count} 🔥 / {typo_found_count} 🔤")
                k4.metric("Sprzeczności / Odrzucone śmieci", f"{contradiction_count} 🚨 / {rejected_junk} 🛡️")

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
                        st.info(f"☕ Znalazłeś **{hot_count}** ofert poniżej mediany. Możesz [wesprzeć rozwój narzędzia kawą]({BUY_COFFEE_URL}).")

                tab_list, tab_map, tab_audit = st.tabs([
                    f"📋 Lista ofert ({len(filtered)})",
                    "🗺️ Mapa przedmiotów i odległości",
                    f"🔬 Raport błędów w ogłoszeniach ({len(all_offers)} trafnych)",
                ])

                with tab_list:
                    cols = st.columns(3)
                    deal_styles = {
                        "hot": "rgba(22, 163, 74, 0.18); color: #22c55e; border: 1px solid rgba(34,197,94,0.45);",
                        "good": "rgba(13, 148, 136, 0.18); color: #2dd4bf; border: 1px solid rgba(45,212,191,0.45);",
                        "neutral": "rgba(148, 163, 184, 0.16); color: inherit; border: 1px solid rgba(148,163,184,0.3);",
                        "overpriced": "rgba(220, 38, 38, 0.16); color: #f87171; border: 1px solid rgba(248,113,113,0.4);",
                        "trap": "rgba(249, 115, 22, 0.20); color: #fb923c; border: 1px solid rgba(251,146,60,0.5);",
                        "junk": "rgba(234, 179, 8, 0.16); color: #facc15; border: 1px solid rgba(250,204,21,0.4);",
                    }

                    for idx, offer in enumerate(filtered):
                        with cols[idx % 3]:
                            with st.container(border=True):
                                if offer["img_url"]:
                                    safe_img = html.escape(offer["img_url"], quote=True)
                                    st.markdown(
                                        f'<img src="{safe_img}" loading="lazy" style="width:100%;height:185px;object-fit:cover;border-radius:8px;margin-bottom:8px;">',
                                        unsafe_allow_html=True,
                                    )
                                else:
                                    st.markdown(
                                        '<div style="width:100%;height:185px;border-radius:8px;background:rgba(148,163,184,0.12);display:flex;align-items:center;justify-content:center;margin-bottom:8px;font-size:14px;opacity:0.7;">📷 Brak zdjęcia w ogłoszeniu</div>',
                                        unsafe_allow_html=True,
                                    )

                                d_style = deal_styles.get(offer["deal_tier"], deal_styles["neutral"])
                                badges_html = (
                                    f'<span style="display:inline-block;padding:3px 9px;border-radius:6px;font-size:12px;font-weight:600;margin-right:5px;margin-bottom:5px;background:{d_style}">'
                                    f'{html.escape(offer["deal_badge"])}</span>'
                                )
                                if offer["typo_source"]:
                                    badges_html += (
                                        '<span style="display:inline-block;padding:3px 8px;border-radius:6px;font-size:12px;font-weight:600;margin-bottom:5px;background:rgba(168,85,247,0.2);color:#c084fc;border:1px solid rgba(192,132,252,0.45);">'
                                        '🔤 Literówka</span>'
                                    )
                                st.markdown(badges_html, unsafe_allow_html=True)

                                st.markdown(
                                    f'<div style="font-weight:600;font-size:15px;line-height:1.35;height:2.7em;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;margin-bottom:4px;">{html.escape(offer["title"])}</div>',
                                    unsafe_allow_html=True,
                                )

                                neg_txt = " *(do negocjacji)*" if offer["negotiable"] else ""
                                st.markdown(f"### {html.escape(offer['price_label'])}{neg_txt}")

                                st.markdown(
                                    f"**Stan z analizy:** {offer['real_state_label']} &nbsp;*(OLX: {html.escape(offer['olx_state_label'])})*"
                                )
                                if offer["contradiction"]:
                                    st.error(f"🚨 {offer['contradiction']}")

                                dist_str = f" • **📏 {offer['dist_km']} km**" if offer["dist_km"] is not None else ""
                                deliv_str = " • 📦 Przesyłka OLX" if offer["olx_delivery"] else ""
                                st.caption(f"📍 {offer['full_location']}{dist_str}{deliv_str}")

                                meta_notes = [offer["trust_badge"], f"Rzetelność: {offer['quality_score']}/100"]
                                if offer["listed_days"] is not None and offer["listed_days"] >= 30:
                                    meta_notes.append(f"💡 Wisi {offer['listed_days']} dni")
                                st.caption(" | ".join(meta_notes))

                                with st.expander("🔬 Szczegółowy audyt stanu i błędów"):
                                    if offer["positives"]:
                                        st.markdown("**Zalety z opisu:** " + " • ".join(offer["positives"]))
                                    if offer["hard_defects"] or offer["minor_defects"]:
                                        all_defs = offer["hard_defects"] + offer["minor_defects"]
                                        st.warning("**Wykryte wady / braki:**\n- " + "\n- ".join(all_defs))
                                    if offer["anomalies"]:
                                        st.info("**Wykryte anomalie ogłoszenia:**\n- " + "\n- ".join(offer["anomalies"]))
                                    if offer["risk_reasons"]:
                                        st.error("**Ostrzeżenia bezpieczeństwa:**\n- " + "\n- ".join(offer["risk_reasons"]))
                                    if not (offer["hard_defects"] or offer["minor_defects"] or offer["anomalies"] or offer["risk_reasons"]):
                                        st.success("Brak wykrytych sprzeczności, ukrytych usterek ani podejrzanych fraz.")

                                    if offer["lat"] and offer["lon"]:
                                        gmaps_url = f"https://www.google.com/maps/search/?api=1&query={offer['lat']},{offer['lon']}"
                                        blur_note = "dokładny punkt" if offer["pin_blur_radius"] == 0 else f"obszar przybliżony ±{offer['pin_blur_radius']} m"
                                        st.markdown(f"🗺️ [Otwórz okolicę przedmiotu w Google Maps]({gmaps_url}) *({blur_note})*")

                                    snippet = offer["desc"][:420] + ("..." if len(offer["desc"]) > 420 else "")
                                    st.write(snippet or "Brak opisu tekstowego.")

                                st.link_button("Zobacz ofertę na OLX ↗", offer["url"], use_container_width=True)

                with tab_map:
                    geo_offers = [o for o in filtered if o["lat"] is not None and o["lon"] is not None]
                    if not geo_offers:
                        st.info("Brak współrzędnych GPS w aktualnie przefiltrowanych ofertach.")
                    else:
                        st.markdown(
                            "🟢 **Zielone punkty:** okazje cenowe &nbsp;|&nbsp; "
                            "🔵 **Niebieskie:** ceny rynkowe &nbsp;|&nbsp; "
                            "🔴 **Czerwone:** podwyższone ryzyko lub sprzeczność stanu"
                        )
                        map_rows = []
                        for o in geo_offers:
                            if o["trust_tier"] == "high_risk" or o["contradiction"]:
                                col_hex = "#ef4444"
                            elif o["deal_tier"] in ("hot", "good"):
                                col_hex = "#22c55e"
                            else:
                                col_hex = "#3b82f6"
                            map_rows.append({
                                "lat": o["lat"],
                                "lon": o["lon"],
                                "color": col_hex,
                                "size": 180,
                            })

                        df_map = pd.DataFrame(map_rows)
                        try:
                            st.map(df_map, latitude="lat", longitude="lon", color="color", size="size")
                        except Exception:
                            st.map(df_map[["lat", "lon"]])

                        table_rows = [
                            {
                                "Odległość (km)": o["dist_km"] if o["dist_km"] is not None else None,
                                "Lokalizacja (Miasto / Dzielnica)": o["full_location"],
                                "Tytuł": o["title"],
                                "Cena": o["price_label"],
                                "Rozpoznany stan": o["real_state_label"],
                                "Ocena ceny": o["deal_badge"],
                                "Link": o["url"],
                            }
                            for o in sorted(geo_offers, key=lambda x: (x["dist_km"] is None, x["dist_km"] or 0))
                        ]
                        st.dataframe(
                            pd.DataFrame(table_rows),
                            column_config={"Link": st.column_config.LinkColumn("Ogłoszenie OLX")},
                            use_container_width=True,
                            hide_index=True,
                        )

                with tab_audit:
                    c_good_err, c_bad_err = st.columns(2)

                    with c_good_err:
                        st.subheader("💎 Błędy na Twoją korzyść (Okazje)")
                        st.caption("Trafne ogłoszenia z literówką w tytule lub pełnosprawne sztuki znacznie poniżej rynku.")
                        buyer_gems = [o for o in all_offers if o["typo_source"] or o["underpriced_gem"]]
                        if not buyer_gems:
                            st.write("Brak wykrytych literówek lub mocnych niedoszacowań w tym wyszukiwaniu.")
                        for g in buyer_gems:
                            with st.container(border=True):
                                reason = (
                                    f"🔤 Literówka sprzedawcy („{g['typo_source']}”)"
                                    if g["typo_source"]
                                    else "📉 Niska wycena pełnosprawnego przedmiotu"
                                )
                                st.markdown(f"**{html.escape(g['title'])}** — `{g['price_label']}`")
                                st.caption(f"{reason} • {g['real_state_label']} • 📍 {g['full_location']}")
                                st.link_button("Otwórz okazję ↗", g["url"])

                    with c_bad_err:
                        st.subheader("🚨 Wykryte sprzeczności i pułapki")
                        st.caption("Ogłoszenia, w których opis przeczy deklarowanemu stanowi lub cena jest przynętą.")
                        traps_list = [o for o in all_offers if o["contradiction"] or o["price_traps"] or o["hard_defects"]]
                        if not traps_list:
                            st.write("Nie wykryto sprzeczności ani pułapek cenowych w pobranej puli.")
                        for t in traps_list[:15]:
                            with st.container(border=True):
                                st.markdown(f"**{html.escape(t['title'])}** — `{t['price_label']}` *(OLX: {t['olx_state_label']})*")
                                issues = []
                                if t["contradiction"]:
                                    issues.append(t["contradiction"])
                                issues.extend(t["price_traps"])
                                issues.extend(t["hard_defects"])
                                st.caption("⚠️ " + " | ".join(issues[:3]))
else:
    st.info("👆 Wybierz przykładowe wyszukiwanie powyżej albo wpisz szukaną rzecz, miejscowość i promień w kilometrach.")
