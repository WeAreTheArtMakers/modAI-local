"""Offline bilingual concept matching for short project decisions."""

import re
import unicodedata

GROUPS = (
    ("time out", "timeout", "deadline", "zaman asimi", "zamanasimi"),
    ("retry", "retries", "retrying", "yeniden dene", "tekrar dene"),
    ("backoff", "bekleme suresi", "geri cekilme"),
    ("cache", "caching", "onbellek", "on bellek"),
    ("database", "veritabani", "veri tabani", "sql"),
    (
        "authentication",
        "authenticate",
        "login",
        "sign in",
        "oturum ac",
        "kimlik dogrula",
    ),
    ("authorization", "permissions", "yetki", "izinler"),
    ("privacy", "confidential", "gizlilik", "mahremiyet"),
    ("offline", "local only", "yerel", "cevrimdisi", "cevrim disi"),
    ("cloud", "bulut"),
    ("latency", "response time", "gecikme", "yanit suresi"),
    ("memory pressure", "ram", "bellek baskisi", "bellek kullanimi"),
    ("dependency", "dependencies", "bagimlilik"),
    ("rollback", "revert", "geri al"),
    ("backward compatible", "backwards compatibility", "geriye uyum"),
    ("rate limit", "throttling", "istek siniri", "hiz siniri"),
)


def concepts(text):
    folded = unicodedata.normalize("NFKD", text.casefold().replace("ı", "i"))
    words = " ".join(
        re.findall(
            "[a-z0-9]+", "".join(c for c in folded if not unicodedata.combining(c))
        )
    )
    return {
        group[0]
        for group in GROUPS
        if any(re.search(r"\b" + term + r"\b", words) for term in group)
    }
