#!/usr/bin/env python3
"""Write the public feed from the separately reviewed list, never raw intake."""
import argparse
import datetime as dt
import json
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

ALLOWED_SOURCES = {"www.bristolct.gov","bristolct.gov","www.cheshirect.gov","cheshirect.gov",
                   "southingtonpolice.org","www.southingtonpolice.org","watertownct.org",
                   "www.watertownct.org","app.powerbi.com","app.powerbigov.us"}
TOWNS = {"Bristol","Cheshire","Middlebury","Naugatuck","Plymouth/Terryville","Prospect",
         "Southbury","Southington","Thomaston","Torrington","Waterbury","Watertown/Oakville","Wolcott","Woodbury"}


def build(approved, source_status, today):
    seen = set()
    out = []
    for raw in approved:
        if not isinstance(raw, dict) or raw.get("status") != "APPROVED" or raw.get("adult_verified") is not True:
            continue
        try:
            date = dt.date.fromisoformat(raw.get("date", ""))
            src = urlsplit(raw.get("source", ""))
        except (ValueError, TypeError):
            continue
        name, town, charges = raw.get("name"), raw.get("town"), raw.get("charges")
        if (not isinstance(name, str) or not name.strip() or town not in TOWNS or
            not isinstance(charges,list) or not charges or
            not all(isinstance(c,str) and c.strip() for c in charges) or src.scheme != "https" or
            src.hostname not in ALLOWED_SOURCES or src.username or src.password or
            not today-dt.timedelta(days=29) <= date <= today):
            continue
        key=(town,date,name.strip().casefold(),tuple(sorted(c.strip().casefold() for c in charges)))
        if key in seen:
            continue
        seen.add(key)
        out.append({"town":town,"date":date.isoformat(),"name":name.strip(),
                    "charges":[c.strip() for c in charges],"source":src.geturl()})
    towns = {}
    for town, st in source_status.items():
        if town not in TOWNS or not isinstance(st,dict):
            continue
        state = st.get("status")
        note = (
            "Automated collection is unavailable; consult the official source." if state=="error" else
            "No usable new records were extracted. This does not mean no arrests occurred." if state=="warning" else
            "Source checked; records appear here only after editorial review."
        )
        towns[town]={"status":state if state in ("ok","warning","error") else "not checked",
                     "note":note, "latest":None}
    for e in out:
        s=towns.setdefault(e["town"],{"status":"reviewed only","note":"","latest":None})
        s["latest"]=max(s["latest"] or "",e["date"])
    return {"updated":dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "window_days":30,"arrests":sorted(out,key=lambda e:(e["date"],e["town"],e["name"]),reverse=True),
            "towns":towns}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--approved", default="approved.json")
    p.add_argument("--status")
    p.add_argument("--output", default="data.json")
    args=p.parse_args()
    approved=json.loads(Path(args.approved).read_text(encoding="utf-8"))
    status=json.loads(Path(args.status).read_text(encoding="utf-8")).get("towns",{}) if args.status else {}
    if not isinstance(approved,list) or not isinstance(status,dict):
        p.error("Unexpected input format")
    result=build(approved,status,dt.datetime.now(ZoneInfo("America/New_York")).date())
    out=Path(args.output)
    tmp=out.with_suffix(out.suffix+".tmp")
    tmp.write_text(json.dumps(result,indent=1)+"\n",encoding="utf-8")
    tmp.replace(out)


if __name__ == "__main__":
    main()
