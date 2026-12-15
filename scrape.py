#!/usr/bin/env python3
"""Collects press arrest-log PDFs from CT police sites into a private candidate file.

Keeps a rolling 30-day window. Never publishes candidate records.
Never copies addresses, birth dates, or remarks. Respects each site's robots.txt.
"""
import argparse
import datetime as dt
import os
from pathlib import Path
from zoneinfo import ZoneInfo
import hashlib
import io
import json
import re
import time
from urllib.parse import urljoin, urlparse
from html import unescape
from urllib.robotparser import RobotFileParser

import requests

UA = "CT-Arrest-Collector/1.0 (contact: WaterburyNewsNetwork@gmail.com)"  # <- put your email
WINDOW_DAYS = 30
MAX_LOGS = 12      # newest-looking PDFs to read per town per run
OUT = "data.json"

# parser "blocks": logs where each arrest starts with "Name:" (Cheshire, Watertown, Southington*)
# parser "middlebury": logs where "Arrested:" starts each entry and the name follows later
# *Southington's PDF layout has not been verified; the run reports a warning if nothing parses.
TOWNS = [
    {"town": "Bristol", "parser": "blocks",
     "index": "https://www.bristolct.gov/560/Arrest-Blotter",
     "link": r"^/DocumentCenter/View/\d+/[^?#]+" , "newest_last": True},
    {"town": "Cheshire", "parser": "blocks",
     "index": "https://www.cheshirect.gov/211/Arrest-Citation-Logs",
     "link": r"DocumentCenter/View/\d+/[^?]*arrest"},
    {"town": "Watertown/Oakville", "parser": "blocks",
     "index": "https://watertownct.org/departments/police_department/index.php",
     "link": r"arrest.*\.pdf"},
    {"town": "Southington", "parser": "blocks",
     "index": "https://southingtonpolice.org/arrests-log/",
     "link": r"ARREST-LOG.*\.pdf"},
    # Middlebury is a Power BI dashboard (see index.html). To automate it later, add an entry here
    # with "parser": "middlebury" and the page that lists its monthly arrest-log PDFs.
]

DATE = re.compile(r"(?<!\d)(\d{1,2})/(\d{1,2})/(\d{4})(?!\d)")
STATUTE = r"\d+[a-z]{0,2}-\d+[\w()./*]*"

_robots = {}
_last = 0.0


def allowed(url):
    host = urlparse(url)
    base = f"{host.scheme}://{host.netloc}"
    if base not in _robots:
        rp = RobotFileParser(base + "/robots.txt")
        try:
            policy = requests.get(base + "/robots.txt", headers={"User-Agent":UA},
                                  timeout=(5,8), allow_redirects=False)
            if policy.status_code in (404,410):
                rp.allow_all = True
            elif policy.status_code == 200 and not policy.text.lstrip().startswith("<"):
                rp.parse(policy.text.splitlines())
            else:
                rp.disallow_all = True
        except requests.RequestException:
            rp.disallow_all = True
        _robots[base] = rp
    rp = _robots[base]
    return True if rp is None else rp.can_fetch(UA, url)


def get(url):
    global _last
    source_host = (urlparse(url).hostname or "").removeprefix("www.")
    for _ in range(5):
        parsed = urlparse(url)
        if parsed.scheme != "https" or (parsed.hostname or "").removeprefix("www.") != source_host:
            raise PermissionError("Unexpected destination outside the official source site")
        if not allowed(url):
            raise PermissionError("automated access is disallowed or could not be verified")
        time.sleep(max(0, 1.5 - (time.monotonic() - _last)))
        _last = time.monotonic()
        r = requests.get(url, headers={"User-Agent": UA}, timeout=(6,15), allow_redirects=False)
        if r.is_redirect:
            url = urljoin(url, r.headers["Location"])
            continue
        r.raise_for_status()
        return r
    raise RuntimeError("Too many redirects")


def pdf_text(content):
    import pdfplumber  # imported here so the parsers can be tested without it
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        return "\n".join((p.extract_text() or "") for p in pdf.pages)


def find_logs(cfg):
    html = get(cfg["index"]).text
    seen, out = set(), []
    for href in re.findall(r'href=["\']([^"\']+)["\']', html, flags=re.I):
        if re.search(cfg["link"], href, flags=re.I):
            url = urljoin(cfg["index"], unescape(href))
            src = urlparse(url)
            host = (urlparse(cfg["index"]).hostname or "").removeprefix("www.")
            if src.scheme != "https" or (src.hostname or "").removeprefix("www.") != host:
                continue
            if url not in seen:
                seen.add(url)
                out.append(url)
    return (out[::-1] if cfg.get("newest_last") else out)[:MAX_LOGS]


def dates_in(s, today):
    found = []
    for m in DATE.finditer(s):
        try:
            d = dt.date(int(m[3]), int(m[1]), int(m[2]))
        except ValueError:
            continue
        if dt.date(2020, 1, 1) <= d <= today + dt.timedelta(days=1):
            found.append(d)  # drops birth dates and junk like 1919
    return found


def clean_name(raw):
    raw = re.sub(r"\s+", " ", raw).strip(" ,")
    if "," in raw:
        last, first = [p.strip() for p in raw.split(",", 1)]
        raw = f"{first} {last}"
    return raw.title()


def clean_charge(desc):
    desc = re.sub(rf"^(?:{STATUTE}\s+)+", "", desc.strip())
    desc = re.sub(r"\s+\d{1,2}/\d{1,2}/\d{4}.*$", "", desc)
    desc = re.sub(r"\s+", " ", desc).strip().title()
    return re.sub(r"(\d)(St|Nd|Rd|Th)\b", lambda m: m[1] + m[2].lower(), desc)


