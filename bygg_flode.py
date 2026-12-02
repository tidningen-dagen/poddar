#!/usr/bin/env python3
"""
Slår ihop Dagens Libsyn-flöden till en JSON-fil för poddspelaren på dagen.se/podd.

Kräver bara Python 3.9+ (inga extra paket).
Kör:  python3 bygg_flode.py               -> skriver poddar.json i samma mapp
      python3 bygg_flode.py --ut public/poddar.json

Om ett flöde inte går att hämta återanvänds avsnitten för den podden från
den förra poddar.json, så sidan aldrig tappar en podd tillfälligt.
Skriptet avslutas med felkod bara om INGET flöde gick att hämta.
"""
import argparse
import email.utils
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

# Samma namn och ordning som i poddspelare.html. Lägg till en rad när en ny podd startar.
PODDAR = [
    ("Dagens människa",   "https://rss.libsyn.com/shows/135368/destinations/835184.xml"),
    ("5 minuter med Gud", "https://rss.libsyn.com/shows/456483/destinations/3842052.xml"),
    ("Dagens föräldrar",  "https://rss.libsyn.com/shows/575635/destinations/4985160.xml"),
    ("Morgonmötet",       "https://rss.libsyn.com/shows/484383/destinations/4127277.xml"),
    ("Läsarpodden",       "https://rss.libsyn.com/shows/97289/destinations/503375.xml"),
    ("Dagen dokumentär",  "https://rss.libsyn.com/shows/304781/destinations/2435030.xml"),
]
TEXTLANGD = 1000  # max antal tecken av beskrivningen (kapas vid helt ord)
IT = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"


def sekunder(varde):
    """'37:10', '1:02:03' eller '2230' -> sekunder."""
    try:
        s = 0
        for del_ in (varde or "").strip().split(":"):
            s = s * 60 + int(float(del_))
        return s
    except ValueError:
        return 0


def ren_text(html_text):
    text = re.sub(r"<[^>]+>", " ", html_text or "")
    text = re.sub(r"\s+", " ", html.unescape(text)).strip()
    if len(text) > TEXTLANGD:
        text = text[:TEXTLANGD].rsplit(" ", 1)[0] + " …"
    return text


def las_flode(namn, xml_bytes):
    kanal = ET.fromstring(xml_bytes).find("channel")
    kanalbild = kanal.findtext("image/url") or (kanal.find(f"{IT}image").get("href") if kanal.find(f"{IT}image") is not None else None)
    avsnitt = []
    for item in kanal.findall("item"):
        enc = item.find("enclosure")
        if enc is None or not enc.get("url"):
            continue
        pub = item.findtext("pubDate")
        try:
            datum = email.utils.parsedate_to_datetime(pub).astimezone(timezone.utc)
        except (TypeError, ValueError):
            continue
        bild = item.find(f"{IT}image")
        avsnitt.append({
            "id": (item.findtext("guid") or enc.get("url")).strip(),
            "podd": namn,
            "titel": (item.findtext("title") or "").strip(),
            "datum": datum.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "ljud": enc.get("url"),
            "bild": bild.get("href") if bild is not None else kanalbild,
            "langd": sekunder(item.findtext(f"{IT}duration")),
            "text": ren_text(item.findtext("description")),
            "lank": (item.findtext("link") or "").strip(),
        })
    return avsnitt


def hamta(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Dagen poddsida (webb@dagen.se)"})
    with urllib.request.urlopen(req, timeout=30) as svar:
        return svar.read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ut", default=str(Path(__file__).with_name("poddar.json")))
    args = ap.parse_args()
    ut = Path(args.ut)

    tidigare = {}
    if ut.exists():
        try:
            for a in json.loads(ut.read_text(encoding="utf-8")).get("avsnitt", []):
                tidigare.setdefault(a["podd"], []).append(a)
        except (ValueError, KeyError):
            pass

    alla, lyckade, fel = [], 0, []
    for namn, url in PODDAR:
        try:
            avsnitt = las_flode(namn, hamta(url))
            if not avsnitt:
                raise ValueError("inga avsnitt i flödet")
            alla += avsnitt
            lyckade += 1
            print(f"OK   {namn}: {len(avsnitt)} avsnitt")
        except Exception as e:  # noqa: BLE001 – ett trasigt flöde får inte stoppa de andra
            fel.append(namn)
            alla += tidigare.get(namn, [])
            print(f"FEL  {namn}: {e} – använder {len(tidigare.get(namn, []))} sparade avsnitt", file=sys.stderr)

    if lyckade == 0:
        print("Inget flöde kunde hämtas – poddar.json lämnas orörd.", file=sys.stderr)
        sys.exit(1)

    alla.sort(key=lambda a: a["datum"], reverse=True)
    data = {
        "uppdaterad": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "fel": fel,
        "avsnitt": alla,
    }
    ut.parent.mkdir(parents=True, exist_ok=True)
    tmp = ut.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(ut)
    print(f"Skrev {ut} – {len(alla)} avsnitt, {ut.stat().st_size // 1024} kB")


if __name__ == "__main__":
    main()
