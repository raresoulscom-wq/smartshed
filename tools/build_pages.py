"""Build one public page per NYC building with an active sidewalk shed.

Runs nightly in GitHub Actions (.github/workflows/shed-pages.yml) using only public
NYC Open Data and the Python standard library. Pages hold absolute dates only; the
small script shed.js fills in "3 years ago" / "in 12 days" and today's penalty rate
in the reader's browser, so a page's file changes only when its permit data changes.

Usage:
  python tools/build_pages.py                 # fetch live data and build into ./sheds
  python tools/build_pages.py --fixture f.json  # build from saved rows (testing)
"""
import argparse
import hashlib
import html
import json
import time
import re
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path

SITE = "https://raresoulscom-wq.github.io/smartshed"
API = "https://data.cityofnewyork.us/resource/"
PERMITS, FACADES = "rbx6-tga4", "xubg-57si"
SIGNUP = "https://t.me/smartshedbot?start=signup_page"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "sheds"
BOROUGHS = ["Manhattan", "Brooklyn", "Queens", "Bronx", "Staten Island"]
PLACEHOLDER_BINS = {"1000000", "2000000", "3000000", "4000000", "5000000"}
LEN = re.compile(r"(\d{1,4}(?:\.\d+)?)\s*(?:'|-)?\s*(?:L\.?\s?F\.?|LIN(?:EAR)?\.?\s*F(?:EE)?T|LINEAL\s*F(?:EE)?T|"
                 r"FT\.?\s*LONG|FEET\s*LONG)\b", re.I)
e = html.escape


# ---------- data ----------

def soda(dataset, params):
    url = f"{API}{dataset}.json?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "SmartShedPages/1.0"})
    for attempt in range(4):              # the city's API sometimes answers 503 for a minute
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as err:
            if attempt == 3 or (isinstance(err, urllib.error.HTTPError) and err.code < 500 and err.code != 429):
                raise
            time.sleep(30 * (attempt + 1))


def fetch_active(today: date) -> list[dict]:
    """Active sidewalk shed jobs (same rules as the lookup page and the main app)."""
    where = "work_type='Sidewalk Shed'"
    rows, offset = [], 0
    while True:
        batch = soda(PERMITS, {
            "$select": "job_filing_number, min(issued_date) AS first_issued, max(expired_date) AS expires, "
                       "max(bin) AS bin, max(house_no) AS house_no, max(street_name) AS street_name, "
                       "max(borough) AS borough, max(applicant_business_name) AS applicant, "
                       "max(job_description) AS description",
            "$where": where, "$group": "job_filing_number",
            "$having": f"max(expired_date) >= '{today.isoformat()}'",
            "$order": "job_filing_number", "$limit": 50000, "$offset": offset})
        rows += batch
        if len(batch) < 50000:
            break
        offset += 50000
    signed_off = {r["job_filing_number"] for r in soda(PERMITS, {
        "$select": "job_filing_number", "$group": "job_filing_number",
        "$where": f"{where} AND permit_status='Signed-off' AND expired_date >= '{today.isoformat()}'",
        "$limit": 100000})}
    return [r for r in rows if r["job_filing_number"] not in signed_off and r.get("first_issued")]


def fetch_facades(bins) -> dict:
    """Latest facade (FISP) filing per building: highest cycle, then latest filing date."""
    bins = sorted(bins)
    best = {}
    for i in range(0, len(bins), 200):
        part = bins[i:i + 200]
        for r in soda(FACADES, {"$select": "bin,current_status,filing_date,cycle,qewi_bus_name",
                                "$where": "bin in(" + ",".join(f"'{b}'" for b in part) + ")", "$limit": 50000}):
            b = str(r.get("bin") or "").split(".")[0]
            rank = (int(r["cycle"]) if str(r.get("cycle") or "").isdigit() else 0, r.get("filing_date") or "")
            if b and (b not in best or rank > best[b][0]):
                best[b] = (rank, r)
    return {b: r for b, (rank, r) in best.items()}


# ---------- shaping ----------

def day(v) -> str | None:
    return str(v)[:10] if v else None


def nice_street(s: str) -> str:
    return " ".join(w.capitalize() if not re.match(r"^\d", w) else w.lower() for w in (s or "").split())


def slugify(s: str) -> str:
    return re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9]+", "-", s.lower())).strip("-")


def add_years(d: date, n: int) -> date:
    try:
        return d.replace(year=d.year + n)
    except ValueError:            # Feb 29
        return d.replace(year=d.year + n, day=28)


def parse_length(text: str):
    v = [float(m.group(1)) for m in LEN.finditer(text or "")]
    v = [x for x in v if 4 <= x <= 2000]
    return int(max(v)) if v else None


