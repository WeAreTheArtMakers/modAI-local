"""Decide whether a message is talk, a question about the open project, or work on it.

Talk is the default. A wrong answer costs seconds; a wrong run writes files nobody asked for. Observed: "this
installer does not open, let's fix it" started a coding run that wrote an index.html. So a verb alone never starts
work. It needs an object: something in the folder, something to build, or the work of the previous turn.

No model is asked, because loading one takes seconds and a small one guesses. All patterns run on folded text, so
"degistir" and "değiştir" are the same word.
"""
from __future__ import annotations

from pathlib import Path
import re

_FOLD = str.maketrans("ışğüöçâîû", "isguocaiu")


def fold(text):
    return " ".join(str(text).replace("İ", "i").replace("’", "'").lower().replace("i̇", "i").translate(_FOLD).split())


def _words(pattern):
    return re.compile(r"\b(?:" + pattern + r")", re.X)


CODE_FILE = re.compile(r"[\w.-]+\.(?:py|js|ts|tsx|jsx|html?|css|md|json|ya?ml|toml|sh|go|rs|java|rb|php|c|cpp|h|vue|sql|swift|kt)\b")
_PATH = re.compile(r"(?<![\w.:/])(?:~?/(?:[\w.@+-]+/)*[\w.@+-]*|[a-z]:\\\S*)")
_QUOTED = re.compile(r"```.*?```|\"[^\"]{12,}\"|“[^”]{12,}”", re.S)

# Turkish verb forms that ask for nothing: "eklediğin", "yapamıyorum", "silsem", "değiştirme", "yapılıyor".
_NO_ORDER = (r"(?!m[ae]\b|m[ae]s[iu]|m[ae]d|m[ae]yi|m[ae]nin|nti|\w*(?:bilirim|biliriz|[iu]yo|"
             r"[dt][iu]g|[dt][iu]m\b|[dt][iu]k\b|s[ae]m\b|[iu]l[iu]r\b|[iu]n[iu]r\b|[ae]n\b)(?!\ ))")
_VERB = _words(r"""
    (?:olustur|uret|duzelt|onar|guncelle|degistir|kaldir|yeniden\ yaz|tasarla|kodla|donustur|cevir|tasi(?!t)|hazirla|
       ekle|gelistir(?!ic)|uygula(?!ma)|uygulay|duzenle|iyilestir|kucult|buyut|cikar(?!t)|ayir|birlestir|tamamla|
       yaz(?!il|ar\b|ici|i\b|isi)|optimize\ et|geri\ al|kaydet|koy(?!u))""" + _NO_ORDER + r"""\w*
  | sil(?:\b|in\b|ip\b|er\b|er\ mi|ebilir|sene)
  | yap(?:\b|in\b|sana|ar\ mi|alim\b|abilir\ mi|iver|mani|mak\ ist)
  | kur(?:\b|ar\ mi|sana|alim\b|abilir\ mi)
  | (?:create|build|make|fix|repair|add|update|change|modify|delete|remove|rename|implement|write|generate|convert|translate|
       rewrite|migrate|edit|scaffold|deploy|refactor|move|replace|undo|revert|improve|optimi[sz]e|extract|integrate|hide|turn|save|put|
       set\ up|clean\ up)\b""")
_LETS = re.compile(r"\blet'?s\b|\bplease\b|\blutfen\b|\bm[iu]s[iu]n(?:[iu]z)?\b|\b(?:can|could|would)\ (?:you|u)\b", re.X)

# Instructions and reasons are asked for, not work: "how do I …", "… nerden yapılıyo", "why did you change that".
_HOW = re.compile(r"""\bnasil\b|\bner[e]?den\b|\bnerede\b|\bneden\b|\bniye\b|\bnicin\b|\bne\ zaman\b|\bne\ demek\b|\bnedir\b|
    \bne(?:ler)?\W*$|\bne\ ise\ yar|\bkomutu?\ ne|\bhow(?:'s|\ (?:do|does|did|is|are|can|to|should|would|could|come))\b|
    \bwhy\b|^where\b|\bwhere\ (?:do|can|is|are)\b|\bwhat(?:'?s|\ (?:is|are|does|do|should|would))\b|\bwhen\ should\b|\bshould\ i\b|
    \bis\ it\ (?:worth|ok|safe|possible)\b""", re.X)
