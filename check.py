#!/usr/bin/env python3
"""Checks every page against the site's rules before a publish. Exit 1 on any problem.

  check.py           the page rules, on the pages as build.py would write them
  check.py --built   also reads docs/ (run after build.py): JSON-LD, Markdown copy, sitemap, llms.txt, phone-safety
"""
import csv
import json
import os
import re
import struct
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import build

ROOT = Path(__file__).parent
HYPE = r"\b(best|amazing|ultimate|unlock|unlocks|game-chang\w*|must-have|hack|hacks|no-brainer|incredible|cheapest|top-rated|#1)\b"
ADVICE_WORDS = r"\b(you should|we recommend|our pick|our top|we suggest|the winner)\b"
DISPARAGE = r"\b(scam|rip-?off|terrible|awful|worst|avoid at all costs|nightmare|horrible)\b"
FIRST_PERSON = r"\b(I|we) (tested|tried|used|recommend|switched)\b"
NEEDS_FULL = {"provider", "question", "tracker", "offers", "home"}       # full rule set
NEEDS_WHO = {"provider", "question"}                                    # "Who should not switch now"

def last_publish():
    """The files of docs/ in the last commit; nothing when this is a trial copy without git."""
    r = subprocess.run(["git", "ls-tree", "-r", "--name-only", "HEAD", "docs"], cwd=ROOT, capture_output=True, text=True)
    return [x for x in r.stdout.split("\n") if x.endswith(("/index.html", "/index.md", ".xml", ".txt"))] if (ROOT / ".git").exists() else []


def vanished(names, docs):
    allowed = {s for s in os.environ.get("ALLOW_GONE", "").split(",") if s}
    out = [f"{x}: on the site since the last publish and missing from this build" for x in names
           if not (docs.parent / x).exists() and x.split("/")[1] not in allowed]
    if (ROOT / ".git").exists() and len(names) < 200:
        out.append(f"only {len(names)} files of the last publish could be read: nothing was really compared")
    return out


pages = build.all_pages()
slugs = {p["slug"] for p in pages}
problems = []

# every dollar figure and every "N days / weeks" on a hand-written page must exist in a reading (no figures from memory)
readings = ""
for f in list((ROOT / "research" / "providers").glob("*.csv")) + [ROOT / "research" / "official.csv", ROOT / "research" / "pricing-history.csv"]:  # history lines quote dated past readings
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

# ... nor our own working notes. On 2026-12-21 an assistant told an employer that this site "has inconsistent dates and
# wording": 42 pages printed lines such as "Confirmed unchanged from 2026-12-09" beside a price. A page read again and
# found the same gets a new date_read; a note goes in where_on_page or in a row of topic meta. build.WORKNOTE, read as shown.
PUBLIC_WORDS = set()
for slug, by_field in build.FACTS.items():
    for rs in by_field.values():
        for r in rs:
            if r["topic"] in build.PUBLIC_TOPICS:
                shown = build.sentence(r["value"])
                PUBLIC_WORDS.add(build.md_cell(shown))
                note = build.WORKNOTE.search(shown)
                if note and slug in {p["slug"] for p in build.PROVIDERS}:
                    problems.append(f"{slug}.csv [{r['field']}]: our own working note in a public value: {note.group(0)!r} in {shown[:110]!r}")

for rs in build.OFFICIAL.values():
    for r in rs:
        if build.WORKNOTE.search(r["fact"]):
            problems.append(f"official.csv [{r['question']}]: our own working note in a public fact: {build.WORKNOTE.search(r['fact']).group(0)!r} in {r['fact'][:110]!r}")

# an owner-only reading (topic partner, or meta outside the public meta fields) never reaches a page; an old copy of a
# reading that is public today says nothing owner-only
PRIVATE = set()
for by_field in build.FACTS.values():
    for rs in by_field.values():
        for r in rs:
            if (r["topic"] == "partner" or (r["topic"] == "meta" and r["field"] not in build.META_FIELDS)) \
                    and len(r["value"]) > 30 and not build.silent(r["value"]):
                PRIVATE.add(build.md_cell(build.sentence(r["value"])))
PRIVATE -= PUBLIC_WORDS
for p in pages:
    for v in PRIVATE:
        if v in p["body"]:
            problems.append(f"{p['slug']}: shows an owner-only reading (partner or meta): {v[:80]!r}")

# a provider's hand-written opening fact: its figures and its source address must be in that provider's own readings
for p in build.PROVIDERS:
    if p.get("lead"):
        mine = " ".join(r["value"] + " " + r["url"] for rs in build.FACTS[p["slug"]].values() for r in rs).replace("–", "-")
        for num in re.findall(r"\$?\d[\d,.-]*\d|\d", p["lead"].replace("–", "-")):
            if num not in mine:
                problems.append(f"providers.json {p['slug']}: figure {num!r} in its lead is not in its readings")
        if p.get("lead_url") and p["lead_url"] not in mine:
            problems.append(f"providers.json {p['slug']}: lead_url is not a page in its readings")
    for key in ("description", "seo_title"):
        if not p.get(key):
            continue
        mine = " ".join(r["value"] + " " + r["url"] + " " + build.long(r["date_read"]) for rs in build.FACTS[p["slug"]].values() for r in rs).replace("–", "-")
        for num in re.findall(r"\$?\d[\d,.-]*\d|\d", p[key].replace("–", "-")):
            if num.rstrip(".,") not in mine:
                problems.append(f"providers.json {p['slug']}: figure {num!r} in its {key} is not in its readings")

approved = {v["url"] for v in build.LINKS.values() if v.get("approved")}
# Outside audit, 2026-12-05: three live pages still said "every link is a plain link" a day after the first referral link
# went live. Once any link is approved, a page that says the site has none, or earns nothing, fails the check.
STALE_EARNS = re.compile(r"earns nothing today|Every provider link on this site[^.]{0,40}plain link|None is a referral link, and this site|"
                         r"Not today\. Every provider link|As of December 2, 2026, this site earns nothing", re.I)

# what a search result shows: the <title> and the description. No two pages may share either, and none may be cut.
head_titles, descriptions = {}, {}
for p in pages:
    t = build.head_title(p)
    if len(t) > build.TITLE_MAX:
        problems.append(f"{p['slug']}: <title> is {len(t)} characters ({build.TITLE_MAX} at most): add a line "
                        f"'seo_title: <the same question, shorter>' under 'title:' in its front matter")
    if p.get("seo_title") and p["type"] in ("provider", "question", "tracker", "offers") and "?" not in p["seo_title"]:
        problems.append(f"{p['slug']}: seo_title is not the searcher's question")
    for kind, seen, v in (("<title>", head_titles, t), ("description", descriptions, p.get("description", ""))):
        if v in seen:
            problems.append(f"{p['slug']}: same {kind} as {seen[v]}")
        seen.setdefault(v, p["slug"])
swapped = {}
for p in pages:
    if p["type"] == "provider":
        name = next(x["name"] for x in build.PROVIDERS if x["slug"] == p["provider"])
        swapped.setdefault(p["description"].replace(name, "X"), []).append(p["slug"])
same_but_name = [v for v in swapped.values() if len(v) > 1]
for v in same_but_name:     # outside audit, round 2: this was only a note; it is a failure now
    problems.append(f"{v[0]}: its description differs from {', '.join(v[1:])} only by the provider's name")
# Outside audit, 2026-12-05: within one templated kind, two pages may not share a description once provider names are
# swapped out; each has to carry a reading of its own page.
_names = sorted((x["name"] for x in build.PROVIDERS), key=len, reverse=True)
_kind = lambda p: ("cost" if p.get("cost") else "pair" if p.get("pair") else "vs" if p.get("vs")
                   else "cancel" if p["slug"].startswith("cancel-") else None)
_seen = {}
for p in pages:
    k = _kind(p)
    if not k:
        continue
    d = p.get("description", "")
    for n in _names:
        d = d.replace(n, "X")
    key = (k, re.sub(r"[A-Z][a-z]+ \d{1,2}, \d{4}", "DATE", d))
    if key in _seen and not build.is_noindex(p):
        problems.append(f"{p['slug']}: its description is the same as {_seen[key]}'s with the provider's name swapped")
    _seen.setdefault(key, p["slug"])

