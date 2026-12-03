#!/usr/bin/env python3
"""Builds Payroll Switch Guide.

research/providers/*.csv + research/official.csv + content/*.md  ->  docs/ (HTML, a Markdown copy of every page,
sitemap.xml, robots.txt, llms.txt, data/*.csv). Every provider fact on the site comes from a CSV row that names the
provider's own page and the day it was read; build.py never invents a value.
"""
import csv
import hashlib
import html
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import markdown

ROOT = Path(__file__).parent
OUT = ROOT / "docs"
CFG = json.loads((ROOT / "site.json").read_text())
NAME, HOST, BASE, KEY, REPO = CFG["name"], CFG["host"], CFG["base"], CFG["indexnow_key"], CFG["repo"]
SITE = f"https://{HOST}{BASE}"
TAGLINE = CFG["tagline"]
ADVICE = "This page is information, not tax, legal or payroll advice."
ALL_PROVIDERS = json.loads((ROOT / "providers.json").read_text())
PROVIDERS = [p for p in ALL_PROVIDERS if not p.get("skip")]
LINKS = json.loads((ROOT / "links.json").read_text()) if (ROOT / "links.json").exists() else {}
ANALYTICS = (ROOT / "analytics.html").read_text() if (ROOT / "analytics.html").exists() else ""
VERIFY = (ROOT / "verify.html").read_text() if (ROOT / "verify.html").exists() else ""


def long(d):
    """2026-12-02 -> December 2, 2026"""
    return date.fromisoformat(d).strftime("%B %-d, %Y")


# ---------------------------------------------------------------- readings
def clean(v):
    """Takes a reader's cross-references to other rows out of a value (they mean nothing to a visitor)."""
    v = re.sub(r"\s*\((?:see|details are in)[^)]*\brows\b[^)]*\)", "", v, flags=re.I)
    v = re.sub(r",?\s*see (?:the )?[a-z_ ]*\brows\b", "", v, flags=re.I)
    v = re.sub(r"\s*\(see [a-z]+(?:_[a-z0-9]+)+\)", "", v)
    v = re.sub(r"\s*Details are in the [a-z_ ]*\brows\b\.?", "", v, flags=re.I)
    return v.strip()


META_FIELDS = ("serves_us_small_employers", "prices_in_plain_html", "pages_not_readable")


def load_facts():
    facts = {}
    for p in ALL_PROVIDERS:
        path = ROOT / "research" / "providers" / f"{p['slug']}.csv"
        d = {}
        if path.exists():
            with path.open(newline="") as f:
                for r in csv.DictReader(f):
                    r = {k: (v or "").strip() for k, v in r.items()}
                    r["value"] = clean(r["value"])
                    # a row the owner moved to topic "meta" is kept for the owner and never shown
                    hidden = r["topic"] == "meta" and r["field"] not in META_FIELDS
                    d.setdefault(("hidden:" if hidden else "") + r["field"], []).append(r)
        facts[p["slug"]] = d
    return facts


def load_official():
    path = ROOT / "research" / "official.csv"
    d = {}
    if path.exists():
        with path.open(newline="") as f:
            for r in csv.DictReader(f):
                d.setdefault(r["question"].strip(), []).append({k: (v or "").strip() for k, v in r.items()})
    return d


FACTS = load_facts()
OFFICIAL = load_official()
PROVIDERS = [p for p in PROVIDERS if FACTS.get(p["slug"])]     # only providers that have been read
SILENT = ("not stated", "could not be read", "not applicable", "n/a", "none stated", "none found")


def silent(v):
    return not v or v.strip().lower().startswith(SILENT)


def rows(slug, field, stated_only=False):
    out = FACTS.get(slug, {}).get(field, [])
    return [r for r in out if not silent(r["value"])] if stated_only else out


def read_day(slug):
    days = [r["date_read"] for rs in FACTS.get(slug, {}).values() for r in rs if r.get("date_read")]
    return max(days) if days else None


def sentence(v):
    v = v.strip()
    if v and v[-1] not in ".!?)":
        v += "."
    return v[:1].upper() + v[1:]


def short_url(u):
    p = urlparse(u)
    path = p.path.rstrip("/")
    s = p.netloc.replace("www.", "") + path
    return s if len(s) <= 60 else s[:57] + "..."


def src(r):
    return f"[{short_url(r['url'])}]({r['url']})"


