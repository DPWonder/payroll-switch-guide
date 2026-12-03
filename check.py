#!/usr/bin/env python3
"""Checks every page against the site's rules before a publish. Exit 1 on any problem.

  check.py           the page rules, on the pages as build.py would write them
  check.py --built   also reads docs/ (run after build.py): JSON-LD, Markdown copy, sitemap, llms.txt, phone-safety
"""
import csv
import json
import re
import sys
from pathlib import Path

import build

ROOT = Path(__file__).parent
HYPE = r"\b(best|amazing|ultimate|unlock|unlocks|game-chang\w*|must-have|hack|hacks|no-brainer|incredible|cheapest|top-rated|#1)\b"
ADVICE_WORDS = r"\b(you should|we recommend|our pick|our top|we suggest|the winner)\b"
DISPARAGE = r"\b(scam|rip-?off|terrible|awful|worst|avoid at all costs|nightmare|horrible)\b"
FIRST_PERSON = r"\b(I|we) (tested|tried|used|recommend|switched)\b"
NEEDS_FULL = {"provider", "question", "tracker", "offers", "home"}       # full rule set
NEEDS_WHO = {"provider", "question"}                                    # "Who should not switch now"

pages = build.all_pages()
slugs = {p["slug"] for p in pages}
problems = []

# every dollar figure and every "N days / weeks" on a hand-written page must exist in a reading (no figures from memory)
readings = ""
for f in list((ROOT / "research" / "providers").glob("*.csv")) + [ROOT / "research" / "official.csv"]:
    if f.exists():
        readings += f.read_text() + "\n"
readings_norm = readings.replace(",", "")

READING_VALUES = set()
for rs_by_field in build.FACTS.values():
    for rs in rs_by_field.values():
        for r in rs:
            for v in (r["value"], build.sentence(r["value"]), build.md_cell(build.sentence(r["value"]))):
                READING_VALUES.add(v)
for rs in build.OFFICIAL.values():
    for r in rs:
        READING_VALUES.add(build.sentence(r["fact"]))
READING_VALUES = sorted(READING_VALUES, key=len, reverse=True)

# a reading shown to the public must not carry the reader's tool notes
TOOLTALK = re.compile(r"\b(curl|webfetch|the brief|helper|ld\+json|embedded (page )?data|hidden(?! fees?)|page source|script data|structured data|user agent|\brows\b)", re.I)
for slug, by_field in build.FACTS.items():
    if slug not in {p["slug"] for p in build.PROVIDERS}:
        continue
    for rs in by_field.values():
        for r in rs:
            if r["topic"] in ("switching", "offer", "pricing", "leaving") and not build.silent(r["value"]) and TOOLTALK.search(r["value"]):
                problems.append(f"{slug}.csv [{r['field']}]: reader's tool note in a public value: {TOOLTALK.search(r['value']).group(0)!r} in {r['value'][:90]!r}")

# a provider's hand-written opening fact: its figures and its source address must be in that provider's own readings
for p in build.PROVIDERS:
    if p.get("lead"):
        mine = " ".join(r["value"] + " " + r["url"] for rs in build.FACTS[p["slug"]].values() for r in rs).replace("–", "-")
        for num in re.findall(r"\$?\d[\d,.-]*\d|\d", p["lead"].replace("–", "-")):
            if num not in mine:
                problems.append(f"providers.json {p['slug']}: figure {num!r} in its lead is not in its readings")
        if p.get("lead_url") and p["lead_url"] not in mine:
            problems.append(f"providers.json {p['slug']}: lead_url is not a page in its readings")

approved = {v["url"] for v in build.LINKS.values() if v.get("approved")}