def months_paid(end, words):
    """(months paid in full out of the first 12, dollars on top) read from an offer's own words, apart from the build's own table."""
    if re.match(r"not stated", words):
        return 12, 0
    num = {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Six": 6, "Nine": 9}
    m = re.search(r"months (\d+(?:, \d+)+ and \d+)|Free months are ((?:\d+, )+\d+ and (?:\d+, )+\d+)", words)
    if m:                                                          # months named one by one
        return 12 - sum(int(x) <= 12 for x in re.findall(r"\d+", m.group(0))), 0
    m = re.search(r"credits in months (\d+) to (\d+)", words)
    if m:
        return 12 - (int(m.group(2)) - int(m.group(1)) + 1), 0
    m = re.search(r"\$(\d+) a month for (\d+) months, with no per-employee fee", words)
    if m:
        return 12 - int(m.group(2)), int(m.group(1)) * int(m.group(2))
    left = 12 - sum(num[x] for x in re.findall(r"(One|Two|Three|Four|Six|Nine) months free", words)[:1])
    left -= bool(re.search(r"First month free|free for 30 days|^30 days free|second month of payroll free", words))
    left -= sum(int(a) / 100 * int(b) for a, b in re.findall(r"(\d+)% off for (?:the first )?(\d+) months", words)[:1])
    return left, 0


def first_year_again():
    """[(name, page, first 12 months, 12 months at the listed price)], lowest first: from the listed prices and months_paid(), not from first_year()."""
    out = []
    for name, url, b, e, _ in build.bill_others(""):
        slug = next(k for k, v in build.BILL_NAMES.items() if v == name)
        end, field, words = build.FIRST_YEAR[slug][4:]
        month = b + e * build.BILL_PEOPLE
        m, extra = (12, 0) if end and str(build.TODAY) > end else months_paid(end, build.first_year_reading(slug, field, words)["value"])
        out.append((name, url, month * m + extra, month * 12))
    return sorted(out, key=lambda x: (x[2], x[0].lower()))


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
    if approved:
        m = STALE_EARNS.search(body + "\n" + p.get("description", ""))
        if m:
            bad(f"says the site has no referral link or earns nothing, but links.json has an approved one: {m.group(0)!r}")
    main = body.split("## Sources")[0]
    text = re.sub(r"\]\([^)]*\)", "]", main)
    # what a provider's own page said is a reading, shown under "its page said"; the word rules are for OUR words only
    for v in READING_VALUES:
        text = text.replace(v, " ")
    text += "\n" + p.get("seo_title", "")
    desc = p.get("description", "")
    for v in READING_VALUES:
        desc = desc.replace(v, " ")
    text += "\n" + desc
    for pat, what in ((HYPE, "hype word"), (ADVICE_WORDS, "advice wording"), (DISPARAGE, "disparaging word"), (FIRST_PERSON, "first-person claim")):
        for m in re.finditer(pat, text, re.I if what != "first-person claim" else 0):
            ctx = text[max(0, m.start() - 30):m.end() + 20].replace("\n", " ")
            # a provider's own plan or page name may contain a flagged word only inside a quoted reading; none is allowed in our words
            bad(f"{what} '{m.group(0)}' in: ...{ctx}...")
    for u in re.findall(r"\]\((https?://[^)]+)\)", body):
        if re.search(r"(partnerstack|impact\.com|sjv\.io|pxf\.io|shareasale|cj\.com|anrdoezrs|dpbolvw|jdoqocy|tkqlhce|[?&](ref|referral|via|aff|affiliate|utm_source)=)", u, re.I) and u not in approved:
            bad(f"link looks like a referral or tracked link and is not approved in links.json: {u}")
    # a partner link is only ever made by build.py (disclosed button: rel sponsored, data-out, data-pos, tracked press);
    # one typed into a page's text is untracked and undisclosed (12-18: a plain Rippling link on the questions page)
    for u in re.findall(r"\]\((https?://[^)\s]+)", body):
        if u.split("?")[0] in {a.split("?")[0] for a in approved}:
            bad(f"partner link typed into the page text (use 'button:' in the front matter instead): {u}")
    for target in re.findall(r"\]\((/[^)#]*)", body):
        t = target.strip("/")
        if t and t not in slugs:
            bad(f"broken internal link {target}")
    if p["type"] not in NEEDS_FULL:
        if "information, not tax, legal or payroll advice" not in body and p["type"] != "site":
            bad("no advice line")
        continue
    # the reader's words: not the code inside a link tag, not the required "Referral link beside X:" disclosure lines
    # (owner 12-20) nor Gusto's own referee-offer line beside its link, which build.py shows once per page
    words = len(re.sub(r"(?m)^Referral link beside .*$", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<!--rg-->.*?<!--/rg-->", " ", body))).split())
    # tracker pages expand full provider-data tables and a growing changelog; allow up to 9000 for them
    max_words = 9000 if p.get("type") == "tracker" else 4500
    if words < 300 or words > max_words:
        bad(f"{words} words (300 to {max_words})")
    first = body.split("\n\n", 1)[0]
    # Two ways to open. "opening: answer" in the front matter (owner, 2026-12-21): the first sentence answers the title and the day
    # a source was read stands in brackets after it. An assistant had taken a reading day at the start of a sentence for a
    # deadline and told its reader that this site "has inconsistent dates". The older way opens with "On <the day we read it>, ".
    if p.get("opening") == "answer":
        if re.match(r"(?:On|As of|In|By) (?:[A-Z][a-z]+ \d|\d)", first):
            bad("marked 'opening: answer', but it starts with a date; the answer comes first, the day it was read last, in brackets")
        if not re.search(r"\([^()]*(?:\([^()]*\)[^()]*)*\bread [A-Z][a-z]+ \d{1,2}[^()]*\)", first):
            bad("marked 'opening: answer', but no source in its first paragraph says in brackets when it was read")
    elif not re.match(r"On [A-Z][a-z]+ \d{1,2}(?:(?:, | and | to )(?:[A-Z][a-z]+ )?\d{1,2}(?!\d))*, \d{4}, ", first):
        bad("first sentence is not a dated fact (must start 'On <Month D, YYYY>, ' or 'On <Month D and D, YYYY>, '), and the page is not marked 'opening: answer'")
    if "](http" not in first:
        bad("first paragraph does not link its source")
    if len(first.split()) < 14:
        bad("first paragraph is too short to stand alone")
    if "information, not tax, legal or payroll advice" not in body:
        bad("no advice line ('information, not tax, legal or payroll advice')")
    if p["type"] in NEEDS_WHO and not (p.get("cost") or p.get("vs")) and "## Who should not switch now" not in body:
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
    # "At the listed rate" lines (plan item 5, 2026-12-06): check.py redoes each sum itself. The base and per-person
    # fee must be a reading, every "N people $T" must equal base + fee x N, and only those totals are let through.
    sums = set()
    for m in re.finditer(r"\(\$(\d+(?:\.\d\d)?) base \+ \$(\d+(?:\.\d\d)?) per person\): ([^\n]*?) a month\.", main):
        b, e = float(m.group(1)), float(m.group(2))
        if f"${m.group(1)}/month base" not in readings_norm or f"${m.group(2)}" not in readings_norm:
            bad(f"listed-rate line uses a fee that is not a reading: {m.group(0)[:60]}")
        for k, tot in re.findall(r"(\d+) people \$([\d,]+(?:\.\d\d)?)", m.group(3)):
            if abs(float(tot.replace(",", "")) - (b + e * int(k))) > 0.001:
                bad(f"listed-rate sum is wrong: {k} people ${tot} (base ${m.group(1)} + ${m.group(2)} each)")
            sums.add("$" + tot.replace(",", ""))
    # the same sums as table rows ({{table:listed}}): | ... | $B base + $P per person | $T | $T | $T | ... (5, 10, 25 people)
    for m in re.finditer(r"\| \$([\d,]+(?:\.\d\d)?) base \+ \$([\d,]+(?:\.\d\d)?) per person \|((?: \$[\d,]+(?:\.\d\d)? \|){3})", main):
        b, e = float(m.group(1).replace(",", "")), float(m.group(2).replace(",", ""))
        if not any(x in readings_norm for x in (f"${m.group(1)}/month base", f"${m.group(1)} USD base fee + ${m.group(2)} per", f"${m.group(1)} per month plus ${m.group(2)} per employee")) or f"${m.group(2)}" not in readings_norm:
            bad(f"listed-rate row uses a fee that is not a reading: {m.group(0)[:60]}")
        for k, tot in zip(build.LISTED_SIZES, re.findall(r"\$([\d,]+(?:\.\d\d)?)", m.group(3))):
            if abs(float(tot.replace(",", "")) - (b + e * k)) > 0.001:
                bad(f"listed-rate row sum is wrong: {k} people ${tot} (base ${m.group(1)} + ${m.group(2)} each)")
            sums.add("$" + tot.replace(",", ""))
    # one employee, the lowest listed price first ({{one:table}}, owner 2026-12-22): | Provider: plan | $T | taxes | W-2s | $B base + $P per person | ...
    last = 0.0
    for m in re.finditer(r"\| \$([\d,]+(?:\.\d\d)?) \|(?: [^|\n$]+ \|)? (?:[^|\n]+) \| \$([\d,]+(?:\.\d\d)?) (?:base \+ \$([\d,]+(?:\.\d\d)?) per person|per employee, no base fee) \|", main):
        tot, b, e = (float((x or "0").replace(",", "")) for x in m.groups())
        if f"${m.group(2)}" not in readings_norm or (m.group(3) and f"${m.group(3)}" not in readings_norm):
            bad(f"one-employee row uses a fee that is not a reading: {m.group(0)[:60]}")
        if abs(tot - (b + e)) > 0.001:
            bad(f"one-employee sum is wrong: {m.group(0)[:60]}")
        if tot < last:
            bad(f"one-employee rows are not in the order of their price: {m.group(0)[:60]}")
        last = tot
        sums.add("$" + m.group(1).replace(",", ""))
    # "is it worth switching to save money" ({{one:gap}}) and "Gusto or ADP for 5 employees" ({{one:worked}}): every sum is worked out again
    gap_rows = re.findall(r"\| (\d+) \| \$([\d,]+), [^|]+ \| \$([\d,]+), [^|]+ \| \$([\d,]+) \|", main)
    for n, lo, hi, gap in gap_rows:
        lo, hi, gap = (float(x.replace(",", "")) for x in (lo, hi, gap))
        tot = sorted(x[4] + x[5] * int(n) for x in build.one_rows() if x[6].startswith("Yes") and "limited-time" not in x[3] and "on top" not in x[3])
        if (lo, hi) != (tot[0], tot[-1]) or abs(hi - lo - gap) > 0.001:
            bad(f"savings row does not add up: {n} employees, ${lo:g} to ${hi:g}, ${gap:g} apart")
        sums |= {f"${x:g}" for x in (lo, hi, gap)}
    worked = re.findall(r"\$([\d,.]+\d) a month \(\$([\d,.]+\d) base plus (\d+) × \$([\d,.]*\d)\)", main)
    for tot, b, n, e in worked:
        if f"${b}" not in readings_norm or f"${e}" not in readings_norm or abs(float(tot.replace(",", "")) - float(b) - int(n) * float(e)) > 0.001:
            bad(f"worked sum is wrong or uses a fee that is not a reading: ${tot} = ${b} + {n} x ${e}")
        sums.add("$" + tot.replace(",", ""))
    if "listed base and per-person fee only; taxes, add-ons, state fees and offers are not included" not in main and sums and not (gap_rows or worked):
        bad("listed-rate lines without their label")
    # the listed range above the box for the reader's own bill ({{mybill:lead}}): the lowest and the highest sum, worked out again
    for n, who, lo, hi in re.findall(r"For (\w+) people, (\w+) providers list \$([\d,.]+) to \$([\d,.]+) a month for their lowest plan that files", main):
        tot = sorted(b + e * build.BILL_PEOPLE for _, _, b, e, _ in build.bill_others(""))
        if (n, who, f"${lo}", f"${hi}") != (build._words(build.BILL_PEOPLE), build._words(len(tot)), build.money(tot[0]), build.money(tot[-1])):
            bad(f"the listed range above the bill box is wrong: ${lo} to ${hi}")
        sums |= {"$" + lo.replace(",", ""), "$" + hi.replace(",", "")}
    # the range above the table of the first 12 months ({{firstyear:lead}}): worked out again from the offers' own words
    for n, lo, who, hi, who2, lo2, hi2 in re.findall(r"Example for (\w+) people: the first 12 months come to \$([\d,.]+\d) \(([^)]+)\) to \$([\d,.]+\d) \(([^)]+)\) once each company's own offer .*? 12 months are \$([\d,.]+\d) to \$([\d,.]+\d)", main):
        t_ = first_year_again()
        full = sorted(x[3] for x in t_)
        if (n, "$" + lo, who, "$" + hi, who2, "$" + lo2, "$" + hi2) != (build._words(build.BILL_PEOPLE), build.money(t_[0][2]), t_[0][0], build.money(t_[-1][2]), t_[-1][0], build.money(full[0]), build.money(full[-1])):
            bad(f"the range above the first-12-months table is wrong: ${lo} ({who}) to ${hi} ({who2}), ${lo2} to ${hi2}")
        sums |= {"$" + x.replace(",", "") for x in (lo, hi, lo2, hi2)}
    if p["type"] != "provider":            # provider pages are generated from the readings, so their figures are readings
        for m in re.finditer(r"\$\d[\d,]*(?:\.\d+)?", main):
            if m.group(0).replace(",", "") in sums:
                continue
            if m.group(0).replace(",", "") not in readings_norm:
                bad(f"dollar figure {m.group(0)} is not in any reading")
    c = p.get("cta")
    if p["type"] == "provider" or p.get("pair") or p.get("vs") or p.get("cost"):
        if not c:
            bad("no call to action")
        elif not c["sponsored"] and "not a referral link" not in c["note"]:
            bad("plain link not labelled 'not a referral link'")
        elif c["sponsored"] and "earn" not in c["note"]:
            bad("referral link without what the site owner earns")

# dates8 helper 2026-12-08: a date printed beside a reading is the day that reading was read (pages8 found "read
# December 8, 2026, said:" beside a row read on December 7: build.read_day() is the provider's newest reading, any row).
# (1) A line that quotes a provider's reading whole and prints a date must print a day that row was read; a list
#     ("December 6 and 7, 2026") or a span ("December 2 to 8, 2026") counts each day it covers.
# (2) An opening "On <date>, ... [page](https://...)" is dated by days its first linked page was read.
_M = "January|February|March|April|May|June|July|August|September|October|November|December"
DATE_PHRASE = re.compile(rf"\b(?:{_M}) \d{{1,2}}(?:(?:, | and | to )(?:(?:{_M}) )?\d{{1,2}}(?!\d))*, \d{{4}}\b")
# only a date that says when something was read: "read <date>", "On <date>,", "on <date>", or a table's Read cell. A
# change log's "- December 4, 2026:" or an offer's "ends December 11, 2026" is a different date and is not held to it.
READ_DATE = re.compile(rf"(?:\b[Rr]ead |\b[Oo]n |\| |\[)({DATE_PHRASE.pattern})")


def phrase_days(t, fill=True):
    """The ISO days a date phrase names: 'December 6 and 7, 2026' -> both; 'December 2 to 8, 2026' -> all 7 (fill)."""
    year, out, month, prev, span = int(t[-4:]), [], None, None, False
    for tok in re.split(r"(, | and | to )", t[:-6]):
        if tok in (", ", " and ", " to "):
            span = tok == " to "
            continue
        parts = tok.split()
        month = build._MONTHS[parts[0].lower()] if len(parts) == 2 else month
        d = date(year, month, int(parts[-1]))
        if span and prev and fill:
            out += [prev + timedelta(k) for k in range(1, (d - prev).days)]
        out.append(d)
        prev = d
    return {x.isoformat() for x in out}


QUOTED, URL_DAYS = {}, {}
for by_field in build.FACTS.values():
    for rs in by_field.values():
        for r in rs:
            if not r.get("date_read"):
                continue
            URL_DAYS.setdefault(r["url"], set()).add(r["date_read"])
            if r["topic"] in build.PUBLIC_TOPICS and len(r["value"]) >= 40:
                for v in {r["value"], build.sentence(r["value"]), build.md_cell(build.sentence(r["value"])), build.said(r)}:
                    QUOTED.setdefault(v, set()).add(r["date_read"])
for rs in build.OFFICIAL.values():
    for r in rs:
        URL_DAYS.setdefault(r["url"], set()).add(r["date_read"])
QUOTED_KEYS = sorted(QUOTED, key=len, reverse=True)
# "tracker" pages (e.g. payroll-price-changes) show the date a change was first observed, not the
# read date of the matching provider-CSV row; the per-line date check does not apply to them.
SKIP_DATE_CHECK = {p["slug"] for p in pages if p.get("type") == "tracker"}
for p in pages:
    here = [v for v in QUOTED_KEYS if v in p["body"]]
    for line in p["body"].split("\n"):
        rest, quoted = line, []
        for v in here:
            if v in rest:
                quoted.append(v)
                rest = rest.replace(v, "\x00")
        days = set().union(*(phrase_days(m.group(1)) for m in READ_DATE.finditer(rest)))
        for v in quoted if days and p["slug"] not in SKIP_DATE_CHECK else []:
            if not QUOTED[v] & days:
                problems.append(f"{p['slug']}: a reading read {', '.join(sorted(QUOTED[v]))} is dated "
                                f"{', '.join(m.group(1) for m in READ_DATE.finditer(rest))} beside it: {v[:70]!r}")
    first = p["body"].lstrip("\n").split("\n\n", 1)[0]
    m = re.match(rf"On ({DATE_PHRASE.pattern}), ", first)
    u = re.search(r"\]\((https?://[^)\s]+)\)", first)
    if m and u and u.group(1) in URL_DAYS and not phrase_days(m.group(1), fill=False) <= URL_DAYS[u.group(1)]:
        problems.append(f"{p['slug']}: its opening is dated {m.group(1)}, but its linked page {build.short_url(u.group(1))} "
                        f"was read {', '.join(sorted(URL_DAYS[u.group(1)]))}")

# A DATE OR DAY COUNT A PAGE STATES MUST AGREE WITH THE SITE'S OWN TOOLS (operator, 2026-12-14). The January 1 page typed
# "Counted from December 9, 2026, there are 23 calendar days"; five days later strangers still read 23, the too-late page
# called Gusto's offer end "a sign-up deadline to start payroll on January 1" while the planner showed Gusto fitting,
# and called ADP's offer date its "deadline for a January 1 start" beside "no January 1 cutoff". Four checks:
#  1. no day count typed next to a month ("22 days from December 10", "Counted from December 9"): use {{j1:...}};
#  2. a built "Counted from <date>" is the build day;
#  3. a {{j1fit}} (or {{p1fit}}, to the next January payday) verdict on a provider's row never contradicts the switch planner at the same date (the planner's
#     longest stated days fit, but the row says No; or they do not fit, but the row says the long end fits);
#  4. no sentence calls a dated cutoff a deadline for a January 1 start unless it says it is an offer's date.
MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
TYPED_COUNT = re.compile(rf"\b\d+ (?:calendar |business )?days? (?:to|until|before|from|left (?:to|until|before)) {MONTH}\b"
                         rf"|\bCounted from {MONTH} \d", re.I)
for f in sorted((ROOT / "content").glob("*.md")):
    for m in TYPED_COUNT.finditer(f.read_text()):
        problems.append(f"{f.stem}: a typed day count {m.group(0)!r} goes stale the next day; use {{{{j1:from}}}}, {{{{j1:cal}}}}, {{{{j1:bd}}}}")
for p in pages:
    for m in re.finditer(rf"Counted from ({MONTH} \d{{1,2}}, \d{{4}})", p["body"]):
        if m.group(1) != build.long(build.TODAY.isoformat()):
            problems.append(f"{p['slug']}: says 'Counted from {m.group(1)}', not the build day")
    for sent in (re.sub(rf"^On {MONTH} \d{{1,2}}, \d{{4}}, ", "", x) for x in re.split(r"(?<=[.!?])\s+|\n+", p["body"])):
        if (re.search(r"\b(?:deadline|cutoff)\b", sent, re.I) and re.search(rf"{MONTH} \d{{1,2}}, \d{{4}}", sent)
                and re.search(r"(?:for|to) (?:a )?January 1 start|start (?:payroll )?on January 1", sent)
                and not re.search(r"\boffer|\bno (?:[\w-]+ ){0,2}(?:deadline|cutoff)|\bnot a (?:payroll )?start deadline", sent, re.I)):
            problems.append(f"{p['slug']}: calls a dated cutoff a deadline for a January 1 start without saying whose offer it is: {sent[:110]!r}")
JAN_LATER = []      # (page, company, its data in the January box, what the count here says for each day ahead, those days)
_PLAN = {r["page"]: r for r in build.make_planner.planner()}


def setup_days(words):
    """'2 to 4 weeks from the decision to the first payroll run' -> ((14, False), (28, False)): the shortest and the longest time in the words of the January box, True for business
    days; the longest is None after "at least"; None without a number."""
    size = lambda n, unit: (int(n), True) if "business" in unit else (int(n) * {"d": 1, "w": 7, "m": 31}[unit[0]], False)
    found = [size(n, unit) for a, b, unit in re.findall(r"(\d+)(?: to (\d+))? (business days?|days?|weeks?|months?)", words) for n in (a, b) if n]
    return (min(found), None if "at least" in words else max(found)) if found else None


def setup_left(business, day, end):
    """How many days are there from day (counted) to end (not counted)? Business days one by one, with the bank holidays of build.py."""
    days = [day + build.timedelta(days=i) for i in range(max((end - day).days, 0))]
    return sum(1 for d in days if not business or (d.weekday() < 5 and d.isoformat() not in build.BANK_HOLIDAYS))


def setup_start(size, starts, words, payday, send):
    """The last day on which a setup of this size can start: back from the last day for the bank check, day by day, to a banking day from which it still ends in time."""
    end, day = send if "first payroll run" in words else payday, build.date.fromisoformat(max(map(str, starts)))      # words that end with the first payroll run run to the day payroll is sent
    while day.weekday() > 4 or day.isoformat() in build.BANK_HOLIDAYS or setup_left(size[1], day, end) < size[0]:
        day -= build.timedelta(days=1)
    return day


def setup_verdict(short, payday, starts, words, today, send):
    """(the column "Start by", the verdict under the company): counted here from the words the table itself shows."""
    name, said = f"January {payday.day}", setup_days(words)
    if not any(str(d) >= str(today) for d in starts):
        return "passed", f"The last day to start for {name} has passed; ask {short} whether it still works."
    if not said:
        return "ask", f"Ask {short} whether {name} works."
    least, most = said
    size = f"{least[0]} business days" if least[1] else "1 week" if least[0] == 7 else f"{least[0] // 7} weeks" if least[0] % 7 == 0 else f"{least[0]} days"
    for n, how in ((most or least, f"By the times its pages give, it fits before {name}."), (least, f"It fits before {name} only if it takes no more than {size}.")):
        day = setup_start(n, starts, words, payday, send)
        if str(day) >= str(today):
            return build.long(str(day)).split(",")[0], how
    return "ask", f"Even {size} is longer than the time left; ask {short} whether {name} works."


_CAL = build.jan1_left()[0]
_LEFT = {"j1fit": (build.JAN1, *build.jan1_left()), "p1fit": build.payday_left()}     # (the day counted to, calendar days, business days)


def _days(r, spec, end, cal, bd):
    """(calendar days, business days) the planner sets this provider's time against: to the payday, or to the day payroll is sent where its time runs to that."""
    if not r.get("sent_bd") or not re.search(r",s\d$", spec.replace(" ", "")):
        return cal, bd
    run = build.sent_day(end, r["sent_bd"])
    return (run - build.TODAY).days, build.business_days(build.TODAY, run - build.timedelta(days=1))
_FIT = re.compile(r"\{\{(j1fit|p1fit):([^}]+)\}\}")
for f in sorted((ROOT / "content").glob("*.md")):
    for line in f.read_text().splitlines():
        m = re.match(r"\| \[[^\]]+\]\(/([^/)]+)/\) \|", line)
        r = m and _PLAN.get(m.group(1))
        if not r or r.get("max_days") is None:
            continue
        for kind, spec in _FIT.findall(line):
            end, cal, _ = _LEFT[kind]
            if cal <= 0:
                continue
            cal = _days(r, spec, end, cal, 0)[0]
            fits = r["max_days"] <= cal
            v = build.jan1_fit(spec, _LEFT[kind])
            if (fits and v.startswith("No")) or (not fits and v.startswith(("Yes", "Short end yes; long end not"))):
                problems.append(f"{f.stem}: {r['name']} row says {v!r} for {end}, but the switch planner's {r['max_days']} days "
                                f"{'fit' if fits else 'do not fit'} in {cal}")

# SECOND READ (operator, 2026-12-14 2:27 PM): three more of the same kind. Each now has its own check:
#  5. a sentence about the switch planner says only what planner.js does: never "the same count"; business days or
#     holidays only while planner.js counts them (PLANNER_HOL);
#  6. a provider counted in {{n:cutoff}} has a cutoff reading with no offer in it and no date after January 1;
#  7. the numbers a {{j1fit}} is worked out with are the ones its own row or sentence states ("one to three weeks" is 7
#     and 21, never 14 and 21), and a provider row's long end is the switch planner's own longest days.
_PJS = (ROOT / "planner.js").read_text()
for p in pages:
    for sent in (re.sub(rf"^On {MONTH} \d{{1,2}}, \d{{4}}, ", "", x) for x in re.split(r"(?<=[.!?])\s+|\n+", p["body"])):
        if "planner" not in sent.lower():
            continue
        if re.search(r"(?i)\bsame (?:count|way|sum|calculation)\b|\bdoes the same\b", sent):
            problems.append(f"{p['slug']}: says the switch planner does 'the same' as the page; say what planner.js does: {sent[:100]!r}")
        if re.search(r"(?i)business days?|holiday", sent) and "PLANNER_HOL" not in _PJS:
            problems.append(f"{p['slug']}: says the planner counts business days or holidays, but planner.js does not: {sent[:100]!r}")
_MD = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september",
                                    "october", "november", "december"], 1)}