def fact_paragraphs(p, field):
    """Markdown paragraphs for one field of one provider: each stated row with its source, or one honest 'not stated'."""
    n, day = p["name"], long(read_day(p["slug"]))
    stated = rows(p["slug"], field, True)
    # a row that opens "not stated" but goes on to say what the page did say is still worth showing, in its own words
    detail = [r for r in rows(p["slug"], field) if silent(r["value"]) and len(r["value"]) > 70
              and not r["value"].lower().startswith("could not be read")]
    if not stated and not detail:
        unread = [r for r in rows(p["slug"], field) if r["value"].lower().startswith("could not be read")]
        if unread:
            return (f"This could not be read from {n}'s pages on {day} (the page did not load for a plain reader). "
                    f"Ask {n} directly before relying on anything here.")
        return f"{n}'s pages read on {day} did not state this. Ask {n} directly before you rely on a date or a figure."
    out = []
    for r in stated + detail:
        note = " (seen only through a page summary, not confirmed in the page's own text)" if r.get("read_method") == "webfetch" else ""
        out.append(f"{sentence(r['value'])} Source: {src(r)}, read {long(r['date_read'])}{note}.")
    return "\n\n".join(out)


def one_line(p, field):
    """All stated values of a field joined in one line (for tables and quick answers); '' when silent."""
    return " ".join(sentence(r["value"]) for r in rows(p["slug"], field, True))


# ---------------------------------------------------------------- provider pages
SECTIONS = [
    ("steps", "The steps {n} describes"),
    ("data_needed", "What {n} says it needs from your old provider"),
    ("time_stated", "How long {n} says a switch takes"),
    ("history_migration", "Whether {n} brings over your payroll history"),
    ("who_does_setup_and_cost", "Who does the setup, and what {n} says it costs"),
    ("jan1_cutoff", "Starting on January 1: any cutoff or date {n} states"),
    ("mid_year_mid_quarter", "Switching to {n} mid-year or mid-quarter"),
    ("w2_and_tax_forms", "W-2s and quarterly tax forms after a switch to {n}"),
]
QUICK = [
    ("time_stated", "How long does it take to switch to {n}?"),
    ("data_needed", "What does {n} need from my old payroll provider?"),
    ("mid_year_mid_quarter", "Can I switch to {n} in the middle of the year?"),
    ("history_migration", "Does {n} move my payroll history over?"),
    ("jan1_cutoff", "Is there a cutoff to start with {n} on January 1?"),
    ("plan", "What does {n} charge per month?"),
    ("w2_and_tax_forms", "Who files the W-2s after I switch to {n}?"),
]


def official(key, i=0):
    r = OFFICIAL.get(key, [])
    return r[i] if len(r) > i else None


def official_line(key, i=0):
    r = official(key, i)
    return f"{sentence(r['fact'])} Source: [{r['agency']}, {short_url(r['url'])}]({r['url']})." if r else ""


def cta_for(p):
    """The call to action for a provider: an approved, disclosed referral link if links.json has one, else a plain link."""
    link = LINKS.get(p["slug"])
    if link and link.get("approved"):
        return {"url": link["url"], "label": link["label"], "note": link["disclosure"], "sponsored": True, "key": p["slug"]}
    r = (rows(p["slug"], "switch_page", True) or rows(p["slug"], "pricing_page", True) or [None])[0]
    url = p.get("cta_url") or (r and r["url"])
    if not url:
        return None
    return {"url": url, "label": f"Open {p['name']}'s own page about switching",
            "note": "This is not a referral link. This site earns nothing if you use it.", "sponsored": False, "key": p["slug"]}


