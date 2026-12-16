"""Current facts for interactive questions: MODAI fetches them, the model never guesses them.

A local model has no clock and no network. Asked for today's weather it invents
numbers, and an agent loop turns the question into file edits. Weather, exchange
rates and the clock come from named public services or this computer's clock;
MODAI renders every number itself and states the source and the fetch time.
Open web questions are answered from fetched pages only: the answer must cite
them, and numbers that appear in no source are flagged instead of presented.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

import httpx

from runtime_context import internet_enabled

USER_AGENT = "MODAI-local-assistant"
GEOCODER = "https://photon.komoot.io/api/"
FORECAST = "https://api.open-meteo.com/v1/forecast"
RATES = "https://api.frankfurter.dev/v1/latest"
HOSTS = {
    "weather": ("photon.komoot.io", "api.open-meteo.com"),
    "fx": ("api.frankfurter.dev",),
}


class LiveError(RuntimeError):
    """A live source could not answer. The message is shown to the user as is."""


# ---------------------------------------------------------------- detection --

_CLOCK = re.compile(
    r"\b(?:saat\s+kaç|bugün(?:\s+günlerden)?\s+ne(?:\s+günü)?\b|bugünün\s+tarihi|tarih\s+ne|"
    r"bugün\s+ayın\s+kaçı|hangi\s+gündeyiz|what\s+time\s+is\s+it|what'?s\s+the\s+(?:date|time)|"
    r"today'?s\s+date|what\s+day\s+is\s+(?:it|today))", re.I)
_WEATHER = re.compile(
    r"\b(?:hava\s*durum\w*|hava\s+(?:tahmin|nasıl|kaç|bugün|yarın|yağ|soğuk|sıcak|olacak)\w*|"
    r"hava\s*\??$|sıcaklık\w*|kaç\s+derece|yağmur\s+yağ\w*|yağış\w*|kar\s+yağ\w*|şemsiye|"
    r"weather|forecast|temperature|will\s+it\s+(?:rain|snow))", re.I)
_CURRENCY = (
    ("CAD", r"\bkanada\s+dolar\w*|\bcanadian\s+dollars?", re.I), ("AUD", r"\bavustralya\s+dolar\w*", re.I),
    ("USD", r"\bdolar\w*|\bdollars?\b|\$", re.I), ("EUR", r"\beuro\w*|\bavro\w*|€", re.I),
    ("GBP", r"\bsterlin\w*|\bpounds?\b|£", re.I), ("TRY", r"\btl\b|\btürk\s+lira\w*|\blira\w*|₺", re.I),
    ("CHF", r"\bfrank\w*|\bfrancs?\b", re.I), ("JPY", r"\byen\b", re.I), ("CNY", r"\byuan\w*", re.I),
    (None, r"\b(?:USD|EUR|GBP|TRY|CHF|JPY|CNY|CAD|AUD|SEK|NOK|DKK|PLN)\b", 0),
)
_FX_CUE = re.compile(r"\b(?:kaç|kur\w*|ne\s+kadar|eder|değer\w*|fiyat\w*|parite\w*|çevir\w*|"
                     r"rate|price|worth|how\s+much|convert|exchange)\b", re.I)
_WEB = re.compile(
    r"\b(?:internet\w*|web(?:de|den|te|ten)?\s+(?:ara|bak|araştır)\w*|google\w*|online\s+(?:bak|ara)\w*|"
    r"son\s+dakika|haber(?:ler|leri|lerde|i)?\b|gündem\w*|güncel(?!le)\w*|"
    r"son\s+(?:sürüm|versiyon|gelişme|durum)\w*|en\s+son\b|"
    r"search\s+(?:the\s+)?(?:web|internet|online)|look\s+(?:it\s+)?up|latest\b|current\s+(?:news|price|version)|"
    r"news\b)", re.I)


def _currencies(text):
    """ISO codes in order of mention; "Kanada doları" is one currency, not CAD and USD."""
    spans = []
    for code, pattern, flags in _CURRENCY:
        spans += [(m.start(), -len(m.group(0)), m.end(), code or m.group(0)) for m in re.finditer(pattern, text, flags)]
    found, taken = [], -1
    for start, _length, end, code in sorted(spans):
        if start < taken:
            continue
        taken = end
        if code not in found:
            found.append(code)
    return found


def live_kind(text):
    """clock · weather · fx · web, or None when the question needs no current data."""
    text = " ".join(str(text).split())
    if _CLOCK.search(text) and not _WEATHER.search(text):
        return "clock"
    if _WEATHER.search(text):
        return "weather"
    currencies = _currencies(text)
    if len(currencies) >= 2 or (currencies and _FX_CUE.search(text)):
        return "fx"
    if _WEB.search(text):
        return "web"
    return None


# ------------------------------------------------------------------ weather --

_NUMBER_WORDS = {"bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6, "yedi": 7,
                 "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}
_NOT_PLACE = re.compile(r"^(?:" + "|".join((
    r"hava\w*", r"durum\w*", r"tahmin\w*", r"internet\w*", r"web\w*", r"online", r"google\w*",
    r"bak(?:ıp|arak|ar|ın|sana|abilir\w*)?", r"ara(?:yıp|yarak|r|)", r"araştır\w*", r"söyle\w*", r"anlat\w*",
    r"göster\w*", r"bildir\w*", r"ver(?:ir|in|)?", r"bilgi\w*", r"öğren\w*", r"kontrol\w*", r"et(?:ir|)?",
    r"\d+\w*", r"gün(?:lük\w*|ler\w*|de|)?", r"bugün\w*", r"yarın\w*", r"öbür\w*", r"hafta\w*", r"sonu\w*",
    r"nasıl\w*", r"ne(?:dir)?", r"olacak\w*", r"ol(?:ur|sun|du)?", r"için", r"ve", r"ile", r"ya", r"da", r"de",
    r"m[ıiuü]", r"m[ıiuü]s[ıiuü]n\w*", r"lütfen", r"bana", r"bize", r"benim", r"şimdi", r"şu", r"an",
    r"sıcaklık\w*", r"derece\w*", r"yağmur\w*", r"yağış\w*", r"yağ(?:acak|ar|ıyor)\w*", r"kar", r"rüzg[aâ]r\w*",
    r"bulut\w*", r"güneş\w*", r"soğuk\w*", r"sıcak\w*", r"kaç", r"saatlik", r"haftalık", r"şehir\w*",
    r"şehr\w*", r"ilçe\w*", r"semt\w*", r"civar\w*", r"yakın\w*", r"durumunu", r"bu", r"o", r"ora\w*",
    r"bura\w*", r"önümüzdeki", r"gelecek", r"sonraki", r"sabah\w*", r"öğle\w*", r"akşam\w*", r"gece\w*",
    r"tonight", r"morning", r"evening",
    *_NUMBER_WORDS, r"weather", r"forecast", r"temperature", r"in", r"for", r"the", r"at", r"of", r"today",
    r"tomorrow", r"what", r"whats", r"is", r"like", r"will", r"be", r"how", r"days?", r"next", r"check",
    r"please", r"tell", r"me", r"look", r"up", r"it", r"rain", r"snow", r"a", r"an", r"and", r"show", r"get",
    r"give", r"current", r"now", r"this", r"week", r"weekend", r"hourly", r"daily",
)) + r")$", re.I)
_PLACE_SUFFIX = re.compile(r"(?:daki|deki|taki|teki|dan|den|tan|ten|da|de|ta|te)$", re.I)


def weather_request(text):
    """(place query, days). Days default to three; an explicit count wins over today/tomorrow."""
    text = " ".join(str(text).split())
    days = 3
    count = re.search(r"\b(\d{1,2}|" + "|".join(_NUMBER_WORDS) + r")\s*(?:günlük|gün|days?|-day)\b", text, re.I)
    if count:
        raw = count.group(1).casefold()
        days = int(raw) if raw.isdigit() else _NUMBER_WORDS[raw]
    elif re.search(r"\bhafta\w*|\bweek\b", text, re.I):
        days = 7
    elif re.search(r"\byarın\w*|\btomorrow\b", text, re.I):
        days = 2
    elif re.search(r"\bbugün\w*|\btoday\b|\bşu\s+an\b|\bnow\b", text, re.I):
        days = 1
    days = max(1, min(days, 7))
    places = []
    for raw in re.findall(r"[^\W\d_][\w'’.-]*", text):
        token = re.split(r"['’]", raw.strip(".-"), maxsplit=1)[0]
        if not token or _NOT_PLACE.match(token):
            continue
        if token == raw.strip(".-"):
            stem = _PLACE_SUFFIX.sub("", token)
            token = stem if len(stem) >= 3 and not _NOT_PLACE.match(stem) else token
        if token.casefold() not in {item.casefold() for item in places}:
            places.append(token)
    return " ".join(places[:4]), days


@dataclass(frozen=True)
class Place:
    name: str
    latitude: float
    longitude: float


def _get(url, params, timeout=12):
    # Every live request passes through here, so the session's internet switch is always honoured.
    if not internet_enabled():
        raise LiveError("internet is disabled for this session")
    try:
        response = httpx.get(url, params=params, timeout=timeout, trust_env=False, follow_redirects=True,
                             headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise LiveError(f"{httpx.URL(url).host}: {type(exc).__name__}") from exc


_PLACE_TYPES = {"city", "district", "county", "state", "country", "locality"}
# Among places with the same name, the larger one is meant: "Kadıköy" is the Istanbul
# district, not one of the villages of that name.
_SIZE = {"city": 0, "town": 1, "municipality": 1, "borough": 2, "suburb": 2, "county": 2, "district": 2,
         "province": 3, "state": 3, "region": 3, "country": 3, "quarter": 4, "neighbourhood": 4,
         "village": 5, "hamlet": 6, "locality": 6, "isolated_dwelling": 7, "farm": 7}


def geocode(query):
    """Best populated place for a free-text query. Photon tolerates typos such as "kadıky"."""
    data = _get(GEOCODER, {"q": query, "limit": 8})
    places = [feature for feature in data.get("features", [])
              if feature.get("properties", {}).get("osm_key") in {"place", "boundary"}
              or feature.get("properties", {}).get("type") in _PLACE_TYPES]
    if not places:
        return None
    name = places[0]["properties"].get("name")
    feature = min((item for item in places if item["properties"].get("name") == name),
                  key=lambda item: _SIZE.get(item["properties"].get("osm_value"), 5))
    props = feature["properties"]
    lon, lat = feature["geometry"]["coordinates"][:2]
    parts = [props.get("name"), props.get("county"), props.get("city"), props.get("state"), props.get("country")]
    return Place(", ".join(dict.fromkeys(part for part in parts if part)), float(lat), float(lon))


def locate(query):
    """(place, unresolved words). Falls back to single words, so a wrong district never blocks the city."""
    place = geocode(query)
    if place:
        return place, []
    words = query.split()
    for index in range(len(words) - 1, -1, -1) if len(words) > 1 else ():
        place = geocode(words[index])
        if place:
            return place, [word for word in words if word != words[index]]
    return None, words


def forecast(place, days):
    return _get(FORECAST, {
        "latitude": round(place.latitude, 4), "longitude": round(place.longitude, 4), "timezone": "auto",
        "forecast_days": days, "current": "temperature_2m,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
                 "precipitation_sum,wind_speed_10m_max",
    })


_WMO = {
    0: ("açık", "clear"), 1: ("çoğunlukla açık", "mainly clear"), 2: ("parçalı bulutlu", "partly cloudy"),
    3: ("kapalı", "overcast"), 45: ("sisli", "fog"), 48: ("kırağılı sis", "rime fog"),
    51: ("hafif çisenti", "light drizzle"), 53: ("çisenti", "drizzle"), 55: ("yoğun çisenti", "dense drizzle"),
    56: ("dondurucu çisenti", "freezing drizzle"), 57: ("dondurucu çisenti", "freezing drizzle"),
    61: ("hafif yağmur", "light rain"), 63: ("yağmur", "rain"), 65: ("kuvvetli yağmur", "heavy rain"),
    66: ("dondurucu yağmur", "freezing rain"), 67: ("dondurucu yağmur", "freezing rain"),
    71: ("hafif kar", "light snow"), 73: ("kar", "snow"), 75: ("yoğun kar", "heavy snow"),
    77: ("kar taneleri", "snow grains"), 80: ("hafif sağanak", "light showers"), 81: ("sağanak", "showers"),
    82: ("şiddetli sağanak", "violent showers"), 85: ("kar sağanağı", "snow showers"),
    86: ("yoğun kar sağanağı", "heavy snow showers"), 95: ("gök gürültülü fırtına", "thunderstorm"),
    96: ("dolulu fırtına", "thunderstorm with hail"), 99: ("dolulu fırtına", "thunderstorm with hail"),
}
_DAYS = (("Pzt", "Mon"), ("Sal", "Tue"), ("Çar", "Wed"), ("Per", "Thu"), ("Cum", "Fri"), ("Cmt", "Sat"),
         ("Paz", "Sun"))
_MONTHS = (("Oca", "Jan"), ("Şub", "Feb"), ("Mar", "Mar"), ("Nis", "Apr"), ("May", "May"), ("Haz", "Jun"),
           ("Tem", "Jul"), ("Ağu", "Aug"), ("Eyl", "Sep"), ("Eki", "Oct"), ("Kas", "Nov"), ("Ara", "Dec"))
_MONTHS_LONG = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim",
                "Kasım", "Aralık")
_DAYS_LONG = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")


def _num(value, lang, digits=1):
    if value is None:
        return "—"
    text = f"{value:,.{digits}f}"
    return text.translate(str.maketrans(",.", ".,")) if lang == "tr" else text


def _day(iso, index, lang):
    tr = lang == "tr"
    if index == 0:
        return "Bugün" if tr else "Today"
    if index == 1:
        return "Yarın" if tr else "Tomorrow"
    value = date.fromisoformat(iso)
    pick = 0 if tr else 1
    return f"{_DAYS[value.weekday()][pick]} {value.day} {_MONTHS[value.month - 1][pick]}"


def render_weather(place, data, lang="tr", fetched_at=None, unresolved=()):
    tr, pick = lang == "tr", 0 if lang == "tr" else 1
    daily, now = data["daily"], data.get("current") or {}
    days = len(daily["time"])
    lines = [f"{place.name} · " + (f"{days} günlük tahmin" if tr else f"{days}-day forecast")]
    if now.get("temperature_2m") is not None:
        condition = _WMO.get(now.get("weather_code"), ("?", "?"))[pick]
        lines.append(("Şu an " if tr else "Now ") + f"{_num(now['temperature_2m'], lang)} °C · {condition} · "
                     + ("rüzgâr " if tr else "wind ") + f"{_num(now.get('wind_speed_10m'), lang, 0)} km/"
                     + ("sa" if tr else "h") + f" · {str(now.get('time', ''))[-5:]}")
    lines.append("")
    rows, notes = [], []
    for index, iso in enumerate(daily["time"]):
        label = _day(iso, index, lang)
        code = daily["weather_code"][index]
        low, high = daily["temperature_2m_min"][index], daily["temperature_2m_max"][index]
        chance, amount = daily["precipitation_probability_max"][index], daily["precipitation_sum"][index]
        wind = daily["wind_speed_10m_max"][index]
        rain = ("yağış " if tr else "precip ") + (f"%{chance}" if tr else f"{chance}%") if chance is not None else ""
        if amount:
            rain += f" · {_num(amount, lang)} mm"
        rows.append((label, _WMO.get(code, ("?", "?"))[pick], f"{_num(low, lang)}…{_num(high, lang)} °C", rain,
                     ("rüzgâr " if tr else "wind ") + f"{_num(wind, lang, 0)} km/" + ("sa" if tr else "h")))
        if code in {95, 96, 99}:
            notes.append(f"{label}: " + ("gök gürültülü fırtına bekleniyor." if tr else "thunderstorms expected."))
        elif code in {71, 73, 75, 77, 85, 86}:
            notes.append(f"{label}: " + ("kar yağışı bekleniyor." if tr else "snow expected."))
        elif (chance or 0) >= 60 or (amount or 0) >= 2:
            notes.append(f"{label}: " + (f"yağış bekleniyor (%{chance}), şemsiye alın." if tr
                                         else f"precipitation likely ({chance}%), take an umbrella."))
        if low is not None and low <= 0:
            notes.append(f"{label}: " + (f"sıcaklık {_num(low, lang)} °C'ye iniyor, buzlanmaya dikkat." if tr
                                         else f"low of {_num(low, lang)} °C, watch for ice."))
        if wind is not None and wind >= 40:
            notes.append(f"{label}: " + (f"kuvvetli rüzgâr ({_num(wind, lang, 0)} km/sa)." if tr
                                         else f"strong wind ({_num(wind, lang, 0)} km/h)."))
    widths = [max(len(row[col]) for row in rows) for col in range(5)]
    for row in rows:
        lines.append("  ".join(cell.ljust(widths[col]) for col, cell in enumerate(row)).rstrip())
    if notes:
        lines.append("")
        lines.extend("• " + note for note in notes[:4])
    lines.append("")
    if unresolved:
        lines.append(("Bulunamayan yer adı: " if tr else "Place not found: ") + ", ".join(unresolved)
                     + (" · en yakın eşleşme gösterildi" if tr else " · closest match shown"))
    stamp = (fetched_at or datetime.now()).strftime("%H:%M")
    lines.append(("Kaynak: Open-Meteo tahmini · konum OpenStreetMap (Photon) " if tr
                  else "Source: Open-Meteo forecast · location OpenStreetMap (Photon) ")
                 + f"{place.latitude:.2f}, {place.longitude:.2f} · " + (f"{stamp} alındı" if tr else f"fetched {stamp}"))
    return "\n".join(lines)


# ----------------------------------------------------------- exchange rates --

def fx_request(text, lang="tr"):
    """(amount, base, quotes). One currency is quoted against TRY in Turkish and USD otherwise."""
    currencies = _currencies(text)
    if not currencies:
        raise LiveError("no currency named")
    amount = 1.0
    number = re.search(r"(?<![\w.,])(\d{1,3}(?:[.\s]\d{3})+|\d+)(?:,(\d+))?(?![\w%])", text)
    if number:
        whole = re.sub(r"[.\s]", "", number.group(1))
        amount = float(whole + ("." + number.group(2) if number.group(2) else ""))
    base, quotes = currencies[0], currencies[1:]
    if not quotes:
        quotes = ["TRY"] if lang == "tr" and base != "TRY" else ["USD"] if base != "USD" else ["EUR"]
        if base == "TRY":
            quotes = ["USD", "EUR"]
    return amount, base, quotes


def rates(base, quotes):
    data = _get(RATES, {"base": base, "symbols": ",".join(quotes)})
    if not data.get("rates"):
        raise LiveError(f"no reference rate for {base}")
    return data


def render_fx(amount, data, lang="tr", fetched_at=None):
    tr = lang == "tr"
    base, lines = data["base"], []
    for quote, rate in data["rates"].items():
        digits = 4 if rate < 10 else 2
        lines.append(f"1 {base} = {_num(rate, lang, digits)} {quote}")
        if amount != 1:
            lines.append(f"{_num(amount, lang, 0 if amount.is_integer() else 2)} {base} = "
                         f"{_num(amount * rate, lang, 2)} {quote}")
    published = date.fromisoformat(data["date"])
    day = (f"{published.day} {_MONTHS_LONG[published.month - 1]} {published.year}" if tr
           else published.strftime("%d %b %Y"))
    stamp = (fetched_at or datetime.now()).strftime("%H:%M")
    lines += ["", ("Kaynak: Avrupa Merkez Bankası referans kuru (Frankfurter) · " if tr
                   else "Source: European Central Bank reference rate (Frankfurter) · ")
              + (f"{day} tarihli · {stamp} alındı" if tr else f"dated {day} · fetched {stamp}"),
              ("Referans kurdur; banka ve döviz bürosu alış/satış fiyatları farklıdır." if tr
               else "Reference rate; bank and exchange-office buy/sell prices differ.")]
    return "\n".join(lines)


# ---------------------------------------------------------------- the clock --

def render_clock(now, lang="tr"):
    offset = now.strftime("%z")
    zone = f"GMT{offset[:3]}:{offset[3:]}" if offset else ""
    if lang == "tr":
        text = f"{now.day} {_MONTHS_LONG[now.month - 1]} {now.year} {_DAYS_LONG[now.weekday()]} · {now:%H:%M}"
        return f"{text} {zone}".rstrip() + "\nKaynak: bu bilgisayarın saati"
    return f"{now:%A, %d %B %Y · %H:%M} {zone}".rstrip() + "\nSource: this computer's clock"


def today_line(lang="tr", now=None):
    now = now or datetime.now().astimezone()
    if lang == "tr":
        return f"Bugünün tarihi: {now.day} {_MONTHS_LONG[now.month - 1]} {now.year} {_DAYS_LONG[now.weekday()]}."
    return f"Today's date: {now:%A, %d %B %Y}."


# ---------------------------------------------------------------------- web --

_WEB_FILLER = re.compile(
    r"\b(?:internet\w*|web(?:de|den|te|ten)?|google\w*|online)\s*(?:(?:bak|ara|araştır)\w*)?|"
    r"\b(?:söyle\w*|lütfen|bana|please|tell\s+me|search\s+(?:the\s+)?(?:web|internet)\s*(?:for)?|look\s+up)\b",
    re.I)


def web_query(text):
    query = " ".join(_WEB_FILLER.sub(" ", str(text)).split()).strip(" ,.:;-")
    return query or " ".join(str(text).split())


def _terms(text):
    # Five-letter stems match Turkish inflections: "sürümü" and "sürüm" share "sürüm".
    return {word[:5] for word in re.findall(r"[^\W_]+", text.casefold()) if len(word) > 2}


_QUANTITY = re.compile(r"\b(?:kaç\w*|sürüm\w*|versiyon\w*|fiyat\w*|ne\s+zaman|tarih\w*|yıl\w*|oran\w*|"
                       r"skor\w*|nüfus\w*|version|release|price|when|date|year|how\s+(?:many|much)|rate|score)",
                       re.I)


def _score(line, terms, figures):
    return len(terms & _terms(line)) + (0.5 if figures and re.search(r"\d", line) else 0)


def passages(text, query, limit):
    """The page lines that share the most words with the question, kept in page order.

    For "which version / how much / when" questions, lines with figures rank first among equals.
    """
    terms, figures = _terms(query), bool(_QUANTITY.search(query))
    lines = [line for line in text.splitlines() if len(line) > 25]
    scored = sorted(range(len(lines)), key=lambda i: -_score(lines[i], terms, figures))
    chosen, room = [], limit
    for index in scored:
        if room <= 0 or not terms & _terms(lines[index]):
            break
        chosen.append(index)
        room -= len(lines[index]) + 3
    return " … ".join(lines[i][:600] for i in sorted(chosen))[:limit]


@dataclass
class Source:
    title: str
    url: str
    text: str


def gather(query, *, pages=3, budget=12000, search=None, fetch=None):
    """Search, then read the top pages. Snippets stand in for pages that cannot be read."""
    if not internet_enabled():
        raise LiveError("internet is disabled for this session")
    if search is None or fetch is None:
        from tools.web import page_text, search_results
        search, fetch = search or search_results, fetch or page_text
    results = search(query, 6)
    if not results:
        raise LiveError("no search results")
    share = max(800, budget // max(1, min(pages, len(results))))
    sources = []
    for index, item in enumerate(results[:5]):
        text = re.sub(r"\s*(?:Devamını oku|Read more)\s*$", "", item.get("snippet", ""))
        if index < pages:
            try:
                relevant = passages(fetch(item["url"]), query, share)
                if relevant:
                    text = (text + "\n" + relevant)[:share]
            except (OSError, ValueError, PermissionError):
                pass  # The search snippet remains as this source's evidence.
        if text.strip():
            sources.append(Source(item["title"], item["url"], text))
    if not sources:
        raise LiveError("no readable sources")
    return sources


_NUMBER = re.compile(r"(?<![\w\[])\d+(?:[.,]\d+)*(?![\w\]])")


def _numbers(text):
    values = set()
    for raw in _NUMBER.findall(text):
        values.add(raw)
        values.add(raw.replace(".", "").replace(",", "."))
        values.add(raw.replace(",", ""))
    return values


def check_answer(answer, sources, question=""):
    """Citations must point at fetched sources; every number must occur in a source or the question."""
    cited = {int(n) for n in re.findall(r"\[(\d{1,2})\]", answer)}
    valid = set(range(1, len(sources) + 1))
    known = _numbers(question + " " + today_line("tr") + " " + today_line("en")
                     + " ".join(source.text + " " + source.title for source in sources))
    unsupported = [raw for raw in dict.fromkeys(_NUMBER.findall(answer))
                   if not {raw, raw.replace(".", "").replace(",", "."), raw.replace(",", "")} & known]
    return {"cited": sorted(cited & valid), "invalid": sorted(cited - valid), "unsupported": unsupported}


def evidence(sources, query, count=4):
    """The strongest source lines, so a reader can check a weak model's answer at a glance."""
    terms, figures = _terms(query), bool(_QUANTITY.search(query))
    found = []
    for number, source in enumerate(sources, 1):
        for piece in re.split(r"\s…\s|\n", source.text):
            piece = piece.strip()
            if len(piece) > 20:
                found.append((-_score(piece, terms, figures), number, piece))
    # Among equals, short factual lines beat long promotional ones; two lines per source at most.
    found.sort(key=lambda item: (item[0], item[1], len(item[2])))
    lines, per_source = [], {}
    for score, number, piece in found:
        line = f"[{number}] " + (piece if len(piece) <= 160 else piece[:157] + "…")
        if score >= -0.5 or line in lines or per_source.get(number, 0) >= 2:
            continue
        per_source[number] = per_source.get(number, 0) + 1
        lines.append(line)
    return lines[:count]


def render_sources(sources):
    return "\n".join(f"[{index}] {source.title} — {source.url}" for index, source in enumerate(sources, 1))
