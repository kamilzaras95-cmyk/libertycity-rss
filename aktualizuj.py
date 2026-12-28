"""Buduje rss.xml z modami do GTA 6 z LibertyCity, w kolejnosci ze strony.

Strona uklada liste wedlug ostatniej aktualizacji, wiec odswiezony mod wraca
na gore. mody.json trzyma mody w tej samej kolejnosci.

Pierwsze uruchomienie czyta wszystkie strony listy, kolejne tylko poczatek.
Uzywa wylacznie biblioteki standardowej Pythona.
"""
import html as html_lib
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

LISTA = "https://libertycity.net/files/gta-6/"
KATALOG = Path(__file__).resolve().parent
BAZA = KATALOG / "mody.json"
RSS = KATALOG / "rss.xml"
POMIJANE = {"Various files", "Video"}  # tapety, zapisy gry, filmy
PRZERWA = 2.0  # sekundy miedzy stronami
MIN_STRON = 5  # tyle stron czytamy zawsze, bo gora listy bywa przypieta
MAX_STRON = 200


def pobierz(url):
    zapytanie = urllib.request.Request(url, headers={"User-Agent": "gta6-mods-rss/1.0"})
    for proba in range(3):
        try:
            with urllib.request.urlopen(zapytanie, timeout=30) as odp:
                return odp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as blad:
            if blad.code == 404:
                return None
            if proba == 2:
                raise
        except (urllib.error.URLError, TimeoutError):
            if proba == 2:
                raise
        time.sleep(10 * (proba + 1))


def czysty(tekst):
    tekst = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", html_lib.unescape(str(tekst or "")))
    return re.sub(r"\s+", " ", tekst).strip()


def opis(tekst):
    # strona skleja skrot i dluzsza wersje: "poczatek ...poczatek i dalszy ciag"
    tekst = czysty(tekst)
    poczatek = tekst[:40]
    drugi = tekst.find(poczatek, 40) if len(poczatek) == 40 else -1
    return tekst[drugi:] if drugi > 0 else tekst


def mody_ze_strony(html):
    wynik = {}
    for blok in re.findall(r"<script[^>]*ld\+json[^>]*>(.*?)</script>", html, re.S):
        try:
            dane = json.loads(blok)
        except ValueError:
            continue
        if not isinstance(dane, dict) or dane.get("@type") != "CollectionPage":
            continue
        for x in dane.get("hasPart") or []:
            link = x.get("downloadUrl") or ""
            m = re.match(r"https://libertycity\.net/files/gta-6/(\d+)-[^\s\"<>]+\.html$", link)
            if not m or not re.match(r"\d{4}-\d\d-\d\d$", x.get("datePublished") or ""):
                continue
            obraz = x.get("image") or ""
            wynik[m[1]] = {
                "tytul": czysty(x.get("name")),
                "link": link,
                "data": x["datePublished"],
                "autor": czysty((x.get("author") or {}).get("name")),
                "kategoria": [czysty(k) for k in (x.get("category") or "").split(" / ")][1:],
                "opis": opis(x.get("description")),
                "obraz": obraz if obraz.startswith("https://") else "",
            }
    return wynik


def zbierz(baza, max_stron):
    """Czyta strony od gory, az trafi na fragment ulozony tak jak poprzednio."""
    pelne = not baza
    swieze = {}
    for nr in range(1, max_stron + 1):
        html = pobierz(LISTA if nr == 1 else f"{LISTA}page{nr}/")
        strona = mody_ze_strony(html) if html else {}
        if not strona:
            if nr == 1:
                raise SystemExit("Pierwsza strona nie ma zadnych modow. RSS zostaje bez zmian.")
            break
        nowe = [i for i in strona if i not in baza and i not in swieze]
        dalej = [i for i in baza if i not in swieze][:len(strona)]
        bez_zmian = dalej == list(strona)
        for i, m in strona.items():
            swieze.setdefault(i, m)
        print(f"strona {nr}: {len(strona)} pozycji, nowych {len(nowe)}", flush=True)
        if not pelne and nr >= MIN_STRON and bez_zmian:
            break
        time.sleep(PRZERWA)
    return {**swieze, **{i: m for i, m in baza.items() if i not in swieze}}


def daty(lista):
    """Daty malejace zgodnie z kolejnoscia na stronie.

    Lista podaje tylko dzien dodania, nie aktualizacji. Mod stojacy wyzej byl
    ruszany nie wczesniej niz te pod nim, wiec dostaje co najmniej ich dzien.
    Sekundy ukladaja mody w obrebie dnia.
    """
    wynik, dzien = [], ""
    for nr, (_, m) in enumerate(reversed(lista)):
        dzien = max(dzien, m["data"])
        d = datetime.strptime(dzien, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        wynik.append(format_datetime(d + timedelta(seconds=min(nr, 86399))))
    return wynik[::-1]


def zbuduj(baza):
    lista = [(i, m) for i, m in baza.items() if m["kategoria"][:1] and m["kategoria"][0] not in POMIJANE]
    w = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:media="http://search.yahoo.com/mrss/">',
         "<channel>", "<title>LibertyCity: GTA 6 (od najnowszych)</title>", f"<link>{LISTA}</link>",
         "<description>Nieoficjalna lista modow do GTA 6 z LibertyCity</description>", "<language>en</language>"]
    for (_, m), data in zip(lista, daty(lista)):
        w += ["<item>", f"<title>{escape(m['tytul'])}</title>", f"<link>{escape(m['link'])}</link>",
              f"<guid isPermaLink=\"true\">{escape(m['link'])}</guid>", f"<pubDate>{data}</pubDate>"]
        if m["autor"]:
            w.append(f"<dc:creator>{escape(m['autor'])}</dc:creator>")
        w += [f"<category>{escape(k)}</category>" for k in m["kategoria"][-1:]]
        w.append(f"<description>{escape(m['opis'])}</description>")
        if m["obraz"]:
            w.append(f"<media:thumbnail url={quoteattr(m['obraz'])}/>")
        w.append("</item>")
    w += ["</channel>", "</rss>", ""]
    return "\n".join(w), len(lista)


def main():
    max_stron = int(sys.argv[1]) if len(sys.argv) > 1 else MAX_STRON
    baza = json.loads(BAZA.read_text(encoding="utf-8")) if BAZA.exists() else {}
    baza = zbierz(baza, max_stron)
    xml, ile = zbuduj(baza)
    BAZA.write_text(json.dumps(baza, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    RSS.write_text(xml, encoding="utf-8", newline="\n")
    print(f"Gotowe: {ile} modow w rss.xml, {len(baza)} pozycji w bazie")


if __name__ == "__main__":
    main()