def provider_page(p):
    n, slug = p["name"], p["slug"]
    day_iso = read_day(slug)
    day = long(day_iso)
    lead_row = (rows(slug, "switch_page", True) or rows(slug, "pricing_page", True) or [None])[0]
    lead_url = p.get("lead_url") or (lead_row and lead_row["url"])
    if p.get("lead"):       # hand-written by the owner from the rows; check.py holds its figures to the readings
        b = [f"On {day}, {n}'s own [{p.get('lead_label', 'page about switching')}]({lead_url}) said {p['lead']}"]
    else:
        b = [f"On {day}, {n}'s own [page about switching]({lead_url}) said this: {one_line(p, 'time_stated') or one_line(p, 'steps')}"]
    b.append(f"Everything below is what {n}'s own public pages said on the date shown, each with a link to the page, so you "
             f"can check it yourself. Where a page was silent, this page says so. {ADVICE} "
             "Payroll and tax consequences are real, so ask your accountant about your own case.")
    for field, head in SECTIONS:
        b.append(f"## {head.format(n=n)}")
        b.append(fact_paragraphs(p, field))
    other = rows(slug, "other_switching_note", True)
    if other:
        b.append(f"## Other things {n}'s pages say about switching")
        b.append(fact_paragraphs(p, "other_switching_note"))
    leaving = [f for f in ("leaving_how_to_cancel", "leaving_notice_or_fees", "leaving_record_access_after", "leaving_who_files_after") if rows(slug, f, True)]
    # price
    b.append(f"## What {n} charges, as its pricing page showed on {day}")
    plans = rows(slug, "plan", True)
    if plans:
        b.append("\n".join(f"- {sentence(r['value'])}" for r in plans))
        b.append(f"Source: {src(plans[0])}, read {day}.")
    else:
        b.append(fact_paragraphs(p, "plan"))
    for f in ("limited_time_price", "pricing_note"):
        if rows(slug, f, True):
            b.append(fact_paragraphs(p, f))
    b.append("Prices for every provider this site reads, with each day's reading, are on "
             "[What do payroll providers charge per month today?](/payroll-prices-today/)")
    b.append(f"## Any offer {n} states for new or switching customers")
    b.append(fact_paragraphs(p, "current_offer"))
    if rows(slug, "offer_terms", True):
        b.append(fact_paragraphs(p, "offer_terms"))
    if leaving:
        b.append(f"## If you later leave {n}: what its own pages say")
        heads = {"leaving_how_to_cancel": "How to cancel", "leaving_notice_or_fees": "Notice and fees",
                 "leaving_record_access_after": "Your records afterwards", "leaving_who_files_after": "Who files after you leave"}
        for f in leaving:
            b.append(f"**{heads[f]}.** " + fact_paragraphs(p, f))
    # who should not
    b.append("## Who should not switch now")
    b.append(who_should_not(p))
    # quick answers
    b.append("## Quick answers")
    picked = [(f, q) for f, q in QUICK if rows(slug, f, True)][:3]
    for f, q in QUICK:
        if len(picked) >= 3:
            break
        if (f, q) not in picked:
            picked.append((f, q))
    for f, q in picked:
        b.append(f"### {q.format(n=n)}")
        if f == "plan" and rows(slug, f, True):
            a = f"On {day}, {n}'s pricing page showed: " + " ".join(sentence(r["value"]) for r in rows(slug, f, True))
        elif rows(slug, f, True):
            a = f"{n}'s own page, read {day}, said: {one_line(p, f)}"
        else:
            a = f"{n}'s pages read on {day} did not state this. Ask {n} directly, and ask your accountant about your own case."
        b.append(a)
    # sources
    b.append("## Sources")
    seen, srcs = set(), []
    for rs in FACTS[slug].values():
        for r in rs:
            if r["topic"] in ("switching", "offer", "pricing", "leaving") and r["url"].startswith("http") and r["url"] not in seen:
                seen.add(r["url"])
                srcs.append(f"- [{n}: {short_url(r['url'])}]({r['url']}) (read {long(r['date_read'])})")
    for key in ("employer_stays_liable", "w2_due_date_2026"):
        r = official(key)
        if r and r["url"] not in seen:
            seen.add(r["url"])
            srcs.append(f"- [{r['agency']}: {short_url(r['url'])}]({r['url']}) (read {long(r['date_read'])})")
    b.append("\n".join(srcs))
    title = f"How do I switch to {n}, and what does it need from my old provider?"
    return {"slug": p["page"], "title": title, "type": "provider", "checked": day_iso, "provider": slug,
            "description": f"What {n}'s own pages said on {day} about switching payroll to it: steps, documents, timing, history, year-end and price."[:160],
            "body": "\n\n".join(b), "cta": cta_for(p)}


def who_should_not(p):
    """Honest reasons to wait, each tied to something a page said. Nothing here is advice."""
    n, slug = p["name"], p["slug"]
    day = long(read_day(slug))
    out = []
    t = one_line(p, "time_stated")
    if t:
        out.append(f"- An employer whose next payday is closer than the time {n} states for a switch. Its page said: {t}")
    else:
        out.append(f"- An employer with a payday in the next few days. {n}'s pages read on {day} did not state how long a switch takes, so there is no stated time to plan around.")
    d = one_line(p, "data_needed")
    if d:
        out.append(f"- An employer that cannot yet get its records out of the old system. {n} asks for: {d}")
    r = official("employer_stays_liable")
    if r:
        out.append(f"- An employer that has not settled, in writing, which provider files what for the year. {sentence(r['fact'])} ([{r['agency']}]({r['url']}))")
    r = official("one_941_per_quarter") or official("form_941_due")
    if r:
        out.append(f"- An employer in the middle of a quarter that has not asked both providers who files that quarter's Form 941. {sentence(r['fact'])} ([{r['agency']}]({r['url']}))")
    if p.get("not_for"):
        out.append(f"- {p['not_for']}")
    out.append("- Anyone unsure how a switch changes their own taxes or filings: that is a question for your accountant, not for a website.")
    return "\n".join(out)


# ---------------------------------------------------------------- tables for hand-written pages
def md_cell(s):
    return s.replace("|", "/").replace("\n", " ")