def _dates(t):
    return [date(int(y), _MD[m.lower()], int(d)) for m, d, y in re.findall(rf"({MONTH}) (\d{{1,2}}), (\d{{4}})", t)]
for prov in build.PROVIDERS:
    good = [r for r in build.rows(prov["slug"], "jan1_cutoff", True) if build.is_jan1_cutoff(r["value"])]
    for r in good:
        if re.search(r"(?i)\boffer|migration support", r["value"]) or any(d > build.JAN1 for d in _dates(r["value"])):
            problems.append(f"{prov['slug']}: counted as a January 1 cutoff, but the reading is an offer or a date after January 1: {r['value'][:90]!r}")
for p in pages:
    for sent in (re.sub(rf"^On {MONTH} \d{{1,2}}, \d{{4}}, ", "", x) for x in re.split(r"(?<=[.!?])\s+|\n+", p["body"])):
        if (re.search(r"(?i)\b(?:deadline|cutoff)\b", sent) and re.search(r"(?:for|to) (?:a )?January 1 start|start (?:payroll )?on January 1", sent)
                and any(d > build.JAN1 for d in _dates(sent)) and not re.search(r"(?i)\bnot (?:a |counted)|\bno (?:[\w-]+ ){0,2}(?:deadline|cutoff)", sent)):
            problems.append(f"{p['slug']}: names a date after January 1 as a cutoff for a January 1 start: {sent[:110]!r}")
_W = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
_N = r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
def _stated(t):
    """Every end of every duration a text states, as '<n>d' (calendar days) or '<n>bd'."""
    out = set()
    for a, b, unit in re.findall(rf"(?i)\b{_N}(?:\s*(?:-|–|to)\s*{_N})?[\s-]+(business days?|days?|weeks?|months?)\b", t):
        for n in (a, b):
            if not n:
                continue
            n = int(n) if n.isdigit() else _W[n.lower()]
            u = unit.lower()
            out.add(f"{n}bd" if u.startswith("business") else f"{n * 7 if u.startswith('week') else n * 31 if u.startswith('month') else n}d")
    for n in re.findall(r"(?i)\bDay (\d+)\b", t):
        out.add(f"{n}d")
    return out
for f in sorted((ROOT / "content").glob("*.md")):
    for line in f.read_text().splitlines():
        if not _FIT.search(line):
            continue
        row = line.startswith("| ")
        scopes = [line] if row else [x for x in re.split(r"(?<=[.!?])\s+", line) if _FIT.search(x)]
        for sc in scopes:
            said = _stated(re.sub(r"\{\{[^}]+\}\}", " ", sc))
            for kind, spec in _FIT.findall(sc):
                for end in spec.split(","):
                    if re.fullmatch(r"\d+b?d", end.strip()) and end.strip() not in said:
                        problems.append(f"{f.stem}: {{{{{kind}:{spec}}}}} uses {end.strip()}, a number its {'row' if row else 'sentence'} does not state")
        m = re.match(r"\| \[[^\]]+\]\(/([^/)]+)/\) \|", line)
        r = m and _PLAN.get(m.group(1))
        first = _FIT.search(line)
        if r and first:
            long_ = first.group(2).split(",")[1].strip()
            want = f"{r['max_days']}d" if r.get("max_days") is not None else None
            if (want and long_ != want) or (not want and long_ not in ("?", "-")):
                problems.append(f"{f.stem}: {r['name']} row's long end is {long_}, but the switch planner's longest days are {r.get('max_days')}")

# THIRD READ (operator, 2026-12-14 3:16 PM): the guide's Rippling row was worked out with 14d,21d while the Rippling
# page used 7d,21d; the planner said "fits" for Justworks beside its 15-business-day lead; Toast's row said "no time"
# above its 42 days. Check 8 sets one provider's numbers against every other place they appear:
#  8a. every {{j1fit}} that speaks for one provider (its table row, or a sentence naming that provider alone) uses
#      the same short and long ends on every page;
#  8b. its long end is the planner's max_days, wherever it is written (rows were checked in 7; sentences too now);
#  8c. its January 1 verdict agrees with make_planner.status() at the same calendar and business days;
#  8d. planner.js's own status() gives the same verdict as make_planner.status() for every provider at a spread of
#      dates (run in node), and never "no time" for a provider that carries a number.
_BYNAME = sorted(((pr["name"], pr["slug"]) for pr in build.PROVIDERS), key=lambda x: -len(x[0]))
_PSLUG = {r["slug"]: r for r in _PLAN.values()}
_SPECS = {}
for f in sorted((ROOT / "content").glob("*.md")):
    for line in f.read_text().splitlines():
        if not _FIT.search(line):
            continue
        m = re.match(r"\| \[[^\]]+\]\(/([^/)]+)/\) \|", line)
        if m:
            r = _PLAN.get(m.group(1))
            scopes = [(r["slug"] if r else None, line)]
        else:
            scopes = []
            for sc in (x for x in re.split(r"(?<=[.!?])\s+", line) if _FIT.search(x)):
                plain = re.sub(r"\{\{[^}]+\}\}|\([^)]*\)", " ", sc)
                named = {slug for name, slug in _BYNAME if re.search(rf"\b{re.escape(name)}\b", plain)}
                scopes.append((named.pop() if len(named) == 1 else None, sc))
        for slug, sc in scopes:
            first = _FIT.search(sc)
            if not slug or not first:
                continue
            whole = first.group(2).replace(" ", "")
            spec = re.sub(r",s\d$", "", whole)
            _SPECS.setdefault(slug, []).append((f.stem, spec))
            r = _PSLUG.get(slug)
            if not r:
                continue
            long_ = spec.split(",")[1]
            want = f"{r['max_days']}d" if r.get("max_days") is not None else None
            if (want and long_ != want) or (not want and long_ not in ("?", "-")):
                problems.append(f"{f.stem}: {r['name']}'s long end is {long_} here, but the switch planner's longest days are {r.get('max_days')}")
            end, cal, bd = _LEFT[first.group(1)]
            if cal > 0:
                if whole != spec and whole != f"{spec},s{r.get('sent_bd')}":
                    problems.append(f"{f.stem}: {r['name']}'s time is counted with {whole!r} here; the planner sends payroll {r.get('sent_bd')} business days before the payday")
                cal, bd = _days(r, whole, end, cal, bd)
                st = build.make_planner.status(r, cal, bd)
                v = build.jan1_fit(whole, _LEFT[first.group(1)])
                if (st == "fits" and v.startswith("No")) or (st == "long" and v.startswith(("Yes", "Short end yes; long end not"))):
                    problems.append(f"{f.stem}: {r['name']} says {v!r} for {end}, but the switch planner says {st!r} at {cal} days, {bd} business days")
