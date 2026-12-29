"""Buduje rankingi LibertyCity jako kanaly RSS dla sklepu w Tequili.

Tequila nie umie sortowac po pobraniach, uklada mody tylko po dacie. Dlatego
kazdy ranking to osobny kanal ze sztucznymi, starymi datami w kolejnosci miejsc.
Stare daty trzymaja tez rankingi pod prawdziwymi nowosciami w widoku wszystkich.
Rankingi odswiezaja sie najwyzej co CO_ILE godzin, zeby nie meczyc strony.
"""
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape, quoteattr

from aktualizuj import KATALOG, LISTA, POMIJANE, PRZERWA, mody_ze_strony, pobierz

STRON = 30  # 10 pozycji na strone
CO_ILE = 5.5  # godzin
DNI = 7
START = datetime(2001, 1, 1, tzinfo=timezone.utc)  # sztuczna data, wyznacza tylko kolejnosc
MNOZNIK = {"": 1, "K": 1000, "M": 1000000}


def karty(html):
    """Liczby, ktorych nie ma w danych ld+json: pobrania i ocena."""
    wynik = {}
    for blok in re.split(r'<div class="fileblock', html)[1:]:
        nr = re.search(r"id='file-id-(\d+)'", blok)
        if not nr:
            continue
        pob = re.search(r'fa-download1"[^>]*></i>\s*([\d.,]+)\s*([KM]?)\s*<', blok)
        dane = wynik[nr[1]] = {}
        if pob:
            dane["pobrania"] = round(float(pob[1].replace(",", "")) * MNOZNIK[pob[2]])
    for m in re.finditer(r'"downloadUrl":\s*"[^"]*/gta-6/(\d+)-(.*?)(?="downloadUrl"|</script>)', html, re.S):
        ocena = re.search(r'"ratingValue":\s*"([\d.]+)"', m[2])
        if ocena:
            wynik.setdefault(m[1], {})["ocena"] = float(ocena[1])
    return wynik


def zbierz(sort, stron):
    wynik = {}
    for nr in range(1, stron + 1):
        html = pobierz(f"{LISTA}{sort}/" + (f"page-{nr}/" if nr > 1 else ""))
        strona = mody_ze_strony(html) if html else {}
        if not strona:
            if nr == 1:
                raise SystemExit(f"{sort}: pusta pierwsza strona. Rankingi zostaja bez zmian.")
            break
        liczby = karty(html)
        for i, m in strona.items():
            wynik.setdefault(i, {**m, **liczby.get(i, {})})
        time.sleep(PRZERWA)
    print(f"{sort}: {len(wynik)} pozycji", flush=True)
    return {i: m for i, m in wynik.items() if m["kategoria"][:1] and m["kategoria"][0] not in POMIJANE}


def skrot(ile):
    return f"{ile / 1000:.1f}".removesuffix(".0") + "K" if ile >= 1000 else str(ile)


def zapisz(plik, nazwa, mody, pole="pobrania"):
    w = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:media="http://search.yahoo.com/mrss/">',
         "<channel>", f"<title>{escape(nazwa)}</title>", f"<link>{LISTA}</link>",
         "<description>Nieoficjalny ranking modow do GTA 6 z LibertyCity</description>", "<language>en</language>"]
    for nr, m in enumerate(mody.values(), 1):
        liczby = [f"#{nr}"]
        if m.get("pobrania"):
            liczby.append(f"{skrot(m['pobrania'])} downloads")
        if m.get("ocena"):
            liczby.append(f"rating {m['ocena']:g}/10")
        # Tequila nie pokazuje opisu na kafelkach, wiec miejsce i liczba sa w nazwie
        liczba = f"{m.get('ocena', 0):g}/10" if pole == "ocena" else skrot(m.get("pobrania", 0))
        # przecinek, bo liczbe z kropka Tequila bierze za wersje moda
        tytul = f"#{nr} · {liczba.replace('.', ',')} · {m['tytul']}"
        w += ["<item>", f"<title>{escape(tytul)}</title>", f"<link>{escape(m['link'])}</link>",
              f"<guid isPermaLink=\"true\">{escape(m['link'])}</guid>",
              f"<pubDate>{format_datetime(START - timedelta(days=nr))}</pubDate>"]
        if m["autor"]:
            w.append(f"<dc:creator>{escape(m['autor'])}</dc:creator>")
        w += [f"<category>{escape(k)}</category>" for k in m["kategoria"][-1:]]
        w.append(f"<description>{escape(' · '.join(liczby) + ' — ' + m['opis'])}</description>")
        if m["obraz"]:
            w.append(f"<media:thumbnail url={quoteattr(m['obraz'])}/>")
        w.append("</item>")
    w += ["</channel>", "</rss>", ""]
    (KATALOG / plik).write_text("\n".join(w), encoding="utf-8", newline="\n")
    print(f"{plik}: {len(mody)} modow")


def main():
    stron = int(sys.argv[1]) if len(sys.argv) > 1 else STRON
    znacznik = KATALOG / "rankingi-data.txt"
    teraz = datetime.now(timezone.utc)
    if len(sys.argv) < 2 and znacznik.exists():
        if teraz - datetime.fromisoformat(znacznik.read_text().strip()) < timedelta(hours=CO_ILE):
            print("Rankingi sa swieze, pomijam")
            return
    pobierane, oceniane = zbierz("sort-hitsD", stron), zbierz("sort-ratingD", stron)
    od = (teraz - timedelta(days=DNI)).strftime("%Y-%m-%d")
    zapisz("najczesciej-pobierane.xml", "LibertyCity: najczesciej pobierane", pobierane)
    zapisz("najwyzej-oceniane.xml", "LibertyCity: najwyzej oceniane", oceniane, "ocena")
    zapisz("popularne-7-dni.xml", "LibertyCity: popularne z 7 dni",
           {i: m for i, m in pobierane.items() if m["data"] >= od})
    znacznik.write_text(teraz.isoformat(timespec="seconds") + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