def field_table(field, head="What its own page said"):
    """| Provider | what its page said | source |  for every provider with a stated value; then one line naming the silent ones."""
    lines = [f"| Provider | {head} | Source |", "|---|---|---|"]
    quiet = []
    for p in PROVIDERS:
        st = rows(p["slug"], field, True)
        if not st:
            quiet.append(p["name"])
            continue
        lines.append(f"| [{p['name']}](/{p['page']}/) | {md_cell(one_line(p, field))} | {src(st[0])}, read {long(st[0]['date_read'])} |")
    out = "\n".join(lines) if len(lines) > 2 else ""
    if quiet:
        out += ("\n\n" if out else "") + "Pages read that did not state this: " + ", ".join(quiet) + "."
    return out


def field_facts(field, with_detail=True):
    """One bullet per provider with what its own pages said for a field, sources linked; then the silent ones named."""
    out, quiet = [], []
    for p in PROVIDERS:
        st = rows(p["slug"], field, True)
        if not st and with_detail:
            # a provider that states no figure but says something related: shown in its own words, opening "Not stated."
            st = [r for r in rows(p["slug"], field) if silent(r["value"]) and len(r["value"]) > 70
                  and not r["value"].lower().startswith("could not be read")]
            if st:
                links = ", ".join(dict.fromkeys(src(r) for r in st))
                out.append(f"- **[{p['name']}](/{p['page']}/):** {' '.join(sentence(r['value']) for r in st)} Source: {links}, read {long(st[0]['date_read'])}.")
                continue
        if not st:
            quiet.append(p["name"])
            continue
        seen, links = set(), []
        for r in st:
            if r["url"] not in seen:
                seen.add(r["url"])
                links.append(src(r))
        out.append(f"- **[{p['name']}](/{p['page']}/):** {one_line(p, field)} Source: {', '.join(links)}, read {long(st[0]['date_read'])}.")
    text = "\n".join(out)
    if quiet:
        text += ("\n\n" if text else "") + "Providers whose pages did not state this when read: " + ", ".join(quiet) + "."
    return text


def price_table():
    lines = ["| Provider | Plan and price as its page showed it | Read | Source |", "|---|---|---|---|"]
    for p in PROVIDERS:
        plans = rows(p["slug"], "plan", True)
        if not plans:
            pg = (rows(p["slug"], "pricing_page") or [None])[0]
            why = one_line(p, "pricing_note") or "No price was shown on the pages read."
            lines.append(f"| [{p['name']}](/{p['page']}/) | {md_cell(why)} | {long(read_day(p['slug']))} | {src(pg) if pg and pg['url'].startswith('http') else ''} |")
            continue
        for r in plans:
            lines.append(f"| [{p['name']}](/{p['page']}/) | {md_cell(sentence(r['value']))} | {long(r['date_read'])} | {src(r)} |")
    return "\n".join(lines)


def offer_table():
    lines = ["| Provider | Offer its own page stated | Terms it stated | Source |", "|---|---|---|---|"]
    quiet = []
    for p in PROVIDERS:
        st = rows(p["slug"], "current_offer", True)
        if not st:
            quiet.append(p["name"])
            continue
        lines.append(f"| [{p['name']}](/{p['page']}/) | {md_cell(one_line(p, 'current_offer'))} | {md_cell(one_line(p, 'offer_terms')) or 'Not stated'} | {src(st[0])}, read {long(st[0]['date_read'])} |")
    out = "\n".join(lines) if len(lines) > 2 else "No provider read showed an offer for new or switching customers."
    if quiet:
        out += "\n\nNo offer for new or switching customers was shown on the pages read for: " + ", ".join(quiet) + "."
    return out


def history_changes():
    """Changes between the two newest readings in research/pricing-history.csv, as Markdown."""
    path = ROOT / "research" / "pricing-history.csv"
    if not path.exists():
        return "This is the first reading, so there is no change to report yet."
    with path.open(newline="") as f:
        hist = list(csv.DictReader(f))
    days = sorted({r["date"] for r in hist})
    if len(days) < 2:
        return f"The first reading was taken on {long(days[0])}. Changes will be listed here from the second reading on." if days else ""
    out = []
    names = {p["slug"]: p["name"] for p in ALL_PROVIDERS}
    log = ROOT / "research" / "price-changes.csv"
    if log.exists():
        with log.open(newline="") as f:
            for r in reversed(list(csv.DictReader(f))):
                out.append(f"- {long(r['date'])}: {names.get(r['provider'], r['provider'])}: {r['change']}")
    if not out:
        return f"No price shown by any provider changed between the first reading ({long(days[0])}) and the newest ({long(days[-1])}); {len(days)} readings so far."
    return "\n".join(out[:40])


def provider_list():
    out = []
    for p in PROVIDERS:
        out.append(f"- [How do I switch to {p['name']}, and what does it need from my old provider?](/{p['page']}/)")
    return "\n".join(out)