for slug, uses in _SPECS.items():
    if len({sp for _, sp in uses}) > 1:
        problems.append(f"{slug}: worked out with different numbers on different pages: " + "; ".join(f"{st} {sp}" for st, sp in uses))
import shutil, subprocess
if shutil.which("node"):
    _fn = re.search(r"  function none\(p\).*?\n  function status\(p,days,bd\)\{.*?\n  \}\n", _PJS, re.S)
    if not _fn:
        problems.append("planner.js: status(p,days,bd) or none(p) not found where check 8 reads it")
    else:
        _grid = [(d, b) for d in (0, 7, 14, 18, 21, 28, 42, 60, 93, 120) for b in (0, 5, 12, 15, 30, 80)]
        _rows = list(_PLAN.values())
        _js = (_fn.group(0) + "var P=" + json.dumps([{k: r.get(k) for k in ("slug", "stated", "max_days", "lead_bd")} for r in _rows])
               + ";var G=" + json.dumps(_grid) + ";console.log(JSON.stringify(P.map(function(p){return G.map(function(g){return status(p,g[0],g[1])[0];});})));")
        try:
            _out = json.loads(subprocess.run(["node", "-e", _js], capture_output=True, text=True, timeout=30).stdout)
            for r, got in zip(_rows, _out):
                for (d, b), g in zip(_grid, got):
                    want = build.make_planner.status(r, d, b)
                    if g != want:
                        problems.append(f"planner.js says {g!r} for {r['name']} at {d} days, {b} business days; make_planner.status() says {want!r}")
                        break
                if (r.get("max_days") is not None or r.get("lead_bd") is not None) and "none" in got:
                    problems.append(f"planner.js says {r['name']}'s pages state no time, but it carries a number")
        except (ValueError, subprocess.SubprocessError) as e:
            problems.append(f"check 8d could not run planner.js in node: {e}")

# 9. A tax form's due date is never a weekend or a bank holiday (fourth outside read, 12-14: "Form 941 due January 31,
#    2027", a Sunday, on six pages, while the site's own Publication 509 reading says February 1, 2027).
for p in pages:
    for sent in re.split(r"(?<=[.!?])\s+|\n+", p["body"]):
        if not re.search(r"\bForm (?:941|940|944|W-2|W-3|1099)|\bW-2s?\b|\b1099s?\b", sent):
            continue
        for mo, d, y in re.findall(rf"\bdue (?:on |by )?({MONTH}) (\d{{1,2}}), (\d{{4}})", sent):
            dd = date(int(y), _MD[mo.lower()], int(d))
            if dd.weekday() >= 5 or dd.isoformat() in build.BANK_HOLIDAYS:
                problems.append(f"{p['slug']}: a form 'due {mo} {d}, {y}', which is a {dd.strftime('%A')} or holiday; the IRS moves it to the next business day: {sent[:100]!r}")