for p in pages:
    s, body = p["slug"], p["body"]

    def bad(msg):
        problems.append(f"{s}: {msg}")

    for k in ("title", "slug", "description", "checked", "type"):
        if not p.get(k):
            bad(f"missing {k}")
    if len(p.get("description", "")) > 160:
        bad(f"description is {len(p['description'])} characters (160 at most)")
    if "{{" in body or "{{" in p["title"]:
        bad("unexpanded {{token}}")
    if re.search(r"^[-*] *$", body, re.M):
        bad("empty bullet (a token pointing at a reading that does not exist?)")
    main = body.split("## Sources")[0]
    text = re.sub(r"\]\([^)]*\)", "]", main)
    # what a provider's own page said is a reading, shown under "its page said"; the word rules are for OUR words only
    for v in READING_VALUES:
        text = text.replace(v, " ")
    for pat, what in ((HYPE, "hype word"), (ADVICE_WORDS, "advice wording"), (DISPARAGE, "disparaging word"), (FIRST_PERSON, "first-person claim")):
        for m in re.finditer(pat, text, re.I if what != "first-person claim" else 0):
            ctx = text[max(0, m.start() - 30):m.end() + 20].replace("\n", " ")
            # a provider's own plan or page name may contain a flagged word only inside a quoted reading; none is allowed in our words
            bad(f"{what} '{m.group(0)}' in: ...{ctx}...")
    for u in re.findall(r"\]\((https?://[^)]+)\)", body):
        if re.search(r"(partnerstack|impact\.com|sjv\.io|pxf\.io|shareasale|cj\.com|anrdoezrs|dpbolvw|jdoqocy|tkqlhce|[?&](ref|referral|via|aff|affiliate|utm_source)=)", u, re.I) and u not in approved:
            bad(f"link looks like a referral or tracked link and is not approved in links.json: {u}")
    for target in re.findall(r"\]\((/[^)#]*)", body):
        t = target.strip("/")
        if t and t not in slugs:
            bad(f"broken internal link {target}")
    if p["type"] not in NEEDS_FULL:
        if "information, not tax, legal or payroll advice" not in body and p["type"] != "site":
            bad("no advice line")
        continue
    words = len(body.split())
    if words < 300 or words > 4500:
        bad(f"{words} words (300 to 4500)")
    first = body.split("\n\n", 1)[0]
    if not re.match(r"On [A-Z][a-z]+ \d{1,2}, \d{4}, ", first):
        bad("first sentence is not a dated fact (must start 'On <Month D, YYYY>, ')")
    if "](http" not in first:
        bad("first paragraph does not link its source")
    if len(first.split()) < 14:
        bad("first paragraph is too short to stand alone")
    if "information, not tax, legal or payroll advice" not in body:
        bad("no advice line ('information, not tax, legal or payroll advice')")
    if p["type"] in NEEDS_WHO and "## Who should not switch now" not in body:
        bad("no 'Who should not switch now' section")
    if "## Sources" not in body:
        bad("no Sources section")
    elif len(re.findall(r"\]\(https?://", body.split("## Sources")[1])) < 2:
        bad("fewer than 2 sources")
    n = len(build.faq_pairs(body))
    if n != 3:
        bad(f"{n} quick answers (3 needed)")
    if p["title"] != "" and p["type"] in ("provider", "question", "tracker", "offers") and not p["title"].rstrip().endswith("?"):
        bad("title is not the searcher's question")
    if p["type"] != "provider":            # provider pages are generated from the readings, so their figures are readings
        for m in re.finditer(r"\$\d[\d,]*(?:\.\d+)?", main):
            if m.group(0).replace(",", "") not in readings_norm:
                bad(f"dollar figure {m.group(0)} is not in any reading")
    c = p.get("cta")
    if p["type"] == "provider":
        if not c:
            bad("no call to action")
        elif not c["sponsored"] and "not a referral link" not in c["note"]:
            bad("plain link not labelled 'not a referral link'")
        elif c["sponsored"] and "earn" not in c["note"]:
            bad("referral link without what the site owner earns")

if "--built" in sys.argv:
    docs = ROOT / "docs"
    sm = (docs / "sitemap.xml").read_text() if (docs / "sitemap.xml").exists() else ""
    llms = (docs / "llms.txt").read_text() if (docs / "llms.txt").exists() else ""
    for p in pages:
        d = docs if p["slug"] == "index" else docs / p["slug"]
        url = build.SITE if p["slug"] == "index" else f"{build.SITE}{p['slug']}/"
        f = d / "index.html"
        if not f.exists():
            problems.append(f"{p['slug']}: not built")
            continue
        h = f.read_text()
        if not (d / "index.md").exists():
            problems.append(f"{p['slug']}: no Markdown copy")
        if f"<loc>{url}</loc>" not in sm:
            problems.append(f"{p['slug']}: not in sitemap")
        if p["slug"] != "index" and f"({url})" not in llms:
            problems.append(f"{p['slug']}: not in llms.txt")
        if 'name="viewport"' not in h or f'rel="canonical" href="{url}"' not in h:
            problems.append(f"{p['slug']}: viewport or canonical missing")
        if h.count("<h1>") != 1:
            problems.append(f"{p['slug']}: {h.count('<h1>')} h1 tags")
        for m in re.finditer(r"<img\b[^>]*>", h):
            if " src=" not in m.group(0):
                problems.append(f"{p['slug']}: <img> without src")
        if "<table>" in h.replace('<div class="tw"><table>', ""):
            problems.append(f"{p['slug']}: a table outside its scroll box (would widen a phone)")
        if p["type"] in NEEDS_FULL:
            faq = [json.loads(x) for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S)]
            faq = [x for x in faq if x.get("@type") == "FAQPage"]
            if not faq or len(faq[0]["mainEntity"]) != 3:
                problems.append(f"{p['slug']}: FAQPage JSON-LD does not hold 3 questions")
    for name in ("robots.txt", "llms.txt", "sitemap.xml", f"{build.KEY}.txt", "404.html", "data/provider-facts.csv"):
        if not (docs / name).exists():
            problems.append(f"docs/{name} missing")
    for forbidden in ("BRIEF.md", "RESUME.md", "GROWTH.md", "RUNBOOK.md", "CLAUDE.md"):
        if (docs / forbidden).exists():
            problems.append(f"docs/{forbidden} must not be published")

print(f"{len(pages)} pages checked, {len(problems)} problems")
for x in problems:
    print(" -", x)
long_titles = sorted(((len(p["title"]), p["slug"]) for p in pages if len(p.get("title", "")) > 75), reverse=True)
if long_titles:
    print(f"note: {len(long_titles)} titles are over 75 characters (search results cut them)")
sys.exit(1 if problems else 0)