_ASK = re.compile(r"""\?\s*$|\bacikla|\banlat(?!an)|\bsoyle|\bgoster|\boner|\btavsiye|\bbak(?:\b|ar\ mi|sana|iver)|\bogret|\bhangi|\bkac\b|
    \bkim\b|\bfarki?\b|\bm[iu](?:s[iu]n(?:[iu]z)?|y[iu]m|y[iu]z|d[iu]r)?\b|\b(?:explain|describe|suggest|recommend|tell|show|list|
    check|look|give|which|who|what|when|where|is|are|does|do|can|did|difference|meaning)\b""", re.X)
_ADVICE = re.compile(r"\b(?:oner|tavsiye|suggest|recommend)")
_NO_EDIT = re.compile(r"""salt\ okunur|read[- ]only|dosya(?:lar)?(?:a|i|ya|yi)?\ (?:dokunma|degistirme)|degisiklik\ yapma\b|
    hicbir\ seyi?\ (?:degistirme|elleme|dokunma)|(?:\b(?:do\ not|don'?t)|\bwithout)\ (?:modify|chang|edit|touch)\w*
    (?:\ (?:anything|any|files?|the\ (?:files?|code))\b|\W*$)""", re.X)

# The computer itself, other programs and installers. None of this is work on a project.
_COMPUTER = re.compile(r"""\.(?:pkg|dmg|exe|msi|deb|rpm|iso|appx|apk)\b|/volumes/|/applications/|\bsetup\ (?:dosya|file)|\bkurulum\ dosya|
    \byukleyici|\binstallers?\b|\bfinder\b|\bgatekeeper\b|could\ not\ verify|\bmalware\b|cannot\ be\ opened|is\ damaged|
    \bcommand\ not\ found\b|\bwi-?fi|\bbluetooth|\byazicim|\byaziciyi\b|\bmy\ printer|\bmacbook|\bmacos\b|\bbilgisayar(?!\ (?:oyun|muhendis))|
    \b(?:my|on\ (?:a|my|the))\ (?:mac|pc|laptop|computer|phone|iphone)\b|\bmac'?(?:im|te|ta|de|da|e|i|ta?ki|imde|imi)\b|\btelefonu?m|
    \bwindows\ ?(?:1[01]|7|8)\b|\bsudo\b|\bhomebrew\b|\bbrew\b|\bsurucu(?:su|yu|leri)\b|\bdriver\b|\bsistem\ ayar|\bsystem\ settings\b|
    \bgorev\ yonetici|\btask\ manager\b|\bhoparlor|\bklavyem|\bekran\ kart|\bdisk(?:im|te)\b""", re.X)
# Texts are written in the conversation unless a file or a page is named.
_TEXT = _words(r"""e-?mail|(?:e-?)?posta|mail(?!to)|mesaj|message|siir|poem|hikaye|story|kafiye|rhyme|paragraf|paragraph|cumle|sentence|
    dilekce|cv\b|ozgecmis|cover\ letter|makale|essay|sarki|lyrics|tweet|metin|metni|konusma|speech|davetiye|professional|tercume|
    ingilizce(?:ye|sini)|turkce(?:ye|sini)|slogan|caption|plan\b|tarif|recipe""")
_SNIPPET = re.compile(r"\b(?:ornek|ornegi|example|snippet|syntax|same\ code|ayni\ kod)", re.X)
_HERE = re.compile(r"\b(?:bur(?:a)?da|buraya|sohbette|in\ (?:the\ )?chat|here)\b", re.X)