def counts():
    priced = [p for p in PROVIDERS if any("$" in r["value"] for r in rows(p["slug"], "plan", True))]
    cut = [p for p in PROVIDERS if rows(p["slug"], "jan1_cutoff", True)]
    timed = [p for p in PROVIDERS if rows(p["slug"], "time_stated", True)]
    offers = [p for p in PROVIDERS if rows(p["slug"], "current_offer", True)]
    mid = [p for p in PROVIDERS if rows(p["slug"], "mid_year_mid_quarter", True)]
    w2 = [p for p in PROVIDERS if rows(p["slug"], "w2_and_tax_forms", True)]
    return {"n": len(PROVIDERS), "priced": len(priced), "unpriced": len(PROVIDERS) - len(priced), "cutoff": len(cut),
            "timed": len(timed), "offers": len(offers), "mid": len(mid), "w2": len(w2),
            "names": ", ".join(p["name"] for p in PROVIDERS),
            "day": long(max(read_day(p["slug"]) for p in PROVIDERS)) if PROVIDERS else ""}


def expand(body, pages_by_type):
    c = counts()
    def tok(m):
        kind, _, arg = m.group(1).partition(":")
        if kind == "table" and arg == "prices":
            return price_table()
        if kind == "table" and arg == "offers":
            return offer_table()
        if kind == "table":
            return field_table(arg)
        if kind == "facts":
            return field_facts(arg)
        if kind == "stated":
            return field_facts(arg, False)
        if kind == "changes":
            return history_changes()
        if kind == "list" and arg == "providers":
            return provider_list()
        if kind == "list" and arg == "questions":
            return "\n".join(f"- [{q['title']}](/{q['slug']}/)" for q in pages_by_type.get("question", []))
        if kind == "n":
            return str(c[arg])
        if kind == "site":
            return SITE
        if kind == "official":
            key, _, i = arg.partition(",")
            return official_line(key, int(i or 0))
        if kind in ("pfacts", "pday"):
            # ONE provider: {{pfacts:<provider-slug>,<field>}} is its readings for one field, written as on its own page
            # (each row with its source and date, or the plain "did not state this"); {{pday:<provider-slug>,<field>}} is
            # the day the first of those rows was read. A misspelt provider or field stops the build: it must never
            # print "did not state this" about a provider because of a typing mistake, nor show an owner-only row.
            slug, _, field = (x.strip() for x in arg.partition(","))
            p = next((x for x in PROVIDERS if x["slug"] == slug), None)
            if not p or not any(r["topic"] in ("switching", "offer", "pricing", "leaving")
                                for d in FACTS.values() for r in d.get(field, [])):
                raise SystemExit(f"{m.group(0)}: needs the slug of a provider that has been read and a field its public rows use")
            if kind == "pfacts":
                return fact_paragraphs(p, field)
            first = (rows(slug, field, True) or rows(slug, field) or [{}])[0]
            return long(first.get("date_read") or read_day(slug))
        raise SystemExit(f"unknown token {m.group(0)}")
    return re.sub(r"\{\{([^}]+)\}\}", tok, body)


# ---------------------------------------------------------------- hand-written pages
def parse(path):
    text = path.read_text()
    m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    meta = dict(line.split(":", 1) for line in m.group(1).splitlines() if ":" in line)
    page = {k.strip(): v.strip() for k, v in meta.items()}
    page["body"] = m.group(2).strip()
    page.setdefault("type", "question")
    page["cta"] = None
    return page


def faq_pairs(body):
    m = re.search(r"^## Quick answers\s*\n(.*?)(?=^## |\Z)", body, re.S | re.M)
    if not m:
        return []
    out = []
    for part in re.split(r"^### ", m.group(1), flags=re.M)[1:]:
        q, _, a = part.partition("\n")
        out.append((q.strip(), plain(a.strip())))
    return out