def uniq(items):
    return list(dict.fromkeys(i for i in items if i))


def parse_blocks(text, today):
    out = []
    for blk in re.split(r"(?im)(?=^\s*Name:\s*\S)", text):
        m = re.match(r"(?i)\s*Name:[ \t]*([A-Za-z][^\r\n]+)", blk)
        if not m:
            continue
        name = re.split(r"(?i)\s+(?:Address|Arrest Date|Court Date|D\.O\.B\.?)\s*:", m[1])[0]
        age = re.search(r"(\d{1,3})\s+years old as of Arrest Date|\bAge:[ \t]*(\d{1,3})", blk, re.I)
        age = int(age[1] or age[2]) if age else None
        if age is not None and age < 18:
            continue
        date = None
        for line in blk.splitlines():
            label = re.search(r"\b(?:Arrest Date|Date of Arrest|Arrested)[ \t]*:", line, re.I)
            if label:
                explicit = re.split(r"\bCourt Date\s*:", line[label.end():], maxsplit=1, flags=re.I)[0]
                ds = dates_in(explicit, today)
                if ds:
                    date = ds[0]
                    break
        if date is None:
            # Some press logs print the arrest date on its own line before the case number.
            for stamp in re.finditer(r"(?m)^[ \t]*(\d{1,2}/\d{1,2}/\d{4})[ \t]*\n[ \t]*\d{7,15}[ \t]*$", blk):
                ds = dates_in(stamp[1], today)
                if ds:
                    date = ds[0]
                    break
        charges = []
        for line in blk.splitlines():
            m2 = re.match(rf"\s*({STATUTE})\s+(.*)$", line)
            if m2:
                desc = re.split(r"\s+CNTS:\s*\(\d+\)", m2[2], maxsplit=1, flags=re.I)[0]
                if desc.strip():
                    charges.append(clean_charge(desc))
                continue
            # Alternate PDF extraction order: counts before the statute.
            m2 = re.match(rf"\s*CNTS:\s*\(\d+\)\s*{STATUTE}\s+(.+)$", line, re.I)
            if m2:
                charges.append(clean_charge(m2[1]))
        if date and date <= today and name.strip() and charges:
            out.append({"name":clean_name(name),"date":date,"charges":uniq(charges)})
    return out


def parse_middlebury(text, today):
    out = []
    for p in re.split(r"(?=Arrested:\s*\d{1,2}/\d{1,2}/\d{4})", text)[1:]:
        ds = dates_in(p.split("Court Date")[0], today)
        nm = re.search(r"Name:\s*(.+?)\s+D\.O\.B\.", p, re.S)
        charges = [clean_charge(m[2]) for m in re.finditer(r"^\$[\d,]*\.\d\d(\S+)\s+(.+)$", p, re.M)]
        if ds and nm:
            out.append({"name": clean_name(nm[1]), "date": min(ds), "charges": uniq(charges)})
    return out


PARSERS = {"blocks": parse_blocks, "middlebury": parse_middlebury}


def key(e):
    raw = "|".join([e["town"], e["name"], e["date"], ";".join(e["charges"])])
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser(description="Collect private WNN review candidates; never publish them.")
    ap.add_argument("--output", required=True, help="Private JSON path (not tracked in the public repository)")
    ap.add_argument("--town", choices=[c["town"] for c in TOWNS])
    args = ap.parse_args()
    requested = Path(args.output)
    if requested.is_symlink():
        ap.error("Refusing symlink output")
    out = requested.resolve()
    if out == Path(OUT).resolve():
        ap.error("Candidate output cannot be the public data.json.")
    today = dt.datetime.now(ZoneInfo("America/New_York")).date()
    cutoff = today - dt.timedelta(days=WINDOW_DAYS)
    merged = {}
    status = {}

    for cfg in TOWNS:
        t = cfg["town"]
        if args.town and t != args.town:
            continue
        st = {"status": "ok", "logs_read": 0, "latest": None, "note": ""}
        status[t] = st
        if not cfg["index"]:
            st.update(status="not set up", note="No log page URL configured.")
            continue
        try:
            logs = find_logs(cfg)
        except Exception as ex:
            st.update(status="error", note=f"Could not load log page: {ex}")
            continue
        found = failures = 0
        for url in logs:
            try:
                text = pdf_text(get(url).content)
                for e in PARSERS[cfg["parser"]](text, today):
                    if e["date"] < cutoff:
                        continue
                    rec = {"town": t, "name": e["name"], "date": e["date"].isoformat(),
                           "charges": e["charges"], "source": url}
                    merged[key(rec)] = rec
                    found += 1
                st["logs_read"] += 1
            except Exception as ex:
                failures += 1
                st["note"] = "One or more linked files could not be read."
        if not logs:
            st.update(status="warning", note="Found no PDF links on the log page.")
        elif failures == len(logs):
            st.update(status="error", note="Could not read any linked PDFs.")
        elif found == 0:
            st.update(status="warning", note=(st["note"] + " No arrests parsed; no arrests in the window, or the PDF layout changed.").strip())

    arrests = sorted((e for e in merged.values() if e["date"] >= cutoff.isoformat()),
                     key=lambda e: (e["date"], e["town"], e["name"]), reverse=True)
    for e in arrests:
        s = status.get(e["town"])
        if s and (s["latest"] is None or e["date"] > s["latest"]):
            s["latest"] = e["date"]
    payload = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
               "window_days": WINDOW_DAYS, "arrests": arrests, "towns": status}
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=1)
    for t, s in status.items():
        print(f"{t}: {s['status']} ({s['logs_read']} logs) {s['note']}")


if __name__ == "__main__":
    main()