# Things that belong to a project. The first group names it outright, the second may also be meant in general.
_PROJECT = _words(r"""proje|repo(?:da|yu|ya|nun|daki)?\b|repository|codebase|workspace|project|src\b|package\.json|readme|bizim\ (?:kod|site|uygulama|sayfa)|
    our\ (?:code|app|site|page|landing|test)|my\ code|the\ code\b|this\ (?:code|repo|function|class|file|folder|directory)|
    (?:bu|su|mevcut)\ (?:kod|klasor|dosya|dizin|fonksiyon|sinif|test|modul|bilesen)|bu\ dizin""")
_PIECE = _words(r"""kod(?:u|da|daki|un|lar\w*|a)?\b|dosya|klasor|dizin(?!i\ izle)|fonksiyon|sinif(?!ta)|test(?:i|in|ler\w*|s|leri\w*)?\b|endpoint|
    module?\b|modul|component|bilesen|files?\b|folders?\b|director(?:y|ies)\b|functions?\b|class(?:es)?\b|migration|bagimlilik|dependenc|script""")
_THIS = _words(r"""(?:bu|su|this|the)\ (?:uygulama|app\b|site|sayfa|page|script|betik|kod|code\b|bot\b|widget|api\b|program|tool\b|arac|dashboard|
    panel|modul|module|component|bilesen|oyun|game)""")
_SCREEN = _words(r"""buton|button|menu|footer|header|navbar|sidebar|baslig|baslik|title|arka\ plan|background|reng|renk|colou?r|font|logo|form(?:u|a|da|un)?\b|
    link|ikon|icon|tema|theme|dark\ mode|karanlik\ mod|modal|slider|galeri|gallery|carousel|login|giris\ ekran|kayit\ ekran|ekran(?:ina|inda|i|a)\b|section|
    bolum|css\b|html\b|style|tooltip|input|dropdown|checkbox|arama\ kutu|search\ b(?:ar|ox)|sepet|cart|checkout|hero\b|banner|layout|tasarim|design""")
_BUILD = _words(r"""uygulama|app\b|apps\b|site|web\ ?site|sayfa|pages?\b|script|betik|program|bot\b|botu|widget|api\b|tool\b|dashboard|panel|animasyon|animation|
    oyun|game|hesap\ makine|calculator|todo|to-do|blog|portfoly|portfolio|landing|quiz|veritabani|database|cli\b|sunucu|server|sayac|counter|
    timer|kronometre|fonksiyon|function|class\b|sinif\b|modul|module|component|bilesen|kod\b|code\b|readme|eklenti|extension|scraper""")
_BUG = _words(r"hata|bug|sorun|error|problem|issue")
_SUFFER = re.compile(r"\b(?:al|ver|di|cik)[iu]yo|\b(?:hata\w*|error)\ (?:verdi|aldim|cikti)|\bi(?:'m)?\ (?:get|am\ getting|getting)\b|:\ \S", re.X)
# A sentence that reports something is no title of a thing to build: "uygulama açılmıyor", "the page is slow".
_REPORT = re.compile(r"\b\w+(?:[iu]yo(?:r\w*)?|m[ae]di|madi|[ae]cak|[ae]cek|oldu|[iu]rim|[iu]rum)\b|\b(?:won'?t|doesn'?t|isn'?t|cannot|can'?t|is|was|keeps|crash\w*)\b"
                     r"|\b(?:sen|sana|seni|sence|siz|size|you|your|i|i'm)\b")
_EXAMINE = _words(r"arastir|incele|analiz|ozetle|tara\b|listele|inspect|analy[sz]e|summari[sz]e|review|audit")
_GENERAL = re.compile(r"\bnedir\b|\bne\ demek\b|\bmean|\bfarki?\b|\bdifference\b|\b(?:bir|an?)\ (?:\w+\ )?(?:fonksiyon|function|class|sinif|dosya|file|test|module?|modul)",
                      re.X)