def buildings(rows: list[dict]) -> dict:
    """Group shed jobs by building (BIN, or the address when the BIN is a placeholder)."""
    out = {}
    for r in rows:
        b = str(r.get("bin") or "").split(".")[0]
        boro = (r.get("borough") or "").title()
        house = (r.get("house_no") or "").strip()
        street = " ".join((r.get("street_name") or "").split())
        if boro not in BOROUGHS or not house or not street:
            continue
        key = b if re.fullmatch(r"\d{7}", b) and b not in PLACEHOLDER_BINS else f"{boro}|{house}|{street}"
        g = out.setdefault(key, {"bin": b if key == b else "", "borough": boro, "house": house, "street": street,
                                 "jobs": []})
        g["jobs"].append({"job": r["job_filing_number"], "first": day(r["first_issued"]), "expires": day(r.get("expires")),
                          "applicant": " ".join((r.get("applicant") or "").split()),
                          "length": parse_length(r.get("description"))})
    for g in out.values():
        g["jobs"].sort(key=lambda j: j["first"])
    return out


# ---------- pages ----------

def head(title, desc, canonical, depth):
    up = "../" * depth
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{e(canonical)}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;700&family=Public+Sans:wght@400;600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{up}sheds/shed.css">
</head>
<body>
<header class="bar"><div class="wrap">
  <a class="brand" href="{up}index.html">Smart Shed</a>
  <nav aria-label="Main"><a href="{up}sheds/index.html">All NYC sheds</a><a href="{up}lookup.html">Shed lookup</a></nav>
</div></header>
"""


def foot(depth):
    up = "../" * depth
    return f"""<footer><div class="wrap">From NYC Department of Buildings permit data (DOB NOW: Build) and facade filings,
on NYC Open Data. Penalty figures are estimates, not legal advice. <a href="{up}index.html">Smart Shed</a>,
PO Box 268, New York, NY 10039.</div></footer>
<script src="{up}sheds/shed.js" defer></script>
</body>
</html>
"""


def fmt(d: str) -> str:
    x = date.fromisoformat(d)
    return f"{x:%b} {x.day}, {x.year}"


def t(d: str, rel=True) -> str:
    """An absolute date; shed.js adds 'in 12 days' / '3 years ago' next to it."""
    return f'<time datetime="{d}"{" data-rel" if rel else ""}>{fmt(d)}</time>'


def building_page(g: dict, facade: dict | None, path: str) -> tuple[str, str, str]:
    addr = f"{g['house']} {nice_street(g['street'])}"
    first = g["jobs"][0]["first"]
    since = date.fromisoformat(first)
    title = f"{addr}, {g['borough']}: sidewalk shed dates | Smart Shed"
    desc = (f"Sidewalk shed at {addr}, {g['borough']}, up since {since:%B} {since.year}. Permit renewal, 90-day "
            "progress report and Local Law 48 penalty dates from NYC DOB data.")
    cards = []
    for j in g["jobs"]:
        f = date.fromisoformat(j["first"])
        d180 = date.fromordinal(f.toordinal() + 180).isoformat()
        rows = [(j["first"], "Shed permit first issued"), (d180, "180 days up: penalties can apply"),
                (add_years(f, 3).isoformat(), "Rate rises to $100 per foot"),
                (add_years(f, 4).isoformat(), "Rate rises to $200 per foot")]
        if j["expires"]:
            rows.append((j["expires"], "Permit expires: renewal and 90-day progress report due"))
        rows.sort()
        lis = "".join(f'<li><span>{e(txt)}</span>{t(d)}</li>' for d, txt in rows)
        length = (f'<p class="len">Length on the permit: <strong>{j["length"]} ft</strong></p>' if j["length"] else
                  '<p class="len">The permit doesn\'t state the shed\'s length.</p>')
        cards.append(f"""<article class="shed">
  <h2>{'Shed permit ' + e(j['job']) if len(g['jobs']) > 1 else 'The shed'}</h2>
  <p class="meta">Permit {e(j['job'])}{('. Filed by ' + e(j['applicant'])) if j['applicant'] else ''}.</p>
  <div class="cols">
    <div><h3>Key dates</h3><ol class="dates">{lis}</ol></div>
    <div class="money" data-first="{j['first']}"{f' data-length="{j["length"]}"' if j['length'] else ''}>
      <h3>Local Law 48 rate</h3>
      <output>See dates</output>
      <p class="per">per foot of shed, for each month with no work in progress, up to $6,000 a month.</p>
      {length}
    </div>
  </div>