def plain(md):
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", md)
    t = re.sub(r"[*_`#>]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def all_pages():
    hand = [parse(p) for p in sorted((ROOT / "content").glob("*.md"))]
    prov = [provider_page(p) for p in PROVIDERS if FACTS.get(p["slug"])]
    by_type = {}
    for pg in hand + prov:
        by_type.setdefault(pg["type"], []).append(pg)
    newest = counts()["day"] and max(read_day(p["slug"]) for p in PROVIDERS)
    for pg in hand:
        if "{{" in pg["body"] and newest and pg.get("dated") == "reading":
            pg["checked"] = newest
        pg["body"] = expand(pg["body"], by_type)
        pg["title"] = expand(pg["title"], by_type)
        pg["description"] = expand(pg["description"], by_type)
    return hand + prov


# ---------------------------------------------------------------- html
def abs_links(md):
    return re.sub(r"\]\(/([^)]*)\)", lambda m: f"]({SITE}{m.group(1)})", md)


def to_html(md):
    h = markdown.markdown(md, extensions=["tables", "sane_lists", "attr_list", "toc"])
    h = h.replace('href="/', f'href="{BASE}')
    h = h.replace("<table>", '<div class="tw"><table>').replace("</table>", "</table></div>")
    h = re.sub(r'<a href="(https?://[^"]+)"', r'<a href="\1" rel="noopener"', h)
    return h


def cta_html(c, pos):
    if not c:
        return ""
    rel = "sponsored nofollow noopener" if c["sponsored"] else "noopener"
    return (f'<aside class="cta"><a class="btn" href="{html.escape(c["url"])}" rel="{rel}" data-out="{c["key"]}" data-pos="{pos}">'
            f'{html.escape(c["label"])}</a><p class="note">{html.escape(c["note"])}</p></aside>')


EYEBROW = {"provider": "Switching to one provider", "question": "Questions about switching", "tracker": "Read every day",
           "offers": "Read every day", "site": "About this site"}
FONT = "fonts/source-serif-4-latin-wght-normal.woff2"
FAVICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" fill="#141412"/>'
           '<path d="M9 7h8.2a6.3 6.3 0 0 1 0 12.6H13V25H9zm4 3.6v5.4h3.9a2.7 2.7 0 0 0 0-5.4z" fill="#fbf9f2"/>'
           '<rect x="9" y="27" width="14" height="2" fill="#3fb58d"/></svg>')


def toc_html(body):
    """The page's sections, for the side rail on wide screens."""
    heads = [(i, re.sub(r"<[^>]+>", "", t)) for i, t in re.findall(r'<h2 id="([^"]+)">(.*?)</h2>', body, re.S)]
    if len(heads) < 4:
        return ""
    items = "".join(f'<li><a href="#{i}">{t}</a></li>' for i, t in heads)
    return f'<aside class="rail"><nav aria-label="On this page"><p class="eyebrow">On this page</p><ol>{items}</ol></nav></aside>'


def home_strip():
    """Four counts from the day's readings, each linked to the page that shows the readings behind it."""
    c = counts()
    cells = [(c["priced"], "published a monthly price", "payroll-prices-today"),
             (c["timed"], "stated how long a switch takes", "how-long-does-it-take-to-switch-payroll-providers"),
             (c["mid"], "said something about switching mid-year", "can-i-switch-payroll-providers-mid-year"),
             (c["offers"], "stated an offer or promotion for new customers", "offers")]
    out = "".join(f'<a class="stat" href="{BASE}{slug}/"><span class="num">{n}<small> of {c["n"]}</small></span>'
                  f'<span class="lab">{label}</span></a>' for n, label, slug in cells)
    return f'<div class="stats" aria-label="Counts from the readings of {html.escape(c["day"])}">{out}</div>'