INBOUND = {}
if "--built" in sys.argv:
    docs = ROOT / "docs"
    sm = (docs / "sitemap.xml").read_text() if (docs / "sitemap.xml").exists() else ""
    llms = (docs / "llms.txt").read_text() if (docs / "llms.txt").exists() else ""
    LLMS_FULL = (docs / "llms-full.txt").read_text() if (docs / "llms-full.txt").exists() else ""
    squeeze = lambda s: re.sub(r"\s+", " ", build.html.unescape(s)).strip()
    READINGS = {}                       # what a reading says -> the pages it was read on
    for r in [r for by in [*build.FACTS.values(), build.OFFICIAL] for rs in by.values() for r in rs]:
        said = squeeze(r.get("value") or r.get("fact") or "").rstrip(".")
        if len(said) >= 70 and r["url"].startswith("http"):
            READINGS.setdefault(said, set()).add(r["url"])
    if len(llms.encode()) > 20000:
        problems.append(f"llms.txt is {len(llms.encode()) // 1000} KB (20 KB at most)")
    for p in pages:
        d = docs if p["slug"] == "index" else docs / p["slug"]
        url = build.SITE if p["slug"] == "index" else f"{build.SITE}{p['slug']}/"
        f = d / "index.html"
        if not f.exists():
            problems.append(f"{p['slug']}: not built")
            continue
        h = f.read_text()
        raw = re.search(r"[^\]\n]{0,40}\]\((?:#|/|https?:)", h)      # Markdown a reader would see as code, in the page or in what its copy button hands over (12-22)
        if raw:
            problems.append(f"{p['slug']}: raw link code on the built page: {build.html.unescape(raw.group(0))!r}")
        if not (d / "index.md").exists():
            problems.append(f"{p['slug']}: no Markdown copy")
        if p.get("handoff_checked") and build.pair_of(p["slug"]):   # W: a hand-checked handoff section must pass, or the page stays noindex
            why = build.handoff_problem(p, *build.pair_of(p["slug"]))
            if why:
                problems.append(f"{p['slug']}: handoff section does not pass ({why}); the page stays noindex until it does")
        pr = build.pair_of(p["slug"])   # 2026-12-14: a run wrote `noindex: true` by hand on two pairs the rule keeps in search
        if build.is_noindex(p) and not str(p.get("noindex_reason", "")).strip() and pr and build.LINKS.get(pr[1], {}).get("approved") and pr[0] in build.PARTNER_PAIR_FROM:
            problems.append(f"{p['slug']}: noindex, but the pair rule keeps it in search (approved link at {pr[1]}); remove `noindex: true`, or write why in `noindex_reason:`")
        if build.is_noindex(p):         # a noindex page is built and linked, but is in no sitemap or llms.txt, and says so in its head
            if f"<loc>{url}</loc>" in sm or f"({url}index.md)" in llms or 'content="noindex,follow"' not in h:
                problems.append(f"{p['slug']}: marked noindex but is in the sitemap or llms.txt, or its head does not say noindex")
        else:
            if f"<loc>{url}</loc>" not in sm:
                problems.append(f"{p['slug']}: not in sitemap")
            if p["slug"] != "index" and f"Source: {url}\n" not in LLMS_FULL:      # every page is in llms-full.txt (llms.txt is a short map since 12-09)
                problems.append(f"{p['slug']}: not in llms-full.txt")
            if 'name="robots" content="noindex' in h:
                problems.append(f"{p['slug']}: its head says noindex but the page is not marked noindex")
            if build.is_google_noindex(p) != ('<meta name="googlebot" content="noindex,follow">' in h):
                problems.append(f"{p['slug']}: google_noindex in front matter and the Googlebot-only meta in its head do not match")
            if not build.is_google_noindex(p) and h.count('<meta name="robots" content="max-image-preview:large">') != 1:
                problems.append(f"{p['slug']}: its head does not let a search engine show its picture large")
        if 'name="viewport"' not in h or f'rel="canonical" href="{url}"' not in h:
            problems.append(f"{p['slug']}: viewport or canonical missing")
        if h.count("<h1>") != 1:
            problems.append(f"{p['slug']}: {h.count('<h1>')} h1 tags")
        # Boardroom 12-09: every sponsored link has its disclosure within 300 characters of visible text after it;
        # none on /offers/ or /payroll-prices-today/; no raw referral URL in a Markdown copy.
        for m in re.finditer(r"<a\b[^>]*\brel=\"[^\"]*sponsored[^>]*>.*?</a>", h, re.S):
            near = re.sub(r"<[^>]+>", " ", h[m.end():m.end() + 1200])
            near = re.sub(r"\s+", " ", near)[:300]
            if not re.search(r"may (?:pay this site a fee|earn a fee)", near):
                problems.append(f"{p['slug']}: a sponsored link has no disclosure within 300 characters after it")
                break
        # 12-22: a reading that stands word for word on a page has the page it was read on linked there. The offers table named only the first of
        # up to four, and one quick answer none. Readings of 70 characters and more; the same words read on two pages: one of them is enough.
        words = squeeze(re.sub(r"<[^>]+>", "", re.sub(r"</(?:td|th|p|li|h\d|div|tr)>", " ", re.sub(r"(?s)<(script|style)[^>]*>.*?</\1>", " ", h))))
        linked = {build.html.unescape(u) for u in re.findall(r'href="([^"]+)"', h)}
        for said, urls in READINGS.items():
            if said in words and not urls & linked:
                problems.append(f"{p['slug']}: prints a reading without a link to its page: {said[:70]}... ({sorted(urls)[0]})")
        # 12-22: a business that signs up through Gusto's referral link could lose its free months; the condition stands on every page with that link
        for k in build.REFEREE_LIMIT:
            if build.referee_limit(k) and build.LINKS[k]["url"] in h and "cannot be combined unless otherwise indicated" not in h:
                problems.append(f"{p['slug']}: carries the {k} referral link without the condition on combining offers (REFEREE_LIMIT in build.py)")
        if p["slug"] in ("offers", "payroll-prices-today", "payroll-price-changes") and 'rel="sponsored' in h:
            problems.append(f"{p['slug']}: carries a referral link (none allowed on this page)")
        if (d / "index.md").exists() and any(v.get("url") and v["url"] in (d / "index.md").read_text() for v in build.LINKS.values()):
            problems.append(f"{p['slug']}: a raw referral URL is in the Markdown copy")
        for m in re.finditer(r"<img\b[^>]*>", h):
            if " src=" not in m.group(0):
                problems.append(f"{p['slug']}: <img> without src")
        if "<table>" in re.sub(r'<div class="tw(?: tw-[ps])?"[^>]*><table>', "", h):
            problems.append(f"{p['slug']}: a table outside its scroll box (would widen a phone)")
        try:
            ld = [json.loads(x) for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S)]
        except ValueError:
            problems.append(f"{p['slug']}: a JSON-LD block does not parse")
            continue
        if any(not isinstance(x, dict) or "@type" not in x for x in ld):
            problems.append(f"{p['slug']}: a JSON-LD block is not one typed object")
            continue
        if p["type"] in NEEDS_FULL:
            faq = [x for x in ld if x.get("@type") == "FAQPage"]
            if not faq or len(faq[0]["mainEntity"]) != 3:
                problems.append(f"{p['slug']}: FAQPage JSON-LD does not hold 3 questions")
        # the head a search engine or a link preview reads
        m = re.search(r"<title>(.*?)</title>", h, re.S)
        if not m or len(build.html.unescape(m.group(1))) > build.TITLE_MAX:
            problems.append(f"{p['slug']}: <title> missing or over {build.TITLE_MAX} characters")
        m = re.search(r'property="og:image" content="' + re.escape(build.SITE) + r'(og\.png|og/[a-z0-9-]+-[0-9a-f]{8}\.png)"', h)
        img = m.group(1) if m else build.OG_IMAGE       # the general picture, or this page's own card (cards.json)
        raw = (docs / img).read_bytes()[:24] if (docs / img).exists() else b""
        if raw[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack(">II", raw[16:24]) != (1200, 630) or (img != build.OG_IMAGE and not img.startswith(f"og/{p['slug']}-")):
            problems.append(f"{p['slug']}: its link-preview picture {img} is missing, not 1200x630 or another page's")
        for tag in ('property="og:image" content="' + build.SITE + img + '"', 'name="twitter:card" content="summary_large_image"',
                    'name="twitter:title"', 'name="twitter:description"', 'name="twitter:image" content="' + build.SITE + img + '"'):
            if tag not in h:
                problems.append(f"{p['slug']}: head tag missing: {tag.split(' content')[0]}")
        # structured data: WebSite and Organization on the home page; Article and BreadcrumbList on every other page
        types = [x["@type"] for x in ld]
        if p["slug"] == "index":
            if "WebSite" not in types or "Organization" not in types or "Article" in types:
                problems.append("index: home page JSON-LD must be WebSite and Organization, not Article")
        else:
            art = next((x for x in ld if x["@type"] == "Article"), None)
            crumbs = next((x for x in ld if x["@type"] == "BreadcrumbList"), None)
            if not art or not re.search(r"T\d\d:\d\d:\d\d[+-]\d\d:\d\d$", art.get("dateModified", "")) \
                    or not re.search(r"[+-]\d\d:\d\d$", art.get("datePublished", "")):
                problems.append(f"{p['slug']}: Article JSON-LD missing, or its dates carry no time zone")
            elif art["datePublished"] > art["dateModified"] or art["author"].get("url") != build.SITE + "about/":
                problems.append(f"{p['slug']}: Article dates out of order, or author.url is not the about page")
            if not crumbs or len(crumbs["itemListElement"]) < 2 or crumbs["itemListElement"][-1].get("item") != url \
                    or any(not i.get("name") or not i.get("item") for i in crumbs["itemListElement"]):
                problems.append(f"{p['slug']}: BreadcrumbList JSON-LD missing or does not end at this page")
        # internal links (changed 2026-12-05 after the outside audit: every page used to carry all 74 question pages).
        # A page carries at most build.RELATED_MAX links under it; every indexable page must be linked from the home page
        # and from at least 3 other pages (counted once, below the loop); on a provider page each section's question
        # page and its pair pages.
        INBOUND.setdefault(p["slug"], set())
        for u in set(re.findall(rf'href="{re.escape(build.BASE)}([a-z0-9-]+)/(?:#[a-z0-9-]+)?"', h)):
            if u != p["slug"]:
                INBOUND.setdefault(u, set()).add(p["slug"])
        under = sum(len(re.findall("<a ", m)) for m in re.findall(r'<nav class="more".*?</nav>', h, re.S))
        if under > build.RELATED_MAX + 2:
            problems.append(f"{p['slug']}: {under} links in the block under the page ({build.RELATED_MAX} at most, plus the link to the full list)")
        # Outside audit round 4 (2026-12-06): an indexable page links no noindex page (build.drop_noindex_links).
        NOIDX = {q["slug"] for q in pages if build.is_noindex(q)}
        if not build.is_noindex(p):
            for u in sorted(set(re.findall(rf'href="{re.escape(build.BASE)}([a-z0-9-]+)/"', h)) & NOIDX):
                problems.append(f"{p['slug']}: links the noindex page {u}")
        if p["type"] == "provider":
            want = {s for ss in build.QUESTION_FOR.values() for s in ss if s in slugs and s not in NOIDX}
            want |= {s for s, ab in build.PAIRS.items() if p["provider"] in ab and s not in NOIDX}
            for s in sorted(want):
                if f'href="{build.BASE}{s}/"' not in h.split('<nav class="more"')[0]:
                    problems.append(f"{p['slug']}: its sections do not link {s}")
    for name in ("robots.txt", "llms.txt", "sitemap.xml", f"{build.KEY}.txt", "404.html", "data/provider-facts.csv"):
        if not (docs / name).exists():
            problems.append(f"docs/{name} missing")
    # the words on the cards: no claim the pages may not make, and every figure stands in the words the card is tied to
    for c in build.preview_cards.cards():
        words = " ".join([c.get("title", ""), c["head"], c.get("big", ""), c.get("line", ""), c.get("foot", "")] + [x for r in c.get("rows", []) for x in r])
        tied = " ".join(c["must"])
        for w in re.findall(r"\b(?:best|cheapest|guaranteed?|should|recommend\w*|top-rated)\b", words, re.I):
            problems.append(f"cards.json: {c['slug']}: the word '{w}' on a card")
        if len(c.get("title", "")) > 90:
            problems.append(f"cards.json: {c['slug']}: the headline is {len(c['title'])} characters long, over 90")
        for k, v in {"two": "2", "six": "6", "eight": "8", "nine": "9"}.items():      # a number written as a word in the headline
            if re.search(rf"(?i)\b{k}\b", c.get("title", "")) and not re.search(rf"(?i)\b(?:{k}|{v})\b", tied):
                problems.append(f"cards.json: {c['slug']}: the headline's '{k}' is not in its must words")
        for n in re.findall(r"\d+(?:,\d{3})*", " ".join([re.sub(r"\b202[67]\b|\bW-[24]s?\b", "", c.get("title", "")), c.get("big", "")] + [r[1] for r in c.get("rows", [])])):
            if not re.search(r"(?<![\d,])" + re.escape(n) + r"(?![\d]|,\d)", tied) and n not in build.preview_cards.WORDS_FOR.get(c["slug"], ()):
                problems.append(f"cards.json: {c['slug']}: the figure {n} on the card is not in its must words")
    # the link-preview image and the logo: real PNG files of the sizes the head tags and Organization.logo promise
    for name, ok, what in ((build.OG_IMAGE, lambda w, h: (w, h) == (1200, 630), "1200x630"),
                           (build.LOGO, lambda w, h: w == h and w >= 112, "square, 112 or more")):
        raw = (docs / name).read_bytes()[:24] if (docs / name).exists() else b""
        if raw[:8] != b"\x89PNG\r\n\x1a\n" or not ok(*struct.unpack(">II", raw[16:24])):
            problems.append(f"docs/{name} missing or not a PNG of the right size ({what})")
    # the 404 page has no address of its own
    nf = (docs / "404.html").read_text() if (docs / "404.html").exists() else ""
    if 'rel="canonical"' in nf or 'og:url' in nf or "index.md" in nf or 'content="noindex"' not in nf or "ld+json" in nf:
        problems.append("404.html: must be noindex, with no canonical, og:url, Markdown link or JSON-LD")
    # the temporary sitemap for Google alone (google-recheck.csv): only pages hidden from Google, and named to no crawler
    again = (docs / "sitemap-recheck.xml").read_text() if (docs / "sitemap-recheck.xml").exists() else ""
    if (ROOT / "google-recheck.csv").exists() and not again:
        problems.append("google-recheck.csv is there but docs/sitemap-recheck.xml was not built")
    for u in re.findall(r"<loc>([^<]+)</loc>", again):
        f = docs / u[len(build.SITE):] / "index.html"
        if not f.exists() or 'content="noindex,follow"' not in f.read_text()[:12000]:
            problems.append(f"sitemap-recheck.xml lists a page that is not hidden from Google: {u}")
    if re.search(r"<lastmod>(?![^<]*T\d\d:\d\d:\d\d[+-]\d\d:\d\d<)", again) or "sitemap-recheck" in (docs / "robots.txt").read_text():
        problems.append("sitemap-recheck.xml: a date has no time and zone, or robots.txt names it")
    # a number travels in a link only when somebody changed it: robots run the scripts too, and "?people=5" on every link gives each page a second address
    for f in docs.glob("*/index.html"):
        h = f.read_text().replace(build.PEOPLE_JS, "")       # the head's script only hands the tab's number to the tools; the rule is about links
        if re.search(r'href="[^"]*[?&]people=', h) or any("!==5?" not in h[max(0, m.start() - 24):m.start()] for m in re.finditer(r'"\?people="\+', h)):
            problems.append(f"{f.parent.name}: a link carries ?people= for the number every page starts with")
    # a link to a spot on one of our pages finds that spot, and a price pressed in a tool or a price table opens at the reader's own month (build.price_spot)
    html_ = {f.parent.name: f.read_text() for f in docs.glob("*/index.html")} | {"": (docs / "index.html").read_text()}
    ids_ = {s: set(re.findall(r'\bid="([^"]+)"', h)) for s, h in html_.items()}
    for s, h in html_.items():
        for u, spot in sorted(set(re.findall(rf'href="(?:{re.escape(build.SITE)}|{re.escape(build.BASE)})(?:([a-z0-9-]+)/)?(?:\?[^"#]*)?#([^"]+)"', h)) | {(s, x) for x in re.findall(r'href="#([^"]+)"', h)}):
            if u in ids_ and spot not in ids_[u]:
                problems.append(f"{s or 'home'}: links /{u}/#{spot}, and that page has no such spot")
        for box in re.findall(r'<(tbody id="(?:jb|mb|fy)-t"|ul class="yb-o")[^>]*>(.*?)</(?:tbody|ul)>', h, re.S):
            for u in re.findall(r'href="/([a-z-]+-cost)/"', box[1]):
                if "your-bill" in ids_.get(u, ()):
                    problems.append(f"{s}: a price in its box opens /{u}/ at the top, not at the reader's own month")
    # the hidden data holds words, never our own marks (2026-12-22: a step list's name had run on into a table)
    def marks(o, key=""):
        if isinstance(o, dict):
            return [x for k, v in o.items() for x in marks(v, k)]
        if isinstance(o, list):
            return [x for v in o for x in marks(v, key)]
        bad = ("{#", "{{", "<!--", "|", "\n", "**") if key in ("name", "headline") else ("{#", "{{", "<!--") if key in ("text", "description") else ()
        return [f"{key} {o[:60]!r}"] if isinstance(o, str) and any(b in o for b in bad) else []
    for f in list(docs.glob("*/index.html")) + [docs / "index.html"]:
        for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', f.read_text(), re.S):
            for x in marks(json.loads(m.group(1))):
                problems.append(f"{f.parent.name}: the JSON-LD carries a raw mark: {x}")
    # the copy button (<!--paste-->) is there where a page asks for it, with every provider of the table in it
    for p in pages:
        if "<!--paste-->" in p["body"]:
            h = (docs / p["slug"] / "index.html").read_text()
            box = re.search(r'<section class="cp".*?</section>', h, re.S)
            want = len(build.PASTE.search(p["body"]).group(1).strip().splitlines()) - 2
            if not box or box.group(0).count('<th scope="row"') != want or "<!--paste-->" in h or "sponsored" in box.group(0):
                problems.append(f"{p['slug']}: the copy button is missing or does not hold the {want} providers of its table")
        if p.get("cost") in build.BILL:                   # the reader's own bill: every sum worked out here again from the provider's own words
            h, who, n = (docs / p["slug"] / "index.html").read_text(), p["cost"], build.BILL_PEOPLE
            box, rest = re.search(r'<section class="jb yb" id="your-bill".*?</section>', h, re.S), re.search(r'<section class="jb yb" id="others-bill".*?</section>', h, re.S)
            said_ = lambda slug, b, e: any(f"${b:g}" in r["value"] and re.search(rf"\${e:g}(?:/month)? per ", r["value"])
                                           for f in ("plan", "roll_price") for r in build.public_rows(slug, f))
            first_ = h.find('<aside class="cta', h.find("<article"))
            if who in build.BILL_OWN:                     # Rippling: a starting price; Buddy Punch: the add-on, the time plan it needs, and the two together
                words_, base_said = " ".join(r["value"] for r in build.public_rows(who, "plan")), said_
                said_ = lambda slug, b, e: (base_said(slug, b, e) if slug != who else
                                            f"Starting at ${e:g} per user per month, plus a ${b:g} per month base fee" in words_ if who == "rippling" else
                                            [b, e] in (got["o"][0], [round(got["o"][0][0] + got["o"][1][0], 2), round(got["o"][0][1] + got["o"][1][1], 2)])
                                            and base_said(who, *got["o"][0]) or f"Starter ${e:g}," in words_ and f"each plus a ${b:g} base fee per month" in words_)
            if (not box or not rest or h.count('id="your-bill"') != 1 or "sponsored" in box.group(0) + rest.group(0)
                    or not h.find("<article") < box.start() < first_ < rest.start() < h.find("<h2", first_)):
                problems.append(f"{p['slug']}: the bill box is missing, holds a partner link, or the order opening, own plans, button, other providers is broken")
            else:
                got = json.loads(re.search(r"window\.YB=(\{.*?\});</script>", h).group(1))
                own = re.findall(r'<tr><th scope="row">([^<]+)</th><td>(\$[\d,.]+)</td></tr>', box.group(0))
                them = re.findall(r'<li><a href="/([a-z-]+)/#your-bill">([^<]+)</a> <span>(\$[\d,.]+)</span></li>', rest.group(0))
                slugs = {build.cost_slug(k): k for k in build.BILL_NAMES}
                if len(own) != len(got["o"]) or [m for _, m in own] != [build.money(b + e * n) for b, e in got["o"]] or not all(said_(who, b, e) for b, e in got["o"]):
                    problems.append(f"{p['slug']}: a sum in the bill box is not the provider's own listed base plus {n} times its fee per person")
                if ([m for *_, m in them] != [build.money(b + e * n) for b, e in got["e"]] or who in [slugs.get(u) for u, _, _ in them] or len(them) != len(build.BILL_NAMES) - (who in build.BILL_NAMES)
                        or [x[1].lower() for x in them] != sorted(x[1].lower() for x in them) or not all(said_(slugs[u], b, e) for (u, _, _), (b, e) in zip(them, got["e"]))):
                    problems.append(f"{p['slug']}: the other providers in the bill box are not A to Z, not complete, or differ from their own readings")
        if "<!--records-request-->" in p["body"]:         # the request to the old payroll company: one box, its gaps, no last payday named until one is typed, no partner link in it
            box = re.findall(r'<section class="jb rr" id="records-request".*?</section>', (docs / p["slug"] / "index.html").read_text(), re.S)
            if len(box) != 1 or sorted(re.findall(r'data-rr="(\w)"', box[0])) != ["a", "b", "c", "d", "w", "y"] or build.REQUEST_NO_DAY not in box[0] or "data-out" in box[0] or "does not give, change or withdraw any notice of cancellation" not in box[0]:
                problems.append(f"/{p['slug']}/: the request to the old payroll company is missing, doubled, or lost a gap or its last sentence")
        if "<!--notice-letter-->" in p["body"]:           # the cancellation notice: one box, its eight gaps, the sentences a sender needs, under the table its days come from; no partner link in it
            h = (docs / p["slug"] / "index.html").read_text()
            box = re.findall(r'<section class="jb rr" id="notice-letter".*?</section>', h, re.S)
            if (len(box) != 1 or sorted(re.findall(r'data-rr="(\w)"', box[0])) != ["a", "b", "c", "d", "e", "f", "n", "y"] or "data-out" in box[0] or "sponsored" in box[0]
                    or any(x not in re.sub(r"<[^>]+>", "", box[0]) for x in ("This is our written notice: we are moving our payroll to another company, and our business goes on.", "without a charge for ending early. If our agreement for payroll has a term, we do not renew it.", build.NOTICE_GOES_ON, "that you deposit the payroll taxes for every payday you run", "What you type stays in your browser. Information, not legal advice."))
                    or not 0 < h.find('id="nb-t"') < h.find('id="notice-letter"')):
                problems.append(f"/{p['slug']}/: the cancellation notice is missing, doubled, lost a gap or a sentence, or no longer stands under the table of notice periods")
        if "<!--pay-calendar-->" in p["body"]:            # the 2027 payday calendar: every day in it worked out again here, by another road than build.py's
            import calendar as _cal
            url_ = f"/{p['slug']}/"
            h = (docs / p["slug"] / "index.html").read_text()
            box, js = re.search(r'<section class="jb pc" id="pay-calendar-box".*?</section>', h, re.S), re.search(r"<script>window\.PC=(\{.*?\});</script>\n<script>(.*?)</script>", h, re.S)
            fed = {date(2027, *x) for x in ((1, 1), (1, 18), (2, 15), (5, 31), (7, 5), (9, 6), (10, 11), (11, 11), (11, 25))}      # K.8, column 2027, read 2026-12-22: Saturday holidays close nothing
            off_ = fed | {date(2026, 12, 25), date(2028, 1, 17)}
            if not box or not js or "<!--pay-calendar-->" in h or "sponsored" in box.group(0) or h.count('id="pay-calendar-box"') != 1:
                problems.append(f"{url_}: the 2027 payday calendar is missing, doubled or holds a partner link")
            else:
                got_ = json.loads(js.group(1))
                want_h = sorted(d.isoformat() for d in off_)
                if sorted(got_["h"]) != want_h:
                    problems.append(f"{url_}: the calendar's bank holidays are not the Federal Reserve's for 2027: {sorted(set(got_['h']) ^ set(want_h))}")
                irs = [x["fact"] for x in csv.DictReader((ROOT / "research" / "official.csv").open(encoding="utf-8")) if x["question"] == "calendar_2027"]
                for iso_, words_ in got_["i"]:
                    d_ = date.fromisoformat(iso_); said_ = f"{_cal.month_name[d_.month]} {d_.day}"
                    if not any(said_ in f and "Form 941" in f for f in irs):
                        problems.append(f"{url_}: the calendar file has an IRS date that no reading gives: {said_}")
                work = [d for d in (date(2026, 12, 1) + timedelta(days=i) for i in range(400)) if d.weekday() < 5 and d not in off_]
                pays = [d for d in work if d.year == 2027 and (d - date(2027, 1, 8)).days % 14 == 0]
                lost = [d for d in (date(2027, 1, 8) + timedelta(days=14 * i) for i in range(26)) if d not in work]
                cells = [re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr_, re.S) for tr_ in re.findall(r"<tr>(.*?)</tr>", re.search(r'<tbody id="pc-t">(.*?)</tbody>', box.group(0), re.S).group(1), re.S)]
                want = [[_cal.month_name[m], "<br>".join(f"{d.strftime('%a')} {d.day}" for d in pays if d.month == m),
                         "<br>".join((lambda z: f"{z.strftime('%a %b')} {z.day}")(work[work.index(d) - 4]) for d in pays if d.month == m)] for m in range(1, 13)]
                if lost or len(pays) != 26 or cells != want:
                    problems.append(f"{url_}: the calendar's table is not the 26 paydays from January 8, sent 4 banking days ahead")
                if ('"#pay-calendar-box"' not in js.group(2) or 'link("table")' not in js.group(2) or js.group(2).count("Source: ") != 2 or "?every=weekly&amp;payday=2027-01-07&amp;send=2" not in box.group(0) or got_.get("k") != {"7": "weekly", "14": "biweekly", "15l": "15th-and-last", "1-15": "1st-and-15th", "m": "monthly"} or got_.get("r") != build.long(build.OFFICIAL["bank_holidays_2027"][0]["date_read"])
                        or any(u in js.group(2) for u in build.REF_URLS)):
                    problems.append(f"{url_}: the copied calendar lost its source line, its reading day, or holds a partner link")
                if "26 paydays in 2027; April and October have three." not in box.group(0):
                    problems.append(f"{url_}: the line above the calendar does not match its paydays")
                if (js.group(2).count("gtag(") != 1 or 'window.gtag("event",k,{every:e.value})' not in js.group(2)
                        or re.search(r"fetch\(|XMLHttp|sendBeacon|localStorage|sessionStorage|cookie|<form", js.group(2) + box.group(0))):
                    problems.append(f"{url_}: the calendar's script sends or keeps more than how often the reader pays")
        if "<!--notice-box-->" in p["body"]:              # the reader's own notice dates: the example days are counted again here from the table's own days
            url_ = f"/{p['slug']}/"
            h = (docs / p["slug"] / "index.html").read_text()
            box, js = re.search(r'<section class="jb pc" id="notice-box".*?</section>', h, re.S), re.search(r"<script>(\(function\(\)\{var d=document,g=function\(i\)\{return d\.getElementById\(i\)\},a=g\(\"nb-d\"\).*?)</script>", h, re.S)
            if not box or not js or "sponsored" in box.group(0) or h.count('id="notice-box"') != 1:
                problems.append(f"{url_}: the box for the reader's notice dates is missing, doubled or holds a partner link")
            else:
                from datetime import datetime as dt_, timedelta as td_
                day_ = lambda x: dt_.strptime(x, "%B %d, %Y")
                rows_ = [[re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)] for r in re.findall(r"<tr>.*?</tr>", box.group(0), re.S)]
                start_ = day_(re.search(r"Notice on (\w+ \d+, \d{4}) runs until", rows_[0][2]).group(1))
                for r_ in rows_[1:]:
                    if day_(r_[2]) != start_ + td_(days=int(r_[1].split()[0])):
                        problems.append(f"{url_}: {r_[0]}: {r_[1]} from {start_:%B %-d, %Y} is not {r_[2]}")
                x_, y_ = (day_(re.search(rf'id="nb-{k}">([^<]+)<', box.group(0)).group(1)) for k in "xy")
                if len(rows_) != 6 or x_ - y_ != td_(days=30) or "y=z-30*D" not in js.group(1):
                    problems.append(f"{url_}: the notice table lost a row, or the day before a term ends is counted wrong")
                if js.group(1).count("gtag(") != 1 or 'window.gtag("event","notice_used")' not in js.group(1) or re.search(r"fetch\(|XMLHttp|sendBeacon|localStorage|cookie", js.group(1)):
                    problems.append(f"{url_}: the script for notice dates sends or keeps the reader's dates")
        if "<!--w2-forms-->" in p["body"]:                # year-end form fees for the reader's own number: worked out again from the page's own table
            url_ = f"/{p['slug']}/"
            h = (docs / p["slug"] / "index.html").read_text()
            box, js = re.search(r'<section class="jb jb--l" id="w2-box".*?</section>', h, re.S), re.search(r"</section>\s*<script>(\(function\(\)\{var d=document,n=d\.getElementById\(\"w2-n\"\).*?)</script>", h, re.S)
            rows_ = {re.sub(r"\s*\(.*", "", c_[0].strip()): c_ for c_ in (l.strip("| ").split("|") for l in p["body"].split("\n") if l.startswith("| ")) if len(c_) == 4}
            if not box or not js or "sponsored" in box.group(0):
                problems.append(f"{url_}: the box for year-end form fees is missing or holds a partner link")
            else:
                base_, each_ = re.search(r"\$(\d+) a year plus \$(\d+) per form", rows_["SurePayroll"][1]).groups()
                want_ = [build.money(int(base_) + 5 * int(each_))] + [build.money(5 * float(re.search(r"\$(\d+(?:\.\d\d)?)", rows_[n_][2]).group(1))) for n_ in ("Buddy Punch", "OnPay", "Square Payroll")]
                if re.findall(r"<b>(\$[^<]+)</b>", box.group(0)) != want_:
                    problems.append(f"{url_}: the box for year-end form fees does not match the table: {want_}")
                if f"Y=[{base_}, {each_}]" not in js.group(1) or js.group(1).count("gtag(") != 1 or 'window.gtag("event","w2forms_used")' not in js.group(1) or re.search(r"fetch\(|XMLHttp|sendBeacon|localStorage|cookie", js.group(1)):
                    problems.append(f"{url_}: the script for year-end form fees has other prices, or sends the reader's number")
        if "<!--paycheck-->" in p["body"]:                # one paycheck in 2026 and 2027: tested here on the IRS's own printed wage tables, not on build.py's sums
            url_ = f"/{p['slug']}/"
            h = (docs / p["slug"] / "index.html").read_text()
            box, js = re.search(r'<section class="jb pc pk" id="paycheck-box".*?</section>', h, re.S), re.search(r"<script>window\.PK=(\{.*?\});</script>\n<script>(.*?)</script>", h, re.S)
            if not box or not js or "<!--paycheck" in h or "sponsored" in box.group(0) or h.count('id="paycheck-box"') != 1:
                problems.append(f"{url_}: the paycheck box is missing, doubled or holds a partner link")
            else:
                got_ = json.loads(js.group(1))
                def tax_(y, pay, n, st, step2=0):         # bracket by bracket from column A alone, so a wrong base amount or a wrong bracket shows
                    left = max(0, pay * n - (0 if step2 else 12900 if st == "m" else 8600)); a = got_["t"][y - 2026][st][step2][0] + [10 ** 9]
                    return sum(max(0, min(left, a[i + 1]) - a[i]) * r for i, r in enumerate((0, .10, .12, .22, .24, .32, .35, .37))) / n
                # IRS Publication 15-T, 2026 and 2027 editions, wage bracket tables: year, paydays a year, at least, less than, then married / head / single, each standard and Step 2 checkbox
                irs_ = [(2026, 52, 345, 355, (0, 4, 0, 12, 4, 21)),
                (2026, 52, 595, 605, (0, 30, 14, 41, 30, 51)),
                (2026, 52, 1035, 1045, (42, 83, 62, 109, 83, 144)),
                (2026, 52, 1475, 1485, (94, 156, 115, 211, 156, 247)),
                (2026, 52, 1915, 1925, (147, 253, 184, 316, 253, 352)),
                (2026, 26, 500, 510, (0, 0, 0, 4, 0, 20)),
                (2026, 26, 850, 865, (0, 24, 0, 40, 24, 61)),
                (2026, 26, 1585, 1605, (36, 108, 67, 129, 108, 181)),
                (2026, 26, 2525, 2555, (137, 221, 180, 321, 221, 393)),
                (2026, 26, 3845, 3875, (296, 510, 372, 638, 510, 710)),
                (2026, 24, 540, 550, (0, 0, 0, 4, 0, 21)),
                (2026, 24, 890, 905, (0, 23, 0, 40, 23, 62)),
                (2026, 24, 1640, 1660, (31, 107, 64, 130, 107, 179)),
                (2026, 24, 2575, 2610, (129, 220, 176, 312, 220, 387)),
                (2026, 24, 4150, 4185, (318, 549, 400, 688, 549, 765)),
                (2026, 12, 1075, 1095, (0, 0, 0, 8, 0, 41)),
                (2026, 12, 1795, 1825, (0, 47, 0, 82, 47, 126)),
                (2026, 12, 3305, 3345, (64, 217, 131, 264, 217, 364)),
                (2026, 12, 5175, 5245, (262, 444, 354, 629, 444, 781)),
                (2026, 12, 8325, 8395, (640, 1103, 805, 1381, 1103, 1537)),
                (2027, 52, 350, 360, (0, 4, 0, 12, 4, 21)),
                (2027, 52, 600, 610, (0, 29, 13, 40, 29, 51)),
                (2027, 52, 1040, 1050, (41, 82, 61, 107, 82, 142)),
                (2027, 52, 1480, 1490, (92, 151, 114, 207, 151, 245)),
                (2027, 52, 1920, 1930, (145, 248, 177, 313, 248, 350)),
                (2027, 26, 510, 520, (0, 0, 0, 4, 0, 20)),
                (2027, 26, 840, 855, (0, 21, 0, 37, 21, 58)),
                (2027, 26, 1540, 1560, (27, 100, 59, 121, 100, 166)),
                (2027, 26, 2400, 2420, (116, 203, 160, 284, 203, 355)),
                (2027, 26, 3650, 3680, (267, 456, 313, 582, 456, 656)),
                (2027, 24, 540, 550, (0, 0, 0, 3, 0, 20)),
                (2027, 24, 880, 895, (0, 20, 0, 37, 20, 60)),
                (2027, 24, 1575, 1595, (20, 97, 55, 120, 97, 159)),
                (2027, 24, 2455, 2475, (108, 202, 156, 275, 202, 352)),
                (2027, 24, 3860, 3895, (278, 473, 325, 608, 473, 688)),
                (2027, 12, 1075, 1095, (0, 0, 0, 5, 0, 39)),
                (2027, 12, 1745, 1775, (0, 38, 0, 72, 38, 118)),
                (2027, 12, 3125, 3165, (38, 190, 107, 238, 190, 312)),
                (2027, 12, 4885, 4925, (214, 401, 309, 545, 401, 699)),
                (2027, 12, 7695, 7765, (553, 941, 648, 1210, 941, 1371))]
                for y, n, lo, hi, want in irs_:
                    for (st, b), w in zip((("m", 0), ("m", 1), ("h", 0), ("h", 1), ("s", 0), ("s", 1)), want):
                        if abs(tax_(y, (lo + hi) / 2, n, st, b) - w) > .51:
                            problems.append(f"{url_}: the paycheck box gives {tax_(y, (lo + hi) / 2, n, st, b):.2f} where the IRS's {y} table prints ${w} ({n} paydays, {st}, {lo} to {hi})")
                for y in (0, 1):
                    for st in "smh":
                        for b in (0, 1):
                            a, c = got_["t"][y][st][b]      # the IRS prints half-dollar thresholds rounded up: its own base amounts are up to 17 cents off
                            if any(abs(c[i] - c[i - 1] - (a[i] - a[i - 1]) * r) > .2 for i, r in zip(range(1, 8), (0, .10, .12, .22, .24, .32, .35))):
                                problems.append(f"{url_}: a base amount in the paycheck box does not add up ({2026 + y}, {st})")
                usd = lambda x: f"${x + 1e-7:,.2f}"
                one_ = lambda y: (lambda t: (t, 124.0, 29.0, 2000 - 153 - t, 153.0))(round(tax_(y, 2000, 26, "s") + 1e-7, 2))
                cells = re.findall(r"<td>(.*?)</td>", re.search(r'<tbody id="pk-t">(.*?)</tbody>', box.group(0), re.S).group(1))
                if cells != [usd(x) for pair in zip(one_(2026), one_(2027)) for x in pair] or usd(one_(2027)[3] - one_(2026)[3]) + " more" not in box.group(0):
                    problems.append(f"{url_}: the paycheck shown at first is not $2,000 every two weeks worked out again")
                many = re.search(r'<table class="pk-m">(.*?)</table>', h, re.S)
                for tr_ in re.findall(r"<tr>(.*?)</tr>", many.group(1).split("<tbody>")[1], re.S) if many else [""]:
                    c_ = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr_)
                    if len(c_) != 7 or [usd(tax_(y, float(c_[0].strip("$").replace(",", "")), 26, st)) for st in "smh" for y in (2026, 2027)] != c_[1:]:
                        problems.append(f"{url_}: a row of the paycheck table is not what the IRS's tables give: {c_}")
                if got_["b"] != [184500, 192300]:
                    problems.append(f"{url_}: the paycheck box has another Social Security limit than the tax pages")
                if (js.group(2).count("gtag(") != 1 or 'window.gtag("event","paycheck_used",{every:e.value})' not in js.group(2)
                        or re.search(r"fetch\(|XMLHttp|sendBeacon|localStorage|sessionStorage|cookie|<form|location\.", js.group(2) + box.group(0))):
                    problems.append(f"{url_}: the paycheck box sends or keeps more than how often the reader pays")
        if "<!--my-bill-->" in p["body"]:                 # the reader's own bill next to the listed prices: sums worked out again, and the amount goes nowhere
            h, n = (docs / p["slug"] / "index.html").read_text(), build.BILL_PEOPLE
            box, js = re.search(r'<section class="jb yb mb" id="my-bill-box".*?</section>', h, re.S), re.search(r"<script>window\.MB=(\[.*?\]);</script>\n<script>(.*?)</script>", h, re.S)
            slugs = {build.price_spot(k): k for k in build.BILL_NAMES}
            rows = re.findall(r'<tr><th scope="row"><a href="([^"]+)">([^<]+)</a></th><td>(\$[\d,.]+)</td></tr>', box.group(0)) if box else []
            fees = json.loads(js.group(1)) if js else []
            listed_ = lambda slug, b, e: any(f"${b:g}" in r["value"] and re.search(rf"\${e:g}(?:/month)? per ", r["value"]) for f in ("plan", "roll_price") for r in build.public_rows(slug, f))
            if not box or not js or "<!--my-bill-->" in h or "sponsored" in box.group(0) or h.count('id="my-bill-box"') != 1 or 'id="my-bill"' not in h:
                problems.append(f"{p['slug']}: the box for the reader's own bill is missing, twice there, or holds a partner link")
            elif ([x[1].lower() for x in rows] != sorted(x[1].lower() for x in rows) or {slugs.get(u) for u, _, _ in rows} != set(build.BILL_NAMES) or len(rows) != len(fees)
                    or [m for *_, m in rows] != [build.money(b + e * n) for b, e in fees] or not all(listed_(slugs[u], b, e) for (u, _, _), (b, e) in zip(rows, fees))):
                problems.append(f"{p['slug']}: the box for the reader's own bill is not A to Z, not complete, or a sum is not the provider's own listed price")
            elif (js.group(2).count("gtag(") != 1 or 'window.gtag("event","mybill_used",{people:+n.value})' not in js.group(2) or js.group(2).count("b.value") != 1
                    or re.search(r"fetch\(|sendBeacon|XMLHttp|Storage|cookie|<form", js.group(2) + box.group(0))):
                problems.append(f"{p['slug']}: the page says the amount stays in the browser, and its script does more with it than the sum")
        if "<!--first-year-->" in p["body"]:             # the first 12 months after each offer: every sum worked out again, and the amount typed goes nowhere
            h, n = (docs / p["slug"] / "index.html").read_text(), build.BILL_PEOPLE
            box, js = re.search(r'<section class="jb yb mb fy" id="first-year-box".*?</section>', h, re.S), re.search(r"<script>window\.FY=(\{.*?\});</script>\n<script>(.*?)</script>", h, re.S)
            rows = re.findall(r'<tr><th scope="row"><a href="([^"]+)">([^<]+)</a>[^<]*<small>([^<]+)</small></th><td>(\$[\d,.]+)</td><td>(\$[\d,.]+)</td></tr>', box.group(0)) if box else []
            want, fy = [(u, name, build.money(a), build.money(b)) for name, u, a, b in first_year_again()], json.loads(js.group(1)) if js else {}
            if not box or not js or "<!--first-year-->" in h or "sponsored" in box.group(0) or h.count('id="first-year-box"') != 1 or 'id="first-12-months"' not in h:
                problems.append(f"{p['slug']}: the table of the first 12 months is missing, twice there, or holds a partner link")
            elif [(u, name, a, b) for u, name, _, a, b in rows] != want or [build.money((b + e * n) * m + x) for b, e, m, x, _ in fy["r"]] != [w[2] for w in want]:
                problems.append(f"{p['slug']}: the table of the first 12 months does not say what the listed prices and the offers' own words come to: {rows} instead of {want}")
            elif [q[1] for q in fy["q"]] != [12] + [months_paid(q[4], build.first_year_reading(*q[5:])["value"])[0] if not q[4] or str(build.TODAY) <= q[4] else 12 for q in build.FIRST_QUOTE[1:]]:
                problems.append(f"{p['slug']}: a quote's months in the table of the first 12 months are not what the offer's own words give")
            elif (js.group(2).count("gtag(") != 1 or 'window.gtag("event","firstyear_used",{people:+n.value,next_to:h?F.q[+s.value][0]:"nothing"})' not in js.group(2) or js.group(2).count("q.value") != 1
                    or re.search(r"fetch\(|sendBeacon|XMLHttp|Storage|cookie|<form", js.group(2) + box.group(0))):
                problems.append(f"{p['slug']}: the page says the amount stays in the browser, and its script does more with it than the sum")
        for mark in ("january-box", "january-line"):      # last day to start and listed price: worked out here again, from the two tables' own readings
            if f"<!--{mark}-->" not in p["body"]:
                continue
            h = (docs / p["slug"] / "index.html").read_text()
            box = re.search(r'<section class="jb[^"]*" id="your-january".*?</section>', h, re.S)      # by its name: another box may stand above it
            jan = (ROOT / "content" / f"{build.JAN_PAGE}.md").read_text()
            today, n = str(build.first_open_day()), build.JAN_BOX_PEOPLE
            iso = lambda m: f"{2026 if m[0] == 'December' else 2027}-{12 if m[0] == 'December' else 1:02d}-{int(m[1]):02d}"
            lines, rows, sends = [ln.split("|") for ln in build.PASTE.search(jan).group(1).strip().splitlines()], {}, {}
            cols = [i for i, c in enumerate(lines[0]) if c.strip().startswith("Payday")][-2:]
            for c in lines[2:]:
                rows[re.match(r"\s*\[([^\]]+)\]", c[1]).group(1)] = [[iso(m) for m in re.findall(r"(December|January) (\d+)", c[i])][:-1] for i in cols]
                sends[re.match(r"\s*\[([^\]]+)\]", c[1]).group(1)] = [build.date.fromisoformat(iso(re.findall(r"(December|January) (\d+)", c[i])[-1])) for i in cols]      # the last day to send payroll
            still = [sorted(d for r in rows.values() for d in r[i] if d >= today) for i in (0, 1)]
            if not any(still):
                if box:
                    problems.append(f"{p['slug']}: the January box is still there after its last day")
                continue
            i = 0 if sum(any(d >= today for d in r[0]) for r in rows.values()) >= 3 else 1      # the payday three or more can still be started for
            fees = {(x[2], x[3]): x[4] + x[5] * n for x in build.one_rows()}
            want = {}
            for name, (short, slug, plan) in build.JAN_PLAN.items():
                want[short] = (rows[name][i], fees[slug, plan])
            go = re.findall(r'<tr class="jb-o"><td colspan="3"><a href="([^"]+)" rel="([^"]+)" target="_blank" data-out="([^"]+)" data-pos="january">([^<]+)</a> <span class="ref-note">([^<]+)</span>', box.group(0)) if box else []
            if p["slug"] == build.JAN_GO:      # each provider's way out, all of them or none, and each says which kind it is
                paid = lambda k: bool((build.LINKS.get(k) or {}).get("approved"))
                if ([k for _, _, k, _, _ in go] != [build.JAN_PLAN[n][1] for n in sorted(build.JAN_PLAN, key=lambda n: build.JAN_PLAN[n][0].lower())]
                        or any(("sponsored" in rel) != paid(k) or ("(referral link)" in words) != paid(k) or ("may pay this site a fee" in note) != paid(k)
                               or (note == "Not a paid link.") == paid(k) or (paid(k) and build.html.unescape(url) != build.LINKS[k]["url"]) for url, rel, k, words, note in go)):
                    problems.append(f"{p['slug']}: a provider's link in the January box is missing, out of order or says the wrong kind")
                owned = [r["value"] for r in csv.DictReader((ROOT / "research" / "providers" / "paychex.csv").open(encoding="utf-8")) if r["field"] == "other_switching_note" and "SurePayroll" in r["value"]]
                if box.group(0).count("SurePayroll belongs to ") != 1 or not owned or "subsidiary" not in owned[-1]:
                    problems.append(f"{p['slug']}: the line on who owns SurePayroll is missing or no reading of Paychex's own pages holds it")
            elif go:
                problems.append(f"{p['slug']}: the January box has provider links; only {build.JAN_GO} may")
            if not box or f"<!--{mark}-->" in h or ("sponsored" in box.group(0) and p["slug"] != build.JAN_GO) or 'id="jb-n"' not in box.group(0):
                problems.append(f"{p['slug']}: the January box is missing, or holds a partner link")
            elif mark == "january-box" and p["slug"] != build.JAN_PAGE and f"/{build.JAN_PAGE}/#first-january-payday" not in box.group(0):
                problems.append(f"{p['slug']}: the January box does not link the table that holds the source of each day")
            elif mark == "january-box":
                seen = {a: (b, c) for a, b, c in re.findall(r'<tr><th scope="row"><a href="/switch-to-[^"]+">([^<]+)</a></th><td>([^<]+)</td><td><a href="/[^"]+">([^<]+)</a></td></tr>', box.group(0))}
                bad_ = [s for s, (days, fee) in want.items() if s not in seen or seen[s][1] != build.money(fee)]
                if bad_ or list(seen) != sorted(seen, key=str.lower) or len(seen) != len(rows):
                    problems.append(f"{p['slug']}: the January box differs from the listed prices: {', '.join(bad_) or 'order or number of rows'}")
                # the day to start by, "Whole setup: ... Bank account entered by ... Fits before January 8." of each company: from the numbers in its own words, counted here day by day, for today and
                # for every day until the payday; the bank account's day from the payday table
                setup = re.findall(r'<tr class="jb-w"><td colspan="3">(.*?)Whole setup: (.*?)\. (Bank account entered|Direct deposit applied for) by <span>([^<]+)</span>\. <b>([^<]+)</b></td></tr>', box.group(0))
                held = json.loads(re.search(r"window\.JB=(\[.*?\]);</script>", h).group(1))
                pay = [build.date(2027, 1, 8), build.date(2027, 1, 15)]
                if len(setup) != len(seen) or [x[4] for x in held] != list(seen):
                    problems.append(f"{p['slug']}: the January box has {len(setup)} whole-setup lines for {len(seen)} companies")
                long_name = {v[0]: k for k, v in build.JAN_PLAN.items()}
                ahead = [build.first_open_day() + build.timedelta(days=q) for q in range(0, 24)]
                for (offer, words, step, bank, says), short, x in zip(setup, seen, held):
                    name = long_name[short]
                    said_ = lambda d: build.long(str(d)).split(",")[0]
                    last = lambda q, day: said_(max(rows[name][q])) + (f" ({said_(min(rows[name][q]))} if its review takes 7 business days)" if len(rows[name][q]) == 2 and str(min(rows[name][q])) >= str(day) else "")
                    count = lambda q, day: [*setup_verdict(short, pay[q], rows[name][q], words, day, sends[name][q]), last(q, day)]
                    if [seen[short][0], says, bank] != count(i, ahead[0]):
                        problems.append(f"{p['slug']}: {short} reads {words!r}, and the January box says {[seen[short][0], says, bank]!r}; counted here: {count(i, ahead[0])!r}")
                    if (step == "Direct deposit applied for") != (short == "Patriot"):
                        problems.append(f"{p['slug']}: {short}'s first step in the January box is {step!r}")
                    if x[0] != rows[name]:
                        problems.append(f"{p['slug']}: {short}'s last days in the January box's script differ from the payday table")
                    JAN_LATER.append((p["slug"], short, x, [[count(q, day) for q in (0, 1)] for day in ahead], ahead))      # the box's own script is asked for each of these days in one run, below
                    if bool(offer) != (p["slug"] == "offers") or (offer and not re.match(r"(?:Offer: .+|No offer shown on its pages)\. $", offer)):
                        problems.append(f"{p['slug']}: {short}'s offer in the January box reads {offer!r}")
                if p["slug"] == build.JAN_PAGE:      # "Payday January 8: Gusto (start by December 24) fits; ...": the list above the table puts each company where the count here puts it, with the same day
                    told = {int(d): said.rstrip(".").split("; ") for which, said in re.findall(r"<strong>Payday January ([\d or]+):</strong> ([^<]+)</li>", h) for d in which.split(" or ")}
                    for q, short, words in [(q, s, x[1]) for q in (0, 1) if still[q] for s, x in zip(seen, setup)]:
                        by, v = setup_verdict(short, pay[q], rows[long_name[short]][q], words, ahead[0], sends[long_name[short]][q])
                        part = next((x for x in told.get(pay[q].day, []) if re.search(rf"\b{short}\b", x)), "")
                        size = (re.search(r"(?:no more than|^Even) (\d+ (?:business )?(?:days|weeks?))", v) or [0, ""])[1]
                        place = next(b for a, b in (("^The last day", "last day to start has passed at"), ("^Ask ", " no time, so ask$"), ("^Even ", rf"^at {short}, even {size} is longer than the time left, so ask$"),
                                                    ("^It fits", rf" if it takes no more than {size}$"), ("^By the times", r"\) fits? by the times (?:its|their) pages give$"), ("", "(?!)")) if re.search(a, v))
                        if not re.search(place, part) or (by not in ("ask", "passed") and not re.search(rf"\b{short} \((?:start by )?{by}\)", part)):
                            problems.append(f"{p['slug']}: the list above the table says {part!r} of {short} for January {pay[q].day}; counted here: {by!r}, {v!r}")
            else:
                lo, hi = min(f for _, f in want.values()), max(f for _, f in want.values())
                if f">{build.money(lo)} to {build.money(hi)}</b>" not in box.group(0) or f">{build.jan_when([still[i][0], still[i][-1]], today)}</b>" not in box.group(0):
                    problems.append(f"{p['slug']}: the January line differs from the payday table or the listed prices")
        if "<!--my-last-day-->" in p["body"] and "<!--lastdays-->" in p["body"]:      # "Who runs your payroll now?": one choice for each row, each with a cancel page that exists
            h = (docs / p["slug"] / "index.html").read_text()
            box = re.search(r'<section class="jb jb--l ld fb".*?</section>\n<script>.*?</script>', h, re.S)
            rows = re.search(r"((?:^\|.*\n)+)\n*<!--lastdays-->", p["body"], re.M).group(1).strip().splitlines()[2:]
            names = [re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", r.strip().strip("|").split("|")[0].strip()) for r in rows]
            leave = json.loads(re.search(r"C=(\[.*?\]),B=", box.group(0)).group(1)) if box else []
            if (not box or "my-last-day-->" in h or [build.html.unescape(x) for x in re.findall(r'<option value="\d+">([^<]*)</option>', box.group(0))] != names
                    or len(leave) != len(rows) or any(not c or not (docs / c / "index.html").exists() for c in leave)
                    or "sponsored" in box.group(0) or any(u in box.group(0) for u in build.REF_URLS)):
                problems.append(f"{p['slug']}: the company picker does not hold the {len(rows)} companies of its table, each with its cancel page")
            # the days shown before a reader picks: each one stands in that company's own row, and the row's earliest day is never left out (12-22)
            short = re.search(r"<!--my-last-day-->(.*?)<!--/my-last-day-->", p["body"], re.S)
            days = lambda s: {build._last_day(m) for m in build._LASTDAY.finditer(s)}
            for name, said in re.findall(r"^- \*\*(.+?):\*\* (.*)", re.sub(r"\{\{when:[^|]*\||\}\}", "", short.group(1)) if short else "", re.M):
                row = next((r for r, n in zip(rows, names) if n.replace("(", "").replace(")", "") == name), None)
                cell = re.sub(r" \(passed\)|(?<=\()passed; ", "", row.strip().strip("|").split("|")[1]) if row else ""      # the build has marked the days that are over in the row, not yet in the list
                if not row or not days(said) <= days(cell) or (days(said) and min(days(said)) != min(days(cell))) or (not days(said) and "No direct deposit day" not in cell):
                    problems.append(f"{p['slug']}: the days shown for {name} above the table are not those of its row, or leave its earliest day out")
        if "<!--paste-days-->" in p["body"]:        # the same button under a table of last days: every row, every source page
            h = (docs / p["slug"] / "index.html").read_text()
            box = re.search(r'<section class="cp".*?</section>', h, re.S)
            rows = re.search(r"((?:^\|.*\n)+)\n*<!--lastdays-->", p["body"], re.M).group(1).strip().splitlines()[2:]
            pages_named = {u for r in rows for u in re.findall(r"\((https?://[^)\s]+)\)", r)}
            if (not box or box.group(0).count('<th scope="row"') != len(rows) or "<!--paste-days-->" in h or "sponsored" in box.group(0)
                    or any(f'href="{u}"' not in box.group(0) for u in pages_named)):
                problems.append(f"{p['slug']}: the copy button is missing or does not hold the {len(rows)} rows of its table with their source pages")
    # sitemap dates carry a time zone and every page listed in llms.txt points at a Markdown copy that was built
    if re.search(r"<lastmod>(?![^<]*T\d\d:\d\d:\d\d[+-]\d\d:\d\d<)", sm):
        problems.append("sitemap.xml: a lastmod has no time and zone")
    for u in re.findall(r"\]\((" + re.escape(build.SITE) + r"[^)]*index\.md)\)", llms):
        if not (docs / u[len(build.SITE):]).exists():
            problems.append(f"llms.txt links a Markdown copy that was not built: {u}")
    for forbidden in ("BRIEF.md", "RESUME.md", "GROWTH.md", "RUNBOOK.md", "CLAUDE.md"):
        if (docs / forbidden).exists():
            problems.append(f"docs/{forbidden} must not be published")
    # every address of the last publish is still there: search engines and answers link it. "All green" used to say only that the pages
    # it found were right, never that one was missing (2026-12-22). A page taken down on purpose: ALLOW_GONE=slug,slug or redirects.json.
    compared = last_publish()
    problems += vanished(compared, docs)

if JAN_LATER and shutil.which("node"):       # "Fits before January 8 if you start by December 24.": the script on the page says for each day ahead what the count here says
    _js = build.JAN_BOX_JS
    _run = ("var R=[],D=" + re.search(r"D=(\[[^\]]+\])", _js).group(1) + ",HOL=" + re.search(r"HOL=(\[[^\]]+\])", _js).group(1) + ",k,p;" + _js[_js.index("function day(s)"):_js.index("var p=R.filter")]
            + "console.log(JSON.stringify(" + json.dumps([[x, [str(d) for d in days]] for _, _, x, _, days in JAN_LATER]) + ".map(function(q){return q[1].map(function(t){k=t;return[0,1].map(function(i){p=i;return row(q[0])})})})))")
    try:
        for (slug, short, _, want, days), got in zip(JAN_LATER, json.loads(subprocess.run(["node", "-e", _run], capture_output=True, text=True, timeout=30).stdout)):
            wrong = [(str(d), g, w) for d, w, g in zip(days, want, got) if g != w]
            if wrong:
                problems.append(f"{slug}: on {len(wrong)} of {len(days)} days ahead the January box's script says something else for {short} than the count here, first on {wrong[0][0]}: {wrong[0][1]} instead of {wrong[0][2]}")
    except (ValueError, subprocess.SubprocessError) as e:
        problems.append(f"the January box's script could not be run in node: {e}")

if '/[?&]from=(letter|owner-test)(?:&|$)/.test(location.search))history.replaceState(' not in build.ANALYTICS or 'contains "from=letter"' not in next(p["body"] for p in pages if p["slug"] == "privacy"):
    problems.append("analytics.html no longer counts a visit from an email of ours (from=letter), or the privacy page no longer says so")

if "--built" in sys.argv:       # what stays in the reader's browser: a number of people and a payday, in the tab's own memory, and two pages say so (2026-12-22)
    _keeps = {f'sessionStorage.{x}' for x in ('getItem("payday")', 'setItem("payday",p)')}
    _letter = {f'sessionStorage.{x}' for x in ('getItem("letter-"+i)', 'setItem("letter-"+i,v)')}      # a letter's company, business and client number; never its last payday, which would stop payroll unseen
    for p in pages:
        f = (docs if p["slug"] == "index" else docs / p["slug"]) / "index.html"
        h = f.read_text() if f.exists() else ""
        rest = h.replace(f"<script>{build.PEOPLE_JS}</script>", "")
        has = any(f'id="{i}"' in rest for i in build.PEOPLE_FIELDS)
        if has != (rest != h) or (has and h.find(build.PEOPLE_JS) > h.find("</head>")):
            problems.append(f"{p['slug']}: a tool asks for a number of people and the head's script that keeps it is not there, or the other way round")
        said = set(re.findall(r"(?:session|local)Storage[.\[][^;}]*?\)", rest))
        if ('id="rr-l"' in rest) != (_letter <= said) or ('id="rr-l"' in rest and (rest.count('["rr-c","rr-b","rr-n"].forEach(') != 1 or rest.count("keep(i,") != 3)):
            problems.append(f"{p['slug']}: a letter keeps something other than the company, the business and the client number in the reader's tab")
        other = said - _keeps - (_letter if 'id="rr-l"' in rest else set())
        if other or "document.cookie" in rest:
            problems.append(f"{p['slug']}: a script keeps something else in the reader's browser: {', '.join(sorted(other))[:120]}")
        for i in build.PEOPLE_FIELDS:
            m = re.search(rf'<label for="{i}">([^<]+)</label>', rest)
            if f'id="{i}"' in rest and not (m and "people" in m[1].lower()):
                problems.append(f"{p['slug']}: the field {i} is kept as a number of people, and its label does not ask for one: {m and m[1]!r}")
    for slug in ("privacy", "disclosure"):
        if "The number of people you type into a tool, the first payday you pick, and the company, your business and the client number you type into a letter also stay in the browser tab you are using" not in next(p["body"] for p in pages if p["slug"] == slug):
            problems.append(f"{slug}: does not say what stays in the browser tab: the number of people, the payday, and what is typed into a letter")

if "--built" in sys.argv:
    home_links = INBOUND  # {page: the pages that link it}
    for p in pages:
        if p["slug"] in ("index", "404") or p.get("notfound") or build.is_noindex(p):
            continue
        frm = home_links.get(p["slug"], set())
        if "index" not in frm:
            problems.append(f"{p['slug']}: the home page does not link it")
        if len(frm - {"index"}) < 3:
            problems.append(f"{p['slug']}: linked from only {len(frm - {'index'})} pages besides the home page (3 at least)")
print(f"{len(pages)} pages checked, {len(problems)} problems" + (f"; {len(compared)} files of the last publish compared with this build" if "--built" in sys.argv else ""))
for x in problems:
    print(" -", x)
long_titles = sorted(((len(p["title"]), p["slug"]) for p in pages if len(p.get("title", "")) > 75), reverse=True)
if long_titles:
    print(f"note: {len(long_titles)} page titles (the h1) are over 75 characters; search results get their shorter seo_title")
sys.exit(1 if problems else 0)