</article>""")
    fac = ""
    if facade:
        st = (facade.get("current_status") or "").upper()
        fac = (f'<p class="facade">Latest facade (FISP) filing: <strong>{e(st or "status not listed")}</strong>'
               + (f", cycle {e(str(facade['cycle']))}" if facade.get("cycle") else "")
               + (f", filed {fmt(day(facade['filing_date']))}" if facade.get("filing_date") else "")
               + (f", by {e(facade['qewi_bus_name'].rstrip('.'))}" if facade.get("qewi_bus_name") else "") + ".</p>")
    live = f"../../lookup.html?for={urllib.parse.quote(addr)}&bins={g['bin']}" if g["bin"] else "../../lookup.html"
    body = f"""<div class="hero"><div class="wrap">
  <p class="crumb"><a href="../index.html">All NYC sheds</a> / <a href="index.html">{e(g['borough'])}</a></p>
  <h1>Sidewalk shed at {e(addr)}, {e(g['borough'])}</h1>
  <p>Up since {t(first)}. {len(g['jobs'])} active shed permit{'s' if len(g['jobs']) > 1 else ''} at this building{(', BIN ' + g['bin']) if g['bin'] else ''}.</p>
</div></div>
<main class="wrap">
{''.join(cards)}
{fac}
<div class="cta"><p>Smart Shed keeps this shed's weekly progress log from one photo a week, drafts each 90-day progress
report for the engineer, and warns you before every date above.</p>
<a class="btn" href="{SIGNUP}">Track it free for 30 days</a>
<a class="more" href="{e(live)}">Check today's permit data</a></div>
</main>"""
    return title, desc, body


def ended_page(m: dict) -> tuple[str, str, str]:
    title = f"{m['addr']}, {m['borough']}: sidewalk shed | Smart Shed"
    desc = f"No active sidewalk shed permit at {m['addr']}, {m['borough']} since {fmt(m['ended_on'])}."
    body = f"""<div class="hero"><div class="wrap">
  <p class="crumb"><a href="../index.html">All NYC sheds</a> / <a href="index.html">{e(m['borough'])}</a></p>
  <h1>{e(m['addr'])}, {e(m['borough'])}</h1>
  <p>No active sidewalk shed permit here since about {fmt(m['ended_on'])}. The last shed went up {fmt(m['first'])}.</p>
</div></div>
<main class="wrap"><div class="cta"><p>Check any NYC address for an active shed and its dates.</p>
<a class="btn" href="../../lookup.html">Look up a shed</a></div></main>"""
    return title, desc, body


def index_pages(active: dict, paths: dict, today: date) -> dict:
    files = {}
    by_boro = {b: [] for b in BOROUGHS}
    for k, g in active.items():
        by_boro[g["borough"]].append((k, g))
    for boro, items in by_boro.items():
        items.sort(key=lambda kg: (nice_street(kg[1]["street"]), [int(x) if x.isdigit() else 0
                                                                for x in re.findall(r"\d+", kg[1]["house"])] or [0]))
        rows = "".join(
            f'<tr><td><a href="{Path(paths[k]).name}">{e(g["house"])} {e(nice_street(g["street"]))}</a></td>'
            f'<td>{date.fromisoformat(g["jobs"][0]["first"]).year}</td><td>{e(g["jobs"][0]["applicant"])}</td></tr>'
            for k, g in items)
        title = f"Sidewalk sheds in {boro}: every active shed and its dates | Smart Shed"
        desc = f"All {len(items)} buildings in {boro} with an active sidewalk shed permit, from NYC DOB data."
        body = f"""<div class="hero"><div class="wrap">
  <p class="crumb"><a href="../index.html">All NYC sheds</a></p>
  <h1>Sidewalk sheds in {boro}</h1><p>{len(items):,} buildings with an active shed permit, by street.</p>
</div></div>
<main class="wrap"><div class="tablewrap"><table class="list"><thead><tr><th>Building</th><th>Up since</th>
<th>Contractor</th></tr></thead><tbody>{rows}</tbody></table></div></main>"""
        files[f"sheds/{slugify(boro)}/index.html"] = (head(title, desc, f"{SITE}/sheds/{slugify(boro)}/index.html", 2)
                                                      + body + foot(2))
    oldest = sorted(active.items(), key=lambda kg: kg[1]["jobs"][0]["first"])[:25]
    old_rows = "".join(
        f'<tr><td><a href="{e(paths[k][len("sheds/"):])}">{e(g["house"])} {e(nice_street(g["street"]))}</a>, '
        f'{e(g["borough"])}</td><td>{t(g["jobs"][0]["first"], rel=False)}</td></tr>' for k, g in oldest)
    boro_rows = "".join(f'<li><a href="{slugify(b)}/index.html">{b}</a>: {len(by_boro[b]):,} buildings</li>'
                        for b in BOROUGHS)
    total = sum(len(v) for v in by_boro.values())
    title = "Every active sidewalk shed in NYC, with its permit and penalty dates | Smart Shed"
    desc = (f"{total:,} NYC buildings have an active sidewalk shed permit. See each shed's renewal, 90-day progress "
            "report and Local Law 48 penalty dates.")
    body = f"""<div class="hero"><div class="wrap">
  <h1>Every active sidewalk shed in New York City</h1>
  <p>{total:,} buildings have an active shed permit. Each page shows when the shed went up, when its permit and
  90-day progress report are due, and when Local Law 48 penalty rates rise.</p>