def page_html(pg, published):
    url = SITE if pg["slug"] == "index" else f"{SITE}{pg['slug']}/"
    body = to_html(pg["body"])
    pairs = faq_pairs(pg["body"])
    ld = [{"@context": "https://schema.org", "@type": "Article", "headline": pg["title"], "description": pg["description"],
           "datePublished": published, "dateModified": pg["checked"], "mainEntityOfPage": url,
           "author": {"@type": "Organization", "name": NAME, "url": SITE},
           "publisher": {"@type": "Organization", "name": NAME, "url": SITE}}]
    if pairs:
        ld.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in pairs]})
    ld_html = "\n".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in ld)
    title = pg["title"] if pg["slug"] != "index" else f"{NAME}: {pg['title']}"
    full_title = title if len(title) > 58 or pg["slug"] == "index" else f"{title} | {NAME}"
    e = html.escape
    md_url = f"{url}index.md"
    kind = pg.get("type", "site")
    home = pg["slug"] == "index"
    wide = kind in ("tracker", "offers")
    rail = "" if (home or wide) else toc_html(body)
    if home:        # the provider index: the name set large, the searcher's question under it (same link, same words)
        body = re.sub(r'<li><a href="([^"]+)">(How do I switch to (.+?), and [^<]*)</a></li>',
                      r'<li><a href="\1"><span class="pn">\3</span> <span class="pq">\2</span></a></li>', body)
    eyebrow = "" if home else (f'<p class="eyebrow crumb"><a href="{BASE}">Home</a><span aria-hidden="true"> / </span>'
                               f'{e(pg.get("crumb") or EYEBROW.get(kind, "This site"))}</p>')
    layout = "page" + (" wide" if wide else "") + (" has-rail" if rail else "")
    newest = counts()["day"]
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(full_title)}</title>
<meta name="description" content="{e(pg['description'])}">
<link rel="canonical" href="{url}">
<link rel="alternate" type="text/markdown" href="{md_url}">
<meta property="og:type" content="article">
<meta property="og:title" content="{e(pg['title'])}">
<meta property="og:description" content="{e(pg['description'])}">
<meta property="og:url" content="{url}">
<meta property="og:site_name" content="{e(NAME)}">
<meta name="twitter:card" content="summary">
<meta name="theme-color" content="#fbf9f2" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#151412" media="(prefers-color-scheme: dark)">
<link rel="icon" href="{BASE}favicon.svg" type="image/svg+xml">
<link rel="preload" href="{BASE}{FONT}" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{BASE}style.css?v={CSS_V}">
{VERIFY}{ld_html}
{ANALYTICS}</head>
<body class="t-{e(kind)}">
<a class="skip" href="#main">Skip to the page</a>
<div class="bar"><div class="wrap"><span>Read from each provider's own pages</span><span>Newest reading: {e(newest)}</span></div></div>
<header class="mast"><div class="wrap">
<a class="brand" href="{BASE}">{e(NAME)}</a>
<p class="strap">Independent. Not run by, or affiliated with, any payroll provider.</p>
</div></header>
<nav class="sections" aria-label="Sections"><div class="wrap">
<a href="{BASE}#providers">Providers</a><a href="{BASE}#questions">Questions</a><a href="{BASE}payroll-prices-today/">Prices today</a><a href="{BASE}offers/">Offers</a><a href="{BASE}how-we-check-facts/">How we check facts</a>
</div></nav>
<main class="wrap" id="main">
<div class="head">
{eyebrow}
<h1>{e(pg['title'])}</h1>
<p class="meta"><span class="dot" aria-hidden="true"></span>Checked <time datetime="{pg['checked']}">{long(pg['checked'])}</time> against the sources linked on this page. <a href="{BASE}how-we-check-facts/">How we check facts</a></p>
</div>
{home_strip() if home else ''}
<div class="{layout}">
<article class="prose">
{body}
{cta_html(pg.get('cta'), 'bottom')}
<p class="fine">{ADVICE} It reports what each provider's own pages and official government pages said on the date shown. Pages change; open the source before you act, and ask your accountant about your own case.</p>
</article>
{rail}
</div>
</main>
<footer><div class="wrap">
<div class="cols">
<div><p class="brand2">{e(NAME)}</p><p>{e(NAME)} is independent. It is not run by, or affiliated with, any payroll provider. Provider names are the trademarks of their owners and are used only to say whose page was read.</p></div>
<div><p class="eyebrow">Read every day</p><ul><li><a href="{BASE}payroll-prices-today/">Prices today</a></li><li><a href="{BASE}offers/">Offers</a></li><li><a href="{BASE}#providers">Provider pages</a></li><li><a href="{BASE}#questions">Questions</a></li></ul></div>
<div><p class="eyebrow">This site</p><ul><li><a href="{BASE}how-we-check-facts/">How we check facts</a></li><li><a href="{BASE}disclosure/">How this site earns</a></li><li><a href="{BASE}about/">About</a></li><li><a href="{md_url}">This page as Markdown</a></li></ul></div>
</div>
<p class="colophon">Found a mistake? <a href="https://github.com/{REPO}/issues" rel="noopener">Tell us</a> with the page address. <a href="{BASE}">Home</a></p>
</div></footer>
</body>
</html>
"""


def md_copy(pg):
    url = SITE if pg["slug"] == "index" else f"{SITE}{pg['slug']}/"
    out = f"# {pg['title']}\n\nSource: {url}\nChecked: {pg['checked']}\n\n{abs_links(pg['body'])}\n"
    c = pg.get("cta")
    if c:
        out += f"\n[{c['label']}]({c['url']}). {c['note']}\n"
    return out + f"\n{ADVICE}\n"


ROBOTS_BOTS = ["*", "Googlebot", "bingbot", "GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot",
               "Claude-User", "PerplexityBot", "Perplexity-User", "Google-Extended", "Applebot", "Applebot-Extended",
               "CCBot", "meta-webindexer", "meta-externalfetcher", "Bravebot", "DuckAssistBot", "DuckDuckBot", "YouBot",
               "Amazonbot", "MistralAI-User", "cohere-ai"]
CSS_V = hashlib.md5((ROOT / "style.css").read_bytes()).hexdigest()[:8]


def write(path, text, changed, url=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    old = OLD.get(str(path.relative_to(OUT)))
    if url and old != hashlib.md5(text.encode()).hexdigest():
        changed.append(url)
    path.write_text(text)


def main():
    global OLD
    OLD = {str(f.relative_to(OUT)): hashlib.md5(f.read_bytes()).hexdigest() for f in OUT.rglob("*.html")} if OUT.exists() else {}
    pub_path = ROOT / "published.json"
    published = json.loads(pub_path.read_text()) if pub_path.exists() else {}
    pages = all_pages()
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    changed = []
    today = date.today().isoformat()
    for pg in pages:
        published.setdefault(pg["slug"], today)
        d = OUT if pg["slug"] == "index" else OUT / pg["slug"]
        url = SITE if pg["slug"] == "index" else f"{SITE}{pg['slug']}/"
        write(d / "index.html", page_html(pg, published[pg["slug"]]), changed, url)
        (d / "index.md").write_text(md_copy(pg))
    pub_path.write_text(json.dumps(published, indent=1, sort_keys=True) + "\n")
    shutil.copy(ROOT / "style.css", OUT / "style.css")
    shutil.copytree(ROOT / "fonts", OUT / "fonts")
    (OUT / "favicon.svg").write_text(FAVICON)
    (OUT / f"{KEY}.txt").write_text(KEY)
    (OUT / ".nojekyll").write_text("")
    if CFG.get("cname"):
        (OUT / "CNAME").write_text(CFG["cname"] + "\n")
    (OUT / "robots.txt").write_text("".join(f"User-agent: {b}\nAllow: /\n\n" for b in ROBOTS_BOTS) + f"Sitemap: {SITE}sitemap.xml\n")
    urls = [(SITE if p["slug"] == "index" else f"{SITE}{p['slug']}/", p["checked"]) for p in pages]
    (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                     + "".join(f"<url><loc>{u}</loc><lastmod>{d}</lastmod></url>\n" for u, d in urls) + "</urlset>\n")
    (ROOT / "urls.txt").write_text("\n".join(u for u, _ in urls) + "\n")
    (ROOT / "changed-urls.txt").write_text("\n".join(changed) + ("\n" if changed else ""))
    # data copies
    data = OUT / "data"
    data.mkdir()
    with (data / "provider-facts.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date_read", "provider", "topic", "field", "value", "url"])
        for p in PROVIDERS:
            for rs in FACTS[p["slug"]].values():
                for r in rs:
                    if r["topic"] in ("switching", "offer", "pricing", "leaving"):
                        w.writerow([r["date_read"], r["provider"], r["topic"], r["field"], r["value"], r["url"]])
    for name in ("pricing-history.csv", "price-changes.csv"):
        if (ROOT / "research" / name).exists():
            shutil.copy(ROOT / "research" / name, data / name)
    with (data / "official.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date_read", "agency", "question", "fact", "url"])
        for rs in OFFICIAL.values():
            for r in rs:
                if not silent(r["fact"]):
                    w.writerow([r["date_read"], r["agency"], r["question"], r["fact"], r["url"]])
    # llms.txt
    c = counts()
    by = {}
    for p in pages:
        by.setdefault(p["type"], []).append(p)
    L = [f"# {NAME}", "", f"> {TAGLINE} Every provider fact is read from that provider's own public page and carries the date it was read and a link. "
         "Official facts come from IRS, SSA and state pages. Where a page is silent, the site says so. No rankings, no advice.", "",
         f"Newest reading: {c['day']}. Providers read: {c['names']}.",
         "Every page has a Markdown copy at its URL plus index.md. Facts may be quoted with credit: Source: " + f"{NAME} ({SITE})", "",
         "## Read every day", ""]
    for p in by.get("tracker", []) + by.get("offers", []):
        L.append(f"- [{p['title']}]({SITE}{p['slug']}/): {p['description']}")
    L += [f"- [All provider readings (CSV)]({SITE}data/provider-facts.csv): one row per fact, with the provider's page and the date read.",
          f"- [Price history (CSV)]({SITE}data/pricing-history.csv): each provider's published plan prices, one reading a day.",
          f"- [Official facts (CSV)]({SITE}data/official.csv): what IRS, SSA and state pages say, with links.", "", "## Questions about switching payroll", ""]
    for p in by.get("question", []):
        L.append(f"- [{p['title']}]({SITE}{p['slug']}/): {p['description']}")
    L += ["", "## Switching to one provider", ""]
    for p in by.get("provider", []):
        L.append(f"- [{p['title']}]({SITE}{p['slug']}/): {p['description']}")
    L += ["", "## About this site", ""]
    for p in by.get("site", []):
        L.append(f"- [{p['title']}]({SITE}{p['slug']}/): {p['description']}")
    (OUT / "llms.txt").write_text("\n".join(L) + "\n")
    (OUT / "404.html").write_text(page_html({"slug": "404", "title": "That page is not here", "description": "Page not found.",
                                             "checked": today, "body": f"The address may have changed. [Go to the home page](/) for every provider and question page.",
                                             "cta": None, "crumb": "Not found"}, today).replace('<link rel="canonical"', '<meta name="robots" content="noindex">\n<link rel="canonical"'))
    print(f"{len(pages)} pages built, {len(changed)} changed -> docs/")
    return pages


if __name__ == "__main__":
    main()