_POINTS = re.compile(r"\b(?:bu|su|bizim|burada|buradaki|mevcut|this|our|my|we)\b")
_PRONOUN = re.compile(r"\b(?:bunu|sunu|onu|bunlari|onlari|it|this|that|them)\b")
_CONFIRM = re.compile(r"(?:evet|tamam|yes|ok)?[ ,]*(?:(?:bunu\ )?projede\ )?(?:yap(?:alim)?|basla|do\ it|go\ ahead)(?:\ in\ the\ project)?[ .!]*", re.X)


def _outside(raw, workspace):
    """Whether the message names an absolute path that is not in the open folder."""
    if workspace is None:
        return False
    root = Path(workspace).resolve()
    for match in re.finditer(r"(?<![\w.:/])~?/[^\s'\"]+", str(raw)):
        try:
            path = Path(match.group(0)).expanduser().resolve()
            if path != root and root not in path.parents:
                return True
        except (OSError, RuntimeError, ValueError):
            continue
    return False


def route(raw, previous=None, workspace=None):
    """("chat" | "inspect" | "change", offer). `previous` is the kind of the last turn: chat, inspect or change.

    offer: a talk answer to something that may have been meant as work; the terminal then says how to start it.
    """
    text = fold(raw)
    named = bool(CODE_FILE.search(text))
    # Words inside a path, a quotation or a code name are not what the user asks for.
    plain = _PATH.sub(" ", _QUOTED.sub(" ", text))
    plain = CODE_FILE.sub(" ", plain)
    plain = re.sub(r"`[^`]+`", " ", plain)
    for name in re.findall(r"\b[a-z]+[A-Z]\w*\b", str(raw)):
        plain = plain.replace(fold(name), " ")
    plain = " ".join(plain.split())
    project = bool(_PROJECT.search(text))
    verb = bool(_VERB.search(plain))
    how = bool(_HOW.search(plain)) and not _LETS.search(plain)
    active = previous in ("change", "inspect")
    outside = _outside(raw, workspace)

    if not project and (outside or (_COMPUTER.search(text) and not (named and verb)
                                    and not (verb and _BUILD.search(plain) and re.search(r"\b(?:bir|an?)\b", plain)
                                             and not _SUFFER.search(text) and not how))):
        return "chat", False
    if _NO_EDIT.search(text) or re.search(r"\bproje(?:ye|me)\ dokunma", text):
        return ("chat" if _SNIPPET.search(plain) and _HERE.search(plain) else "inspect"), False
    piece, screen, build = (bool(p.search(plain)) for p in (_PIECE, _SCREEN, _BUILD))
    here = bool(_THIS.search(plain))
    if not (named or project or here):
        if _TEXT.search(plain) and not (screen or build or piece):
            return "chat", False
        if previous != "change" and _TEXT.search(plain) and not build:
            return "chat", False
        if _SNIPPET.search(plain) and (_HERE.search(plain) or not (screen or piece)):
            return "chat", False
    if verb and not how and not (_ADVICE.search(plain) and not named):
        if named or project or piece or screen or build or here:
            return "change", False
        if active:
            return "change", False
        if previous is None and _BUG.search(plain) and not _SUFFER.search(text):
            return "change", False
        return "chat", len(plain.split()) >= 3 and not _PRONOUN.search(plain) and previous is None
    if named or project or here:
        return ("chat" if _GENERAL.search(plain) and not named and not _POINTS.search(plain) else "inspect"), False
    if piece and not _GENERAL.search(plain) and not (how and not _POINTS.search(plain)):
        return "inspect", False
    if previous == "change" and screen and _ASK.search(plain) and not how:
        return "inspect", False
    if _EXAMINE.search(plain) and not _TEXT.search(plain):
        return "inspect", False
    if build and not _ASK.search(plain) and not how and not _REPORT.search(plain):
        return "change", False  # a title such as "coffee shop landing page"
    return "chat", False


def confirms(text):
    """"yap" / "do it" and nothing else."""
    return bool(_CONFIRM.fullmatch(fold(text)))