</div></div>
<main class="wrap"><h2>By borough</h2><ul class="boros">{boro_rows}</ul>
<h2>Longest-standing sheds</h2><div class="tablewrap"><table class="list"><thead><tr><th>Building</th><th>Up since</th>
</tr></thead><tbody>{old_rows}</tbody></table></div></main>"""
    files["sheds/index.html"] = head(title, desc, f"{SITE}/sheds/index.html", 1) + body + foot(1)
    return files


# ---------- build ----------

def build(rows: list[dict], facades: dict, today: date, out_root: Path = ROOT) -> dict:
    out = out_root / "sheds"
    out.mkdir(exist_ok=True)
    mpath = out / "manifest.json"
    manifest = json.loads(mpath.read_text()) if mpath.exists() else {}
    active = buildings(rows)
    used = {m["path"] for k, m in manifest.items() if k not in active}
    paths, written = {}, 0
    for k, g in sorted(active.items()):
        if k in manifest:
            path = manifest[k]["path"]
        else:
            base = f"sheds/{slugify(g['borough'])}/{slugify(g['house'] + ' ' + g['street'])}"
            path = base + ".html"
            if path in used or path in paths.values():
                path = f"{base}-{g['bin'] or hashlib.sha1(k.encode()).hexdigest()[:6]}.html"
        paths[k] = path
        title, desc, body = building_page(g, facades.get(g["bin"]), path)
        page = head(title, desc, f"{SITE}/{path}", 2) + body + foot(2)
        digest = hashlib.sha1(page.encode()).hexdigest()
        prev = manifest.get(k, {})
        if prev.get("hash") != digest or not (out_root / path).exists():
            (out_root / path).parent.mkdir(parents=True, exist_ok=True)
            (out_root / path).write_text(page)
            written += 1
            prev = {"lastmod": today.isoformat()}
        manifest[k] = {"path": path, "addr": f"{g['house']} {nice_street(g['street'])}", "borough": g["borough"],
                       "first": g["jobs"][0]["first"], "status": "active", "hash": digest,
                       "lastmod": prev.get("lastmod", today.isoformat())}
    ended = 0
    for k, m in manifest.items():
        if k not in active and m.get("status") == "active":
            m.update(status="ended", ended_on=today.isoformat(), lastmod=today.isoformat())
            title, desc, body = ended_page(m)
            (out_root / m["path"]).write_text(head(title, desc, f"{SITE}/{m['path']}", 2) + body + foot(2))
            m["hash"] = ""
            ended += 1
    for rel, content in index_pages(active, paths, today).items():
        p = out_root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists() or p.read_text() != content:
            p.write_text(content)
    urls = [(f"{SITE}/", None), (f"{SITE}/lookup.html", None), (f"{SITE}/sheds/index.html", None)]
    urls += [(f"{SITE}/sheds/{slugify(b)}/index.html", None) for b in BOROUGHS]
    urls += [(f"{SITE}/{m['path']}", m["lastmod"]) for m in sorted(manifest.values(), key=lambda m: m["path"])]
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    sm += [f"<url><loc>{e(u)}</loc>{f'<lastmod>{lm}</lastmod>' if lm else ''}</url>" for u, lm in urls]
    sm.append("</urlset>")
    (out_root / "sitemap.xml").write_text("\n".join(sm) + "\n")
    mpath.write_text(json.dumps(manifest, indent=0, sort_keys=True))
    return {"buildings": len(active), "pages_written": written, "ended": ended, "in_sitemap": len(urls)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", help="JSON file with {'rows': [...], 'facades': {...}}")
    ap.add_argument("--today")
    ap.add_argument("--out", help="site folder to build into (default: this repo)")
    a = ap.parse_args(argv)
    today = date.fromisoformat(a.today) if a.today else datetime.now().date()
    if a.fixture:
        data = json.loads(Path(a.fixture).read_text())
        rows, facades = data["rows"], data.get("facades", {})
    else:
        rows = fetch_active(today)
        if len(rows) < 1000:
            # the city's data looks broken today: don't mark thousands of sheds as ended
            sys.exit(f"only {len(rows)} active shed jobs returned; not rebuilding")
        act = buildings(rows)
        facades = fetch_facades({g["bin"] for g in act.values() if g["bin"]})
    print(json.dumps(build(rows, facades, today, Path(a.out) if a.out else ROOT)))


if __name__ == "__main__":
    main()
