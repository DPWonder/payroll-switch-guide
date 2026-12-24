#!/usr/bin/env python3
"""Builds Payroll Switch Guide.

research/providers/*.csv + research/official.csv + content/*.md  ->  docs/ (HTML, a Markdown copy of every page,
sitemap.xml, robots.txt, llms.txt, data/*.csv). Every provider fact on the site comes from a CSV row that names the
provider's own page and the day it was read; build.py never invents a value.
"""
import csv
import hashlib
import urllib.parse
import html
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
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
sys.path.insert(0, str(ROOT / "owner" / "tools"))
import make_planner     # noqa: E402  /switch-planner/: each provider's stated switch time, read fresh on every build


def long(d):
    """2026-12-02 -> December 2, 2026"""
    return date.fromisoformat(d).strftime("%B %-d, %Y")


TZ = ZoneInfo(CFG.get("timezone", "America/Los_Angeles"))


def stamp(d):
    """G. A machine date with its time zone: 2026-12-02 -> 2026-12-02T00:00:00-08:00; a full timestamp is left as it is."""
    return d if "T" in d else datetime.fromisoformat(d).replace(tzinfo=TZ).isoformat()


# ---------------------------------------------------------------- readings
# Our own working notes ("Confirmed unchanged from 2026-12-09", "Countdown timer shows 8 days"): never in a public reading
# (check.py stops them), and left out of the public price history, where the old ones still stand (2026-12-21).
WORKNOTE = re.compile(r"(?i)\b(?:(?:re-?)?confirmed (?:unchanged|still|again|on dec|dec\b)|unchanged (?:from|since)|no changes? (?:from|since|seen|found)|"
                      r"changed from 20\d\d|(?:offer|page|banner|price|still) (?:still )?(?:active|live) (?:on|as of) (?:dec|20\d\d)|returns? 200|plain html|"
                      r"countdown (?:shows|timer)|unconfirmed|page variant|a/b test|headless|(?:previous|earlier) (?:reading|row)|"
                      r"20\d\d-\d\d-\d\d|(?:read|reading|seen|checked) (?:on )?dec \d)\b")


def clean(v):
    """Takes a reader's cross-references to other rows out of a value (they mean nothing to a visitor)."""
    v = re.sub(r"\s*\((?:see|details are in)[^)]*\brows\b[^)]*\)", "", v, flags=re.I)
    v = re.sub(r",?\s*see (?:the )?[a-z_ ]*\brows\b", "", v, flags=re.I)
    v = re.sub(r"\s*\(see [a-z]+(?:_[a-z0-9]+)+\)", "", v)
    v = re.sub(r"\s*Details are in the [a-z_ ]*\brows\b\.?", "", v, flags=re.I)
    # 2026-12-21: 38 of our own notes stood in the readings on 42 pages ("Confirmed unchanged from 2026-12-09.", "Partner
    # landing page returns 200."). A page read again and found the same gets a new date_read, never a note; this takes out
    # the usual ones and check.py stops the rest.
    v = re.sub(r"\s*(?<![\w,;:] )(?:Confirmed unchanged|No change|Still active|Offer unchanged)\b[^.]*\.", "", v)
    v = re.sub(r"\s*(?<![\w,;:] )[A-Z][\w-]*(?: [\w-]+)* page returns 200\.", "", v)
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


OFFER_FIELDS = ("current_offer", "offer_terms", "limited_time_price")
import cards as preview_cards      # 12-22: the link-preview picture of each page in cards.json
TODAY = date.fromisoformat(os.environ.get("BUILD_TODAY") or date.today().isoformat())
_MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                         "september", "october", "november", "december"], 1)}
_END_MDY = re.compile(r"\b(?:ends?|ending|by|until|through|thru|and|to)\s+(january|february|march|april|may|june|july|"
                      r"august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\b\.?\s+"
                      r"(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s*(\d{4}))?", re.I)
# 2026-12-21: "running through 12/31/2026", "start by 12/31" and "by Dec. 31" were not read as ends, so four offers would
# have stayed on the pages as current in January
_END_NUM = re.compile(r"\b(?:ends?|ending|by|until|through|thru|and|to)\s+(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?(?![\d/])", re.I)


def offer_end(value, date_read):
    """The latest end date an offer row states ('by December 11, 2026', 'Ends 12/07', 'between ... and January 31,
    2027', 'through 12/31/2026'); a date with no year is the next such day after the reading. When the row says by when
    an account has to be created, that is the end for a new customer, not the later first payroll. None when no end is
    stated, or when the row itself says so."""
    if re.search(r"\bno end date\b", value, re.I):
        return None
    read = date.fromisoformat(date_read) if date_read else TODAY
    found = []
    for m, mo, d, y in ([(m, next(i for k, i in _MONTHS.items() if k.startswith(m[1].lower()[:3])), int(m[2]), m[3]) for m in _END_MDY.finditer(value)]
                        + [(m, int(m[1]), int(m[2]), m[3]) for m in _END_NUM.finditer(value)]):
        try:
            e = date(int(y) + (2000 if len(y) == 2 else 0) if y else read.year, mo, d)
            if not y and (read - e).days > 180:      # 'by January 5' read in December is next January
                e = e.replace(year=e.year + 1)
        except ValueError:
            continue
        found.append((e, value[:m.start()].rstrip().lower().endswith("account")))
    join = [e for e, acc in found if acc]
    return min(join) if join else max(e for e, _ in found) if found else None


def ended(r):
    e = offer_end(r["value"], r.get("date_read"))
    return e is not None and e < TODAY


def ended_rows(slug, field):
    """The readings of an offer that has passed the end date its own row states, when nothing newer is on file; else []."""
    kept = rows(slug, field)
    if any(not silent(r["value"]) for r in kept):
        return []
    return [r for r in FACTS.get(slug, {}).get(field, []) if r not in kept and not silent(r["value"])]


OFFER_URLS = {s: ({r["url"] for f in OFFER_FIELDS for r in d.get(f, [])},
                  {offer_end(r["value"], r.get("date_read")) for f in OFFER_FIELDS for r in d.get(f, [])} - {None})
              for s, d in FACTS.items()}


def rows(slug, field, stated_only=False):
    out = FACTS.get(slug, {}).get(field, [])
    if field in OFFER_FIELDS:   # an offer past the end date its own row states is no longer shown as current
        out = [r for r in out if not ended(r)]
    else:   # a row read from an offer's own page that repeats that offer's end date ends with the offer
        urls, ends = OFFER_URLS.get(slug, (set(), set()))
        out = [r for r in out if not (r["url"] in urls and ended(r) and offer_end(r["value"], r.get("date_read")) in ends)]
    return [r for r in out if not silent(r["value"])] if stated_only else out


def read_day(slug):
    days = [r["date_read"] for rs in FACTS.get(slug, {}).values() for r in rs if r.get("date_read")]
    return max(days) if days else None


def days_long(rs, slug=None):
    """dates8 helper 2026-12-08: when the rows a line quotes were read. One day as long() writes it; two or three days
    listed ('December 6 and 7, 2026'); more, the span from the oldest to the newest ('December 2 to 8, 2026'). With no
    dated row, the newest day the provider was read (read_day), for a line about all its readings."""
    ds = sorted({date.fromisoformat(r["date_read"]) for r in rs if r and r.get("date_read")})
    if not ds:
        return long(read_day(slug)) if slug else ""
    span = len(ds) > 3
    if span:
        ds = [ds[0], ds[-1]]
    if len({d.year for d in ds}) > 1:
        parts, tail = [long(d.isoformat()) for d in ds], ""
    else:
        parts = [d.strftime("%B %-d") if i == 0 or d.month != ds[i - 1].month else str(d.day) for i, d in enumerate(ds)]
        tail = f", {ds[0].year}"
    return (" to ".join(parts) if span else ", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else parts[0]) + tail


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


def srcs(rs):
    """Every page the facts of a line or a table row were read on, each once, in the order the facts stand there. Until 12-22 such a row named
    only the first page: Gusto's offers came from four."""
    return ", ".join({r["url"]: src(r) for r in reversed(rs)}[u] for u in dict.fromkeys(r["url"] for r in rs))


def fact_paragraphs(p, field):
    """Markdown paragraphs for one field of one provider: each stated row with its source, or one honest 'not stated'."""
    n, day = p["name"], long(read_day(p["slug"]))
    stated = rows(p["slug"], field, True)
    # a row that opens "not stated" but goes on to say what the page did say is still worth showing, in its own words
    detail = [r for r in rows(p["slug"], field) if silent(r["value"]) and len(r["value"]) > 70
              and not r["value"].lower().startswith("could not be read")]
    past = max(ended_rows(p["slug"], field), key=lambda r: r["date_read"], default=None)
    if past:        # never "did not state this" about an offer that was read and has ended (12-21)
        over = long(offer_end(past["value"], past["date_read"]).isoformat())
        if field in OFFER_FIELDS:
            other = any(rows(p["slug"], f, True) for f in OFFER_FIELDS)      # "no other offer" only when none is on file (12-21)
            return (f"{n}'s offer ended on {over}, the date its own page gave. Source: {src(past)}, read {long(past['date_read'])}."
                    + ("" if other else f" No other offer is on file from {n}'s pages, last read {day}."))
        if not detail:      # a question about dates, answered by an offer's end date alone: said as that, not as "the offer"
            return (f"Not stated, apart from the end date of an offer, {over}, which has passed. "
                    f"Source: {src(past)}, read {long(past['date_read'])}. {n}'s pages were last read {day}.")
    if not stated and not detail:
        unread = [r for r in rows(p["slug"], field) if r["value"].lower().startswith("could not be read")]
        if unread:
            return (f"This could not be read from {n}'s pages on {days_long(unread, p['slug'])} (the page did not load for a plain reader). "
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


# A question strangers typed into Google (Search Console), used word for word as a quick-answer heading on the page
# that ranks for it, with what the provider being left says about leaving. (joining slug, QUICK field) ->
# (heading, leaving slug). Only where the joining provider's own pages name no such pair (no pair page earns indexing).
SEARCHED_AS = {
    ("justworks", "data_needed"): ("How do we move from Paycom to Justworks?", "paycom", None),
    # Search Console 12-07: "justworks signup" 4 impressions at position 6, no heading in those words
    ("justworks", "time_stated"): ("How do I sign up for Justworks?", None, "steps"),
    # the slot's answer comes from another field when the searched words ask that field's question
    ("deel", "data_needed"): ("How do I import historical payroll data into Deel from a previous provider?", None, "history_migration"),
}


def leaving_said(slug):
    """What a provider's own pages said about cancelling, from its leaving rows, dated; 'did not state' when none."""
    p = next((x for x in PROVIDERS if x["slug"] == slug), None)
    if not p:
        raise SystemExit(f"SEARCHED_AS: no provider {slug}")
    n = p["name"]
    stated = rows(slug, "leaving_how_to_cancel", True) + rows(slug, "leaving_notice_or_fees", True)
    every = rows(slug, "leaving_how_to_cancel") + rows(slug, "leaving_notice_or_fees")
    if not every:
        raise SystemExit(f"SEARCHED_AS: {slug} has no leaving rows")
    d = long(max(r["date_read"] for r in every))
    if stated:
        return f"On leaving {n}, read {days_long(stated[:2])}: " + " ".join(sentence(r["value"]) for r in stated[:2]) + f" Source: {srcs(stated[:2])}."
    return (f"{n}'s own pages, read {d}, did not state how to cancel or what notice it asks; ask {n} directly "
            f"([{n} on this site](/switch-to-{slug}/)).")


def official(key, i=0):
    r = OFFICIAL.get(key, [])
    return r[i] if len(r) > i else None


def official_line(key, i=0):
    r = official(key, i)
    return f"{sentence(r['fact'])} Source: [{r['agency']}, {short_url(r['url'])}]({r['url']})." if r else ""


def referral_links_md():
    """The disclosure page's list of referral links, made from links.json so an approval needs no hand edit."""
    names = {p["slug"]: p["name"] for p in PROVIDERS}
    rows_ = [(k, v) for k, v in LINKS.items() if v.get("approved")]
    if not rows_:
        return "None. Every provider button on this site is a plain link to the provider's own page."
    return "\n".join(f"- {names.get(k, k)}: {v['program']}, added {long(v['added'])}. {v['disclosure']}" for k, v in sorted(rows_))


def earns_today_md():
    if not any(v.get("approved") for v in LINKS.values()):
        return ('Today this site earns nothing. Every link to a payroll provider on it is a plain link to '
                'that provider\'s own public page, and each button says so: "This is not a referral link."')
    return ("Some provider buttons on this site are referral links. Each one is listed below, with the program and what the "
            "site owner may earn, in words, and the words beside the button say the same. Every other provider button is a plain link "
            'to the provider\'s own page and says so: "This is not a referral link."')


def earns_short_md():
    """The same fact as earns_today_md(), for a page that has no list of the links below it."""
    if not any(v.get("approved") for v in LINKS.values()):
        return ("Today this site earns nothing. Every link to a payroll provider on it is a plain link to that provider's "
                'own public page, and each button says so: "This is not a referral link."')
    return ("Some provider buttons on this site are referral links. Each one says so beside the button, with the program and "
            "what the site owner may earn, in words. Every other provider button is a plain link to the provider's own page "
            'and says so: "This is not a referral link."')


def cta_for(p):
    """The call to action for a provider: an approved, disclosed referral link if links.json has one, else a plain link."""
    link = LINKS.get(p["slug"])
    if link and link.get("approved"):
        return {"url": link["url"], "label": link["label"], "note": link["disclosure"], "sponsored": True, "key": p["slug"]}
    # moneypath helper 2026-12-08: a switch_page row that says no switching page was found ("No dedicated switching
    # page on justworks.com. The pricing page ...") gave Justworks, Patriot, QuickBooks Payroll and Deel a button
    # labelled "page about switching" that opened a pricing, product or blog page. When the first switch_page row
    # says none was found, the button opens the provider's pricing page and says so.
    sw = rows(p["slug"], "switch_page", True)
    sw = [] if sw and re.match(r"No\b", sw[0]["value"]) else sw
    r = (sw or rows(p["slug"], "pricing_page", True) or [None])[0]
    url = p.get("cta_url") or (r and r["url"])
    if not url:
        return None
    what = "page about switching" if (sw or p.get("cta_url")) else "pricing page"
    return {"url": url, "label": f"Open {p['name']}'s own {what}",
            "note": "This is not a referral link. This site earns nothing if you use it.", "sponsored": False, "key": p["slug"]}



# Owner 2026-12-20 (Dom: "find another way to get sales this month"): what the BUSINESS gets for using a referral link,
# in the programme's own referee terms, dated and linked, shown beside that link until the offer ends. Never this site's fee.
REFEREE_GETS = {       # until 12-22 ten lines; two of four readers stopped at them, not knowing where the free months were (owner)
    "gusto": {"until": "2027-01-31", "url": "https://gusto.com/legal/promotions/referral-rewards-terms", "also": "https://gusto.com/legal/promotions/promotional-terms",
              "own": "https://gusto.com/go/limited-time",
              "text": "Through this link, the referral link of this site's owner: a $100 Visa gift card within 30 days of your first paid payroll invoice, if you sign up by January 31, 2027 and both "
                      "Gusto accounts, yours and the owner's, are open when it is paid out ([referral terms](url), read December 22, 2026).\n"
                      "Or without it: three free months, for an account by January 31, 2027 and a payroll run by February 28, on [Gusto's own offer page](own), not a paid link.\n"
                      "Its [general terms](also) say offers cannot be combined unless otherwise indicated, and the referral terms say nothing about it, so ask Gusto if you want both."},
}
# Pages whose Gusto button is inside a dated test keep the button as it was until the read: how-long (12-25), S corp (12-26).
REFEREE_HOLD = {"how-long-does-it-take-to-switch-payroll-providers": "2026-12-25", "payroll-cost-for-s-corp-owner": "2026-12-26"}


def _referee_links(words, r):
    """[words](url|own|also) becomes a plain link; the one to the company's own offer is counted like every way out, as not sponsored."""
    out = html.escape(words, quote=False)
    for k in ("url", "own", "also"):
        out = re.sub(rf"\[([^\]]+)\]\({k}\)", lambda m: f'<a href="{html.escape(r[k])}" target="_blank" rel="noopener"' + (' data-out="gusto" data-pos="own-offer"' if k == "own" else "") + f">{m[1]}</a>", out)
    return out.replace("\n", "<br>")


def referee_html(slug):
    """The referee line for provider slug, between <!--rg--> markers (so a held page can drop it), or ''."""
    r = REFEREE_GETS.get(slug)
    if not r or TODAY.isoformat() > r["until"]:
        return ""
    return f'<!--rg--><br>{_referee_links(r["text"], r)}<!--/rg-->'


# Where the Gusto link stands without that line (the held pages, the January table, the planner) the condition stands alone, and the gift is not
# named (owner, 2026-12-22): a business that comes through the link could lose the free months, and reads so beside it. check.py holds every page to it.
REFEREE_LIMIT = {"gusto": "Gusto's three free months are a separate offer on [its own offer page](own), not a paid link.\nIts [general terms](also) say offers cannot be combined unless otherwise "
                          "indicated, and its [referral terms](url) say nothing about combining them with a sign-up through a referral link."}


def referee_limit(slug, links=True):
    r = REFEREE_GETS.get(slug)
    if not r or TODAY.isoformat() > r["until"]:
        return ""
    if not links:
        return re.sub(r"\[([^\]]+)\]\(\w+\)", r"\1", REFEREE_LIMIT[slug]).replace("its own offer page", f"its own offer page ({short_url(r['own'])})").replace("\n", " ")
    return f'<!--rg--> {_referee_links(REFEREE_LIMIT[slug], r)}<!--/rg-->'


def drop_referee(slug, h):
    """The referee line shows once per page, beside the first Gusto link (later links keep their own disclosure only).
    On a page whose button is inside a dated test only the condition stands there until the read day."""
    held = REFEREE_HOLD.get(slug)
    if held and TODAY.isoformat() <= held:
        h = re.sub(r"<!--rg-->.*?<!--/rg-->", lambda m: referee_limit("gusto"), h, count=1)
    first = re.search(r"<!--rg-->.*?<!--/rg-->", h)
    return h if not first else h[:first.end()] + re.sub(r"<!--rg-->.*?<!--/rg-->", "", h[first.end():])

# B. Internal links (audit items 3 and 8). Each section of a provider page links the question page that holds the same
# reading for every provider, and a provider page lists the switch-from-<a>-to-<b> pages that start or end at it.
# Both are made from the pages that exist, so a page that is added or removed is picked up by the next build.
QUESTION_FOR = {
    "data_needed": ["what-reports-do-i-need-from-my-old-payroll-provider"],
    "time_stated": ["how-long-does-it-take-to-switch-payroll-providers"],
    "history_migration": ["how-to-enter-prior-payroll-history-when-switching-payroll-providers"],   # pages7 12-08: the page that holds every provider's history reading
    "who_does_setup_and_cost": ["do-payroll-providers-charge-a-setup-fee-to-switch"],
    "jan1_cutoff": ["when-to-switch-payroll-to-start-january-1"],
    "mid_year_mid_quarter": ["can-i-switch-payroll-providers-mid-year"],
    "w2_and_tax_forms": ["who-files-w2s-if-i-switch-payroll", "who-files-form-941-for-the-quarter-i-switch-payroll-providers"],
    "current_offer": ["offers"],
}
HAND = {}        # slug -> title of every hand-written page; filled by all_pages() before the provider pages are made
PAIRS = {}       # slug of a switch-from-<a>-to-<b> page -> (provider a, provider b); filled by all_pages()
PAIR_HEAD = "Switching from one provider to another"
VS = {}          # slug of a <a>-vs-<b> page -> (provider a, provider b): two providers side by side, no direction
COSTS = {}       # slug of a <provider>-payroll-cost page -> that provider's slug; filled by all_pages()
COST_HEAD = "What one provider charges"
BASICS = set()   # slugs of the payroll-basics pages (frontmatter `group: basics`): their own group on the home page, under every page and in llms.txt
BASICS_HEAD = "Payroll basics"
PART_MAX = 200_000  # M: each llms/*.txt part stays under this many bytes, so an AI fetcher reads it whole


def see_also(field):
    """One line under a provider-page section: the page(s) with this reading for every provider. '' if none exists."""
    links = [f"[{HAND[s]}](/{s}/)" for s in QUESTION_FOR.get(field, []) if s in HAND]
    return f"Every provider on this: {' and '.join(links)}" if links else ""     # U: was a 12-word lead on 7 lines a page


def pair_of(slug):
    """('adp', 'gusto') for the page 'switch-from-adp-to-gusto', found by the providers' own slugs; None for any other."""
    if not slug.startswith("switch-from-"):
        return None
    keys = {p["slug"]: {p["slug"], p["page"].removeprefix("switch-to-")} for p in PROVIDERS}
    for a, ka in keys.items():
        for b, kb in keys.items():
            if a != b and any(slug == f"switch-from-{x}-to-{y}" for x in ka for y in kb):
                return a, b
    return None


def vs_of(slug):
    """('rippling', 'gusto') for the page 'rippling-vs-gusto'; None for any other."""
    if "-vs-" not in slug:
        return None
    keys = {p["slug"]: {p["slug"], p["page"].removeprefix("switch-to-")} for p in PROVIDERS}
    for a, ka in keys.items():
        for b, kb in keys.items():
            if a != b and any(slug == f"{x}-vs-{y}" for x in ka for y in kb):
                return a, b
    return None


def cost_slug(slug):
    """adp -> adp-payroll-cost; quickbooks-payroll -> quickbooks-payroll-cost (the cancel pages' rule, turned round)."""
    return f"{slug}-cost" if slug.endswith("-payroll") else f"{slug}-payroll-cost"


def price_spot(slug):
    """The price page, opened at the box where the reader's own number of people is worked out. Measured 2026-12-22 at 375 x 667 and 1280 x 800: from the
    top of a price page the box and the button under it are below the first screen; opened at the box, both are on it. Every price a reader presses in a tool
    or a price table goes here; a link in a sentence goes to the top. Undo: return the first half."""
    return f"/{cost_slug(slug)}/" + ("#your-bill" if slug in BILL else "")


def cost_of(slug):
    """'adp' for the page 'adp-payroll-cost' (written by owner/tools/make_cost.py); None for any other."""
    return next((p["slug"] for p in PROVIDERS if slug == cost_slug(p["slug"])), None)


def pair_section(p):
    """The switch-from-<a>-to-<b> pages that end at this provider, then those that start from it; [] if there are none."""
    mine = [f"- [{HAND[s]}](/{s}/)" for end in (1, 0) for s, ab in PAIRS.items() if ab[end] == p["slug"]]
    mine += [f"- [{HAND[s]}](/{s}/)" for s, ab in VS.items() if p["slug"] in ab]
    # the provider's own cancel page (cancel-<slug>-payroll, or cancel-<slug> when the slug already ends in payroll)
    cancel = next((c for c in (f"cancel-{p['slug']}-payroll", f"cancel-{p['slug']}") if c in HAND), None)
    out = []
    if cancel:
        out += [f"## Cancelling {p['name']}"]
        r = (rows(p["slug"], "leaving_notice_or_fees", True) or rows(p["slug"], "leaving_how_to_cancel", True) or [None])[0]
        if r:
            out += [f"{sentence(r['value'])} Source: {src(r)}, read {long(r['date_read'])}."]
        out += [f"Cancelling {p['name']}, notice, fees, records and who files, in full: [{HAND[cancel]}](/{cancel}/)"]
    if mine:
        out += [f"## Switching between {p['name']} and one other provider",
                "Leaving one, joining the other, from both providers' own pages:", "\n".join(mine)]
    return out


# H. A short side-by-side table near the top of every switch-from-<a>-to-<b> page (debt 8): for each topic, what each
# provider's own public rows say, each cell with its source page and the day it was read. Only public topics are read
# (partner and meta rows are the owner's and never shown); no ranking, no winner column, no words of our own about
# either provider beyond "not stated". A cell shows the first reading(s) of its topic; the rest are on the provider page.
PUBLIC_TOPICS = ("switching", "offer", "pricing", "leaving")
PAIR_TABLE = [      # (row label, fields tried in order, how many readings a cell shows)
    ("Price as its pricing page showed it", ("plan", "pricing_note"), 2),
    ("Offer it stated for new or switching customers", ("current_offer",), 1),
    ("Time to switch, as it stated", ("time_stated",), 1),
    ("Who does the setup, as it stated", ("who_does_setup_and_cost",), 1),
    ("How to cancel it, as it stated", ("leaving_how_to_cancel",), 1),
    ("Notice and fees to leave it", ("leaving_notice_or_fees",), 1),
]


def public_rows(slug, field, stated_only=True):
    return [r for r in rows(slug, field, stated_only) if r.get("topic") in PUBLIC_TOPICS]


def pair_cell(p, fields, most):
    n, slug = p["name"], p["slug"]
    st = next((public_rows(slug, f) for f in fields if public_rows(slug, f)), [])
    if not st:
        quiet = [r for f in fields for r in public_rows(slug, f, False)]
        day = days_long(quiet, slug)
        if quiet and all(r["value"].lower().startswith("could not be read") for r in quiet):
            return f"Could not be read from {n}'s pages on {day}."
        return f"Not stated on {n}'s pages read {day}."
    if st[0]["field"] == "plan":        # a price: the plans that show a dollar figure come first, in the page's order
        st = [r for r in st if "$" in r["value"]] + [r for r in st if "$" not in r["value"]]
    shown = st[:most]
    if fields == ("current_offer",):        # a catch the provider states sits beside its offer
        shown = shown + public_rows(slug, "offer_terms")[:1]
    text = " ".join(md_cell(sentence(r["value"])) + ("." if r["value"].endswith(")") and len(shown) > 1 else "")
                    for r in shown)
    if any(r.get("read_method") == "webfetch" for r in shown):
        text += " (Seen only through a page summary, not confirmed in the page's own text.)"
    where = {}
    for r in shown:
        where.setdefault(r["url"], []).append(r)
    text += " (" + "; ".join(f"[{short_url(u)}]({u}), read {days_long(d)}" for u, d in where.items() if u.startswith("http")) + ")"
    if len(st) > most:
        k = len(st) - most
        c = cancel_page(slug) if fields[0].startswith("leaving_") else None
        text += (f" {k} more reading{'s' if k != 1 else ''} on [this site's page about cancelling {n}](/{c}/)." if c else
                 f" {k} more reading{'s' if k != 1 else ''} on [this site's {n} page](/{p['page']}/).")
    return text


def pair_table(a, b, sides=("Leaving: ", "Joining: ")):
    """Markdown: the heading, one line on what the table is, and the table itself, for a switch from a to b
    (or, with sides=("", ""), for an <a>-vs-<b> page, which has no direction)."""
    pa, pb = (next(p for p in PROVIDERS if p["slug"] == s) for s in (a, b))
    lines = [f"| Topic | {sides[0]}{pa['name']} | {sides[1]}{pb['name']} |", "|---|---|---|"]
    for label, fields, most in PAIR_TABLE:
        lines.append(f"| {label} | {pair_cell(pa, fields, most)} | {pair_cell(pb, fields, most)} |")
    return (f"## {pa['name']} and {pb['name']} side by side, from their own pages\n\n"
            f"Each cell is what that provider's own public page said, with the page linked and the day it was read. "
            f"The table puts the readings next to each other and does not rank them; the full readings are further down this page "
            f"and on each provider's page here.\n\n" + "\n".join(lines))


def with_pair_table(body, pair, sides=("Leaving: ", "Joining: ")):
    """The pair table goes before the page's first section, so the opening answer stays first."""
    i = body.find("\n## ")
    t = pair_table(*pair, sides=sides)
    return body + "\n\n" + t if i < 0 else body[:i] + "\n\n" + t + "\n" + body[i:]


# The way on near the top of the "How do I switch to X" pages (review run, 2026-12-22): search visitors since 12-02 land on these
# pages, and on the ones below the first provider button stood 9,000 to 17,500 characters down, or there was none. The words are
# the ones a second reader passed on /payroll-w2-1099-fees/; they end by themselves after January 7. Undo: empty the tuple.
JAN1_WAY_ON = ("switch-to-adp", "switch-to-deel", "switch-to-justworks", "switch-to-onpay", "switch-to-paycom", "switch-to-paycor",
               "switch-to-paylocity", "switch-to-quickbooks-payroll", "switch-to-remote", "switch-to-square-payroll",
               "switch-to-surepayroll", "switch-to-toast-payroll", "switch-to-trinet", "switch-to-wave-payroll")
JAN1_WAY_ON_LINE = ('{{when:..2027-01-07|**For a January start,** the last day to start and the listed price stand together in one table: [six providers side by side](/when-to-switch-payroll-to-start-january-1/#your-january), on a page of this site where referral links are marked.}}')


def jan1_own(p):
    """The six companies of the January table: the same dates, price and setup time under the opening of their own page (owner, 2026-12-22). A reader came from the table to
    Square's page, read "No overall time to switch or set up is stated" and was gone. Ends by itself with the table."""
    name = next((k for k, v in JAN_PLAN.items() if v[1] == p["slug"]), None)
    if not name:
        return ""
    first, r = str(first_open_day()), next(r for r in jan_rows() if r[0] == JAN_PLAN[name][0])
    send = [steps[2] for steps in next(x[1] for x in paste_rows((ROOT / "content" / f"{JAN_PAGE}.md").read_text(encoding="utf-8"))[1] if x[0] == name)]
    do, days, base = "apply for direct deposit" if name == "Patriot Software" else "enter your business bank account", [], lambda x: money(x)
    for i, d in enumerate(JAN_PAYDAYS):
        if any(x >= first for x in r[3][i]):
            days.append((i, d.strftime("%B %-d"), jan_when(r[3][i], first), send[i]))
    if not days:
        return ""
    said = f"For a first payday on {days[0][1]}, {do} by {days[0][2]} at the latest and send payroll by {days[0][3]}" + (f"; for {days[1][1]}, by {days[1][2]} and {days[1][3]}" if len(days) > 1 else "")
    i, tax = days[0][0], re.sub("^Yes,? ?", "", r[6])
    tax, fits = f" ({tax[0].lower() + tax[1:]})" if tax else "", jan_fits(r[0], i, r[3][i], r[9][i], first)
    return (f"**Starting with {p['name']} in January:** **{fits[0].lower() + fits[1:]}** Whole setup: {r[8]}. "
            f"{said} ([how the days are counted](/{JAN_PAGE}/#first-january-payday)). " + ("" if "ask " in fits.lower() else f"Only {r[0]} can confirm it. ") + (JAN_NOTE[name] + " " if name in JAN_NOTE else "")
            + f"Listed price: {money(r[4])} a month plus {money(r[5])} a person, with the payroll taxes filed for you{tax}. [Six companies side by side, for your own number of people](/{JAN_GO}/#your-january).")


def provider_page(p):
    n, slug = p["name"], p["slug"]
    day_iso = read_day(slug)
    day = long(day_iso)
    lead_row = (rows(slug, "switch_page", True) or rows(slug, "pricing_page", True) or [None])[0]
    lead_url = p.get("lead_url") or (lead_row and lead_row["url"])
    # dates8 helper 12-08: the opening is dated by the days its linked page was read, not the provider's newest reading
    lead_day = days_long([r for rs in FACTS[slug].values() for r in rs if r["url"] == lead_url and r["topic"] in PUBLIC_TOPICS], slug)
    if p.get("lead"):       # hand-written by the owner from the rows; check.py holds its figures to the readings
        b = [f"On {lead_day}, {n}'s own [{p.get('lead_label', 'page about switching')}]({lead_url}) said {p['lead']}"]
    else:
        said_rows = rows(slug, "time_stated", True) or rows(slug, "steps", True)
        b = [f"On {days_long(said_rows, slug)}, {n}'s own [page about switching]({lead_url}) said this: {one_line(p, 'time_stated') or one_line(p, 'steps')}"]
    # The title promises timing, so the opening says it: the first time_stated reading, or that none was stated (12-03 review)
    timed = rows(slug, "time_stated", True)
    own = jan1_own(p)
    if own:
        b.append(own)
    if timed and silent((rows(slug, "time_stated") or timed)[0]["value"]) and not timed[0]["value"].startswith("No "):      # the row on the whole switch says "not stated": what is left is about a part of it
        b.append(f"**How long a switch takes:** {n}'s own pages give no time for the whole of it. What they do say: {sentence(timed[0]['value'])} "
                 f"Every reading on timing, with its link, is under \"How long {n} says a switch takes\" below.")
    elif timed:
        b.append(f"**How long a switch takes, from {n}'s own pages:** {sentence(timed[0]['value'])} "
                 f"Every reading on timing, with its link, is under \"How long {n} says a switch takes\" below.")
    else:
        b.append(f"**How long a switch takes:** the {n} pages read on {day} gave no time for a switch. Ask {n} directly.")
    # U, dedupe helper 2026-12-08: the method lines are one sentence now; how the site reads pages is on /how-we-check-facts/
    b.append(f"Each line below is dated and links the {n} page it came from; where a page was silent, this page says so. {ADVICE}")
    if not own and p["page"] in JAN1_WAY_ON and (way_on := _WHEN.sub(_when, JAN1_WAY_ON_LINE)):
        b.append(way_on)
    part = ROOT / "parts" / f"{p['page']}.md"      # hand-written sections of this one page (12-22: which company the reader has now)
    if part.exists():
        b.append(_WHEN.sub(_when, part.read_text(encoding="utf-8")).strip())
    for field, head in SECTIONS:
        b.append(f"## {head.format(n=n)}")
        b.append(fact_paragraphs(p, field))
        if see_also(field):                 # B: the same reading for every provider
            b.append(see_also(field))
    other = [f for f in ("other_switching_note", "accounting_export") if rows(slug, f, True)]     # accounting_export (12-22): how the pay gets into QuickBooks; a field of its own, because PAIR_ONLY_FIELDS would index a pair page for the name
    if other:
        b.append(f"## Other things {n}'s pages say about switching")
        b += [fact_paragraphs(p, f) for f in other]
    leaving = [f for f in ("leaving_how_to_cancel", "leaving_notice_or_fees", "leaving_record_access_after", "leaving_who_files_after") if rows(slug, f, True)]
    # price
    plans = rows(slug, "plan", True)
    own_cost = cost_slug(slug) in HAND          # P: its price has a page of its own, so this page shows one line and links it
    first = next((r for r in plans if "$" in r["value"]), plans[0]) if plans else None
    b.append(f"## What {n} charges, as its pricing page showed on "
             f"{days_long(([first] if own_cost else plans) if plans else rows(slug, 'plan'), slug)}")
    if plans and own_cost:
        b.append(f"{sentence(first['value'])} Source: {src(first)}, read {long(first['date_read'])}.")
    elif plans:
        b.append("\n".join(f"- {sentence(r['value'])}" for r in plans))
        b.append(f"Source: {srcs(plans)}, read {days_long(plans)}.")
    else:
        b.append(fact_paragraphs(p, "plan"))
    for f in ("limited_time_price", "pricing_note"):
        if rows(slug, f, True) and not (plans and own_cost):
            b.append(fact_paragraphs(p, f))
    b.append("Every provider's prices, with the day each was read: [What do payroll providers charge per month today?](/payroll-prices-today/)")
    if cost_slug(slug) in HAND:             # J: this provider's price on its own page
        b.append(f"Every {n} plan, offer and fee outside the plan price: [{HAND[cost_slug(slug)]}](/{cost_slug(slug)}/)")
    b.append(f"## Any offer {n} states for new or switching customers")
    b.append(fact_paragraphs(p, "current_offer"))
    if rows(slug, "offer_terms", True):
        b.append(fact_paragraphs(p, "offer_terms"))
    if see_also("current_offer"):           # B
        b.append(see_also("current_offer"))
    if rows(slug, "current_offer", True) and (FIRST_YEAR.get(slug, (12,))[0] < 12 or slug in {q[5] for q in FIRST_QUOTE}):      # (owner, 2026-12-22)
        b.append("What each company's offer leaves to pay in the first 12 months, for your own number of people or your own quote, is in [one table](/switch-payroll-before-january-1/#first-12-months).")
    if leaving and not cancel_page(slug):       # P: a provider with a cancel page shows one line and links it (pair_section)
        b.append(f"## If you later leave {n}: what its own pages say")
        heads = {"leaving_how_to_cancel": "How to cancel", "leaving_notice_or_fees": "Notice and fees",
                 "leaving_record_access_after": "Your records afterwards", "leaving_who_files_after": "Who files after you leave"}
        for f in leaving:
            b.append(f"**{heads[f]}.** " + fact_paragraphs(p, f))
    b += pair_section(p)                    # B: the pages for a switch from or to this provider and one other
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
        heard = SEARCHED_AS.get((slug, f))
        if heard and heard[2]:
            if not rows(slug, heard[2], True):
                raise SystemExit(f"SEARCHED_AS: {slug} states nothing for {heard[2]}")
            f = heard[2]
        b.append(f"### {heard[0] if heard else q.format(n=n)}")
        if f == "plan" and rows(slug, f, True):
            a = f"On {days_long(rows(slug, f, True))}, {n}'s pricing page showed: " + " ".join(sentence(r["value"]) for r in rows(slug, f, True))
        elif rows(slug, f, True):
            a = f"{n}'s own page, read {days_long(rows(slug, f, True))}, said: {one_line(p, f)}"
        else:
            a = f"{n}'s pages read on {day} did not state this. Ask {n} directly, and ask your accountant about your own case."
        if heard and heard[1]:
            a += " " + leaving_said(heard[1])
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
    return {"slug": p["page"], "title": title, "seo_title": provider_seo_title(p), "type": "provider", "checked": day_iso,
            "provider": slug, "description": provider_description(p, lead_day), "body": "\n\n".join(b), "cta": cta_for(p),
            "google_noindex": "true" if p["page"] in HUBS_HIDDEN_FROM_GOOGLE else ""}


# A. <title> for search results (audit item 2). The visible <h1>, og:title and llms.txt keep the full question; only
# <title> gets a shorter form, because a search result cuts a long one. A content page may carry `seo_title:` in its
# front matter; a provider page gets one made from its readings; the site name is added only where it still fits.
TITLE_MAX = 60
TITLE_TOPICS = [("steps", "steps"), ("data_needed", "records"), ("time_stated", "timing"), ("jan1_cutoff", "Jan. 1 start")]
TITLE_KEEP = ("jan1_cutoff", "data_needed", "time_stated", "steps")     # which topics stay when 60 characters run out


def provider_seo_title(p):
    """'How do I switch to Gusto? Records, timing, Jan. 1 start': the question, then only the topics this provider's own
    pages state, so two providers' titles differ by more than the name wherever their readings differ."""
    if p.get("seo_title"):      # titles helper 12-07: the owner's own, in providers.json, in the searcher's words;
        return p["seo_title"]   # check.py holds its figures to the readings, as it does the lead and description
    head = f"How do I switch to {p['name']}?"

    def tail(fields):
        labels = [label for f, label in TITLE_TOPICS if f in fields]
        t = " and ".join(labels) if len(labels) == 2 else ", ".join(labels)
        return t[:1].upper() + t[1:]

    keep = []
    for f in TITLE_KEEP:
        if rows(p["slug"], f, True) and len(f"{head} {tail(keep + [f])}") <= TITLE_MAX:
            keep.append(f)
    return f"{head} {tail(keep)}" if keep else head


def head_title(pg):
    """The text of <title>: the page's seo_title (or its title), with the site name where the whole stays at 60 or under."""
    seo = pg.get("seo_title") or pg["title"]
    if pg["slug"] == "index":
        return f"{NAME}: {seo}"
    if NAME in seo or len(seo) + len(NAME) + 3 > TITLE_MAX:
        return seo
    return f"{seo} | {NAME}"


# E. Meta description of a provider page (audit item 9): made from that provider's own readings, so no two are one
# sentence with the name swapped. It is the page's own opening fact (the lead, which check.py holds to the readings),
# as many of its whole sentences as fit and never part of one; where not even the first fits, a list of what was read.
# The only figures are the provider's own (in its lead) and counts of its own rows and pages.
DESC_MAX = 159
DESC_TOPICS = [("steps", "steps"), ("data_needed", "records to bring"), ("time_stated", "stated timing"),
               ("jan1_cutoff", "a January 1 start"), ("current_offer", "an offer")]


def public_urls(slug):
    """The provider's own pages behind its public rows (the same pages its Sources section lists)."""
    return {r["url"] for rs in FACTS[slug].values() for r in rs
            if r["topic"] in ("switching", "offer", "pricing", "leaving") and r["url"].startswith("http")}


def provider_description(p, day):
    n, slug = p["name"], p["slug"]
    if p.get("description"):                 # the owner's own, in providers.json; check.py holds its figures to the readings
        return p["description"]
    d = ""
    for s in re.split(r"(?<=[.!?])\s+", p.get("lead", "").strip()):      # the page's own opening fact, sentence by sentence
        longer = f"{d} {s}" if d else f"On {day}, {n}'s own page said {s}"
        if not s or len(longer) > DESC_MAX:
            break
        d = longer
    if d:
        return d
    items = [label if rows(slug, f, True) else "no stated timing" for f, label in DESC_TOPICS
             if rows(slug, f, True) or f == "time_stated"]
    priced = len([r for r in rows(slug, "plan", True) if "$" in r["value"]])
    items.append(f"{priced} plan price{'s' if priced != 1 else ''}" if priced else "no published price")
    head = f"From {len(public_urls(slug))} of {n}'s own pages, read {days_long([r for rs in FACTS[slug].values() for r in rs if r['topic'] in PUBLIC_TOPICS], slug)}: "
    while True:
        d = head + (", ".join(items[:-1]) + " and " + items[-1] if len(items) > 1 else items[0]) + "."
        if len(d) <= DESC_MAX or len(items) == 1:
            return d
        items.pop(0)


def who_should_not(p):
    """Honest reasons to wait, each tied to something a page said. Nothing here is advice."""
    n, slug = p["name"], p["slug"]
    day = long(read_day(slug))
    out = []
    # U, dedupe helper 2026-12-08: the time and records bullets used to repeat every reading already printed in full in
    # their own sections above (a page carried each one three times); they now point at those sections. The IRS lines stay.
    t = one_line(p, "time_stated")
    if t:
        out.append(f"- An employer whose next payday is closer than the time {n} states for a switch (under \"How long {n} says a switch takes\" above).")
    else:
        out.append(f"- An employer with a payday in the next few days. {n}'s pages read on {day} did not state how long a switch takes, so there is no stated time to plan around.")
    d = one_line(p, "data_needed")
    if d:
        out.append(f"- An employer that cannot yet get its records out of the old system (what {n} asks for is under \"What {n} says it needs from your old provider\" above).")
    r = official("employer_stays_liable")
    if r:
        out.append(f"- An employer with nothing in writing on which provider files what this year. {sentence(r['fact'])} ([{r['agency']}]({r['url']}))")
    r = official("one_941_per_quarter") or official("form_941_due")
    if r:
        out.append(f"- An employer mid-quarter that has not asked both providers who files that quarter's Form 941. {sentence(r['fact'])} ([{r['agency']}]({r['url']}))")
    if p.get("not_for"):
        out.append(f"- {p['not_for']}")
    out.append("- Anyone unsure how a switch changes their own taxes or filings: a question for an accountant.")
    return "\n".join(out)


# ---------------------------------------------------------------- one provider's price on its own page
# J. <provider>-payroll-cost ("How much does <Provider> cost per month?"), written by owner/tools/make_cost.py. The
# page's own words are fixed; everything about the provider is a {{cost:<provider-slug>,<part>}} token made here from
# its public pricing, offer and setup rows on every build, so a price that is re-read changes the page with no hand
# edit. No part ranks or compares, and the only totals are the labelled 'At the listed rate' lines (listed_rate_md).
COST_FIELDS = ("pricing_page", "plan", "plan_on_other_page", "price_of_other_product", "limited_time_price", "pricing_note", "current_offer", "offer_terms",
               "who_does_setup_and_cost")
PER_PERSON = re.compile(r"\bper[- ](?:\w+[- ])?(?:employee|person|worker|user|member|head)\b"
                        r"|/ ?(?:employee|person|worker|user)\b|\bPEPM\b", re.I)


def said(r):
    """A reading as a sentence. One that opens with an address is left as written (sentence() would write 'Https')."""
    v = r["value"]
    s = v + ("" if v[-1:] in ".!?)" else ".") if v.startswith("http") else sentence(v)
    return s + ("." if s.endswith(")") else "")         # sentence() leaves a closing bracket bare


def sourced(r):
    """One reading with the page it came from and the day it was read, as fact_paragraphs() writes it."""
    note = " (seen only through a page summary, not confirmed in the page's own text)" if r.get("read_method") == "webfetch" else ""
    return f"{said(r)} Source: {src(r)}, read {long(r['date_read'])}{note}."


def has_say(slug, field):
    """True when fact_paragraphs() would show something the provider's pages said, not the plain 'did not state this'."""
    return any(not silent(r["value"]) or (len(r["value"]) > 70 and not r["value"].lower().startswith("could not be read"))
               for r in public_rows(slug, field, False))


def cost_lead(p):
    """The opening: the answer in one dated, linked sentence, in the provider's own figures, or the plain statement
    that its page showed no dollar price, or that its page could not be read."""
    n, slug = p["name"], p["slug"]
    if BILL.get(slug):
        return bill_lead(p)
    plans = public_rows(slug, "plan")
    priced = [r for r in plans if "$" in r["value"]]
    page = (public_rows(slug, "pricing_page") or [None])[0]
    if priced:                      # up to three lines that show a dollar figure, in the page's own order
        first, shown = priced[0], priced[:3]
        what = "pricing page" if not page or first["url"] == page["url"] else "page"
        def figure_first(r):         # in the opening only: start each line at its first sentence that carries a dollar figure
            parts = re.split(r"(?<=[.!?])\s+(?=[A-Z'\"])", r["value"])
            i = next((k for k, x in enumerate(parts) if "$" in x), 0)
            return {**r, "value": " ".join(parts[i:])}
        bits = [said(figure_first(r)) + ("" if (r["url"], r["date_read"]) == (first["url"], first["date_read"])
                           else f" (That line is from {src(r)}, read {long(r['date_read'])}.)") for r in shown]
        out = (f"On {long(first['date_read'])}, {n}'s own [{what}]({first['url']}) showed "
               f"{'this price' if len(shown) == 1 else 'these prices'}: {' '.join(bits)}")
        for o in public_rows(slug, "plan_on_other_page"):   # the same plans at other figures on a second page of its own
            out += (f" A second {n} page showed other figures for the same plans: {said(o)} "
                    f"(That line is from {src(o)}, read {long(o['date_read'])}.)")
        if len(plans) > len(shown):
            out += (f" All {len(plans)} lines read from {n}'s pages about its plans and prices are in the table below, "
                    f"each with the day it was read.")
        return out
    r = page or (plans[0] if plans else None)
    if r:                           # its pages were read and stated plans or a pricing page, with no dollar figure
        asks = any(re.search(r"(?<!\bno )\bquote\b", x["value"], re.I)
                   for f in ("pricing_page", "plan", "pricing_note") for x in public_rows(slug, f))
        out = (f"On {long(r['date_read'])}, {n}'s own [pricing page]({r['url']}) showed no dollar price for any plan"
               f"{'; it asks for a quote' if asks else ''}.")
        others = public_rows(slug, "price_of_other_product")   # a separate product of its own whose page does show a price
        if others:
            out += (f" {('One other ' + n + ' product showed') if len(others) == 1 else ('Other ' + n + ' products showed')}"
                    f" a price on {n}'s own pages: "
                    + " ".join(f"{said(o)} (That line is from {src(o)}, read {long(o['date_read'])}.)" for o in others))
        coded = []  # Boardroom 12-09: visible prices only; was public_rows(slug, "price_in_page_code")  # figures in the page's own code that its plan cards do not display
        if coded:
            out += (f" The code of {n}'s own page held dollar figures that the page did not display beside its plans: "
                    + " ".join(f"{said(o)} (That line is from {src(o)}, read {long(o['date_read'])}.)" for o in coded))
        return out + f" What the pricing page showed, as read: {said(r)}"
    quiet = [x for f in ("pricing_page", "plan") for x in public_rows(slug, f, False) if x["url"].startswith("http")]
    if quiet and all(x["value"].lower().startswith("could not be read") for x in quiet):
        r = quiet[0]
        out = (f"On {long(r['date_read'])}, {n}'s own [pricing page]({r['url']}) could not be read by this site, so this "
               f"page shows no plan and no price from it.")
        note = (public_rows(slug, "pricing_note") or [None])[0]
        if note:
            out += (f" A {n} page that could be read said this about its price: {said(note)} "
                    f"(That line is from {src(note)}, read {long(note['date_read'])}.)")
        return out
    day = days_long(quiet, slug)     # dates8 12-08: the day of the readings it links; with none, the newest reading
    where = f"[{short_url(quiet[0]['url'])}]({quiet[0]['url']})" if quiet else f"[every reading]({SITE}data/provider-facts.csv)"
    return f"On {day}, the {n} pages this site read ({where}) stated no plan and no price. Ask {n} for a written quote."


def cost_links(p):
    """This provider's other pages here (switching to it, cancelling it) and the page with every provider's prices."""
    n, slug = p["name"], p["slug"]
    # U, dedupe helper 2026-12-08: one short line per link (each lead was a 15 to 20-word sentence on every cost page)
    out = f"Switching to {n}: [How do I switch to {n}, and what does it need from my old provider?](/{p['page']}/)."
    cancel = next((c for c in (f"cancel-{slug}-payroll", f"cancel-{slug}") if c in HAND), None)
    if cancel:
        out += f" Cancelling it, notice and end fees: [{HAND[cancel]}](/{cancel}/)."
    fees = f"{slug}-fees" if slug.endswith("-payroll") else f"{slug}-payroll-fees"
    if fees in HAND:                # M: the fees page (owner/tools/make_fees.py), where one exists
        out += f" Its fees outside the plan price: [{HAND[fees]}](/{fees}/)."
    if "payroll-prices-today" in HAND:
        out += f" Every provider's prices, with the day each was read: [{HAND['payroll-prices-today']}](/payroll-prices-today/)"
    return out


def cost_plans(p):
    """What the pricing page is, then each plan line in the provider's own terms with the day read and its page."""
    n, slug = p["name"], p["slug"]
    out = [f"**The page read.** {sourced(r)}" for r in public_rows(slug, "pricing_page")]
    plans = public_rows(slug, "plan")
    if not plans:
        return "\n\n".join(out + [fact_paragraphs(p, "plan")])
    lines = [f"| Plan and price, as {n}'s page showed it | Read | Source |", "|---|---|---|"]
    for r in plans:
        note = " (Seen only through a page summary, not confirmed in the page's own text.)" if r.get("read_method") == "webfetch" else ""
        lines.append(f"| {md_cell(said(r))}{note} | {long(r['date_read'])} | {src(r)} |")
    out.append("\n".join(lines))
    others = public_rows(slug, "price_of_other_product")
    if others:
        out.append(f"**Other {n} products with a price on {n}'s own pages.** These are separate products, not the plans above.")
        out += [sourced(r) for r in others]
    coded = []  # Boardroom 12-09: visible prices only (no figures from page code)
    if coded:
        out.append(f"**Figures in the page's code that the page did not display.** {n}'s page, as sent to any reader, held "
                   f"these dollar figures in parts that were not displayed beside the plans above. They are copied as written "
                   f"there; the price a business pays is the one in its own quote from {n}.")
        out += [sourced(r) for r in coded]
    return "\n\n".join(out)


def cost_changes(p):
    """What changed in this provider's listed price or offer since the first reading, from the change log; or the plain
    statement that nothing did, with the first and newest reading days."""
    n, slug = p["name"], p["slug"]
    days = sorted({r["date"] for r in price_history() if r["provider"] == slug})
    if not days:
        return f"This site has no reading of {n}'s price yet."
    log = [r for r in change_log() if r["provider_slug"] == slug]
    when = (f"on {len(days)} days, from {long(days[0])} to {long(days[-1])}" if len(days) > 1 else f"once, on {long(days[0])}")
    span = (f"This site has read {n}'s pages {when}, and keeps each "
            f"day's lines in the [price history (CSV)]({SITE}data/pricing-history.csv).")
    priced = any("$" in r["value"] for r in rows(slug, "plan", True))
    same = (f"No listed plan price changed between those readings." if priced else f"No plan price was shown to a visitor on any of them.")
    if any(r["kind"] == "plan price" for r in log):
        same = "Its listed prices changed as below."
    if not log:
        return f"{span} {same} No offer changed either." if rows(slug, "current_offer", True) else f"{span} {same}"
    return f"{span} {same} What did change, newest first:\n\n" + "\n".join(f"- {change_line(r)}" for r in log)


def plan_names(p):
    """The plan names on the provider's own plan rows, in its order: the words before the first colon when they are a
    short name with no figure in them (Gusto: Simple, Plus, Premium, Solo). An empty list when no row has a plain name."""
    names = []
    for r in public_rows(p["slug"], "plan"):
        head = r["value"].split(":", 1)[0].strip() if ":" in r["value"] else ""
        head = re.sub(r"\s*\(.*?\)\s*", " ", head)
        head = re.sub(r"\s*,?\s*marked\b.*$", "", head).strip()
        if (3 <= len(head) <= 40 and head[0].isupper() and not re.search(r"[$\d,]|\bpage\b|\badd-on\b|^No\b", head)
                and head not in names):
            names.append(head)
    return names if len(names) <= 5 else []


def cost_planheading(p):
    """The heading over the plans table, carrying the plan names the provider's own page uses, since people (and the
    assistants searching for them) type those names: "Gusto's plans and prices: Simple, Plus, Premium and Solo"."""
    names = plan_names(p)
    if not names:
        return f"{p['name']}'s plans and prices, in its own terms"
    joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return f"{p['name']}'s plans and prices, in its own terms: {joined}"


def cost_offers(p):
    """Any limited-time price, any offer for new or switching customers and the terms the provider states for it."""
    slug = p["slug"]
    out = []
    for label, f in (("Limited-time price", "limited_time_price"), ("Offer for new or switching customers", "current_offer"),
                     ("Terms of the offer", "offer_terms")):
        if f != "offer_terms" or has_say(slug, f):
            out.append(f"**{label}.** {fact_paragraphs(p, f)}")
    return "\n\n".join(out)


def cost_notes(p):
    """A section only when the provider's pages state something outside the plan price: add-ons, extra fees, terms."""
    n, slug = p["name"], p["slug"]
    if not has_say(slug, "pricing_note"):
        return ""
    return (f"## What else {n}'s pages say about its price: add-ons, extra fees and terms\n\n"
            f"Outside the plan prices above, as {n}'s pages said them:\n\n"
            + fact_paragraphs(p, "pricing_note"))


def cost_setup(p):
    """A section only when the provider's pages say who does the setup or what it costs."""
    n, slug = p["name"], p["slug"]
    if not has_say(slug, "who_does_setup_and_cost"):
        return ""
    out = [f"## Setup and implementation: who does it, and what {n} says it costs", fact_paragraphs(p, "who_does_setup_and_cost")]
    if see_also("who_does_setup_and_cost"):
        out.append(see_also("who_does_setup_and_cost"))
    return "\n\n".join(out)


# The "hidden fees" quick answer (fees helper 2026-12-07, demand2 item 4: "adp hidden fees" 18, "gusto hidden fees" 7).
# Its opening sentence lists, by kind, the first clause of the provider's own readings that speaks to a cost outside the
# plan price, each clause copied as read with its page and day. The kinds are topics, not findings: a clause may say a
# fee is charged or that none is. "Hidden fees" are the searcher's words; a provider is only quoted when its own page
# says it has none (the "No hidden fees" heading in where_on_page counts only before any ";", which names the row's own page).
EXTRA_KINDS = (     # (label, fields read, what a clause must mention), in the order the sentence lists them
    ("setup", ("who_does_setup_and_cost", "pricing_note"),
     r"(?:set-?up|implementation|onboarding)\b[^;]*\b(?:fees?|costs?|charged?|free)\b|\b(?:fees?|costs?|charged?|free)\b[^;]*\b(?:set-?up|implementation|onboarding)\b"),
    ("per-person charges", ("pricing_note",),       # how the plan's own per-person fee is charged, not an add-on's
     r"\bper-?(?:employee|worker|person)(?:-per-month)? (?:fee|rate)\b|\bper employee per month\b|\bPEPM\b|\bplus \$[\d.]+ per (?:employee|person|worker)\b"),
    ("add-ons", ("pricing_note",), r"\badd-?ons?\b|\bother (?:fees|charges)\b|\bfee schedule\b|\bseparate(?:ly priced| charge)\b"),
    ("year-end forms", ("pricing_note", "leaving_notice_or_fees"), r"\bW-?2s?\b|\b1099(?:s|-NEC)?\b(?! contractors?\b)|\byear-end forms\b"),
    ("leaving", ("leaving_notice_or_fees",), r"\b(?:fees?|notice|charged?|refund(?:ed|s)?|prorated|final (?:bill|invoice|charge))\b"),
    ("contract", ("pricing_note", "leaving_notice_or_fees"), r"\b(?:no|long-term|annual|minimum) contract\b|\bcommitment\b|\bmonth-to-month\b|\brenew|\bcancel any ?time\b"),
)
EXTRA_PICK = ("setup", "year-end forms", "leaving", "contract", "add-ons", "per-person charges")    # which kind claims a clause first
EXTRA_SKIP = re.compile(r"^(?:inconsistency|it|they|this|that|these|those)\b|^not stated\b|:\s*not stated$|\d{4}-\d\d-\d\d", re.I)
NO_HIDDEN = re.compile(r"\bno\b[^.;]*\bhidden fees\b", re.I)


def cost_extras(p):
    """{{cost:<slug>,extras}}: the opening of 'Does <Provider> have hidden fees or a setup fee?'."""
    n, slug = p["name"], p["slug"]
    kinds = {label: (fields, pat) for label, fields, pat in EXTRA_KINDS}
    used, found = set(), {}
    for label in EXTRA_PICK:
        fields, pat = kinds[label]
        clauses = [(c.strip().rstrip(".;").strip(), r) for f in fields for r in public_rows(slug, f)
                   if not (label == "per-person charges" and re.search(r"different (?:figures|payroll prices)|wholesale", r["value"], re.I))
                   for c in re.split(r"(?<=[.;])\s+", r["value"])]
        ok = [(c, r) for c, r in clauses if len(c) > 12 and c not in used and not EXTRA_SKIP.search(c) and re.search(pat, c, re.I)
              and not (label == "per-person charges" and re.search(r"\badd-?ons?\b", c, re.I))]
        if label in ("year-end forms", "add-ons"):          # a clause with the provider's own figure comes first
            ok = [x for x in ok if "$" in x[0]] + [x for x in ok if "$" not in x[0]]
        if ok:
            used.add(ok[0][0])
            found[label] = ok[0]
    def more(c, r):     # the head of a list cut at ";": say that the rest of the line is in the section above
        return " (the first item of a longer list, shown in full above)" if ":" in c and "$" in c and (c + ";") in r["value"] else ""
    bits = [f"{label}: {c}{more(c, r)} ({src(r)}, read {long(r['date_read'])})"
            for label, _, _ in EXTRA_KINDS if label in found for c, r in [found[label]]]
    if bits:
        out = f"Outside the plan price, {n}'s own pages said this, each line as read: " + "; ".join(bits) + "."
    else:
        out = f"No line read from {n}'s pages on {long(read_day(slug))} named a cost outside the plan price."
    claim = next((r for f in ("pricing_note", "who_does_setup_and_cost", "leaving_notice_or_fees") for r in public_rows(slug, f)
                  if NO_HIDDEN.search(r["value"]) or '"no hidden fees"' in r.get("where_on_page", "").split(";")[0].lower()), None)
    if claim:
        out += (f" {n}'s own page ({src(claim)}, read {long(claim['date_read'])}) says it has no hidden fees; that is "
                f"{n}'s claim, and this site has not seen a bill from {n}.")
    return out + (f" A fee that is not on {n}'s public pages would be in a business's own quote or agreement with {n}, "
                  f"which this site has not read.")


# "At the listed rate" (agreed with the outside reviewer 2026-12-06, plan item 5): only a plan line that reads exactly
# "<Plan>: $B/month base + $P per person/employee/worker" gets three totals, B + P x 5, 10 and 25 people. A quote-only,
# "starting at", sale, solo or contractor-only line gets none. check.py recomputes every figure from the readings.
LISTED_RATE = re.compile(r"^(?P<plan>[^:$]{2,70}): \$(?P<base>\d+(?:\.\d\d)?)(?:/month| USD) base(?: fee)? \+ "
                         r"\$(?P<per>\d+(?:\.\d\d)?)(?:/month)? per (?:active )?(?:person|employee|worker|user)\b")
LISTED_SIZES = (5, 10, 25)


def money(x):
    return f"${x:,.2f}".replace(".00", "")


def listed_rates(slug):
    """[(row, plan, base, per, [(people, total)...])] for each plan line in the strict base + per-person form."""
    out = []
    for r in public_rows(slug, "plan"):
        m = LISTED_RATE.match(r["value"])
        if not m or re.search(r"\b(?:solo|contractor|bundle)", m["plan"], re.I) or "not a team plan" in r["value"]:
            continue
        b, e = float(m["base"]), float(m["per"])
        plan = {"US": "US payroll"}.get(m["plan"], m["plan"].split(" (")[0].strip())
        # 2026-12-14 (operators' audit): a re-read that adds a second row for the same plan listed it twice in the
        # calculator (OnPay Payroll Essentials, 12-09 and 12-11). One line per plan: the newest reading, in the first one's place.
        same = next((i for i, o in enumerate(out) if o[1].lower() == plan.lower()), None)
        if same is not None:
            if r["date_read"] >= out[same][0]["date_read"]:
                out[same] = (r, plan, b, e, [(k, b + e * k) for k in LISTED_SIZES])
            continue
        out.append((r, plan, b, e, [(k, b + e * k) for k in LISTED_SIZES]))
    if slug == "adp":           # ADP's one price of this form stands on Roll by ADP's own pricing page, not among RUN's packages (owner, 2026-12-22)
        x = next(x for x in one_rows() if x[2] == slug)
        out.append((x[8], x[3], x[4], x[5], [(k, x[4] + x[5] * k) for k in LISTED_SIZES]))
    return out


def listed_rate_md(p):
    """The labelled arithmetic lines, or '' when the provider lists no plan as a base fee plus a per-person fee."""
    lr = listed_rates(p["slug"])
    if not lr:
        return ""
    lines = [f"- **{plan}** ({money(b)} base + {money(e)} per person): "
             + ", ".join(f"{k} people {money(t)}" for k, t in tot) + f" a month. Source: {src(r)}, read {long(r['date_read'])}."
             for r, plan, b, e, tot in lr]
    return (f"At the listed rate, {p['name']}'s listed base fee plus its per-person fee comes to:\n\n" + "\n".join(lines)
            + f"\n\nThese lines add up {p['name']}'s listed base and per-person fee only; taxes, add-ons, state fees and "
              f"offers are not included, and the price a business pays is the one in its own quote or agreement.")


def listed_table():
    """{{table:listed}} on /payroll-prices-today/: every plan line in the strict base + per-person form (listed_rates), as
    one compact table, providers A to Z (a list, not a ranking), plans in each provider's own order. check.py redoes
    every sum from the base and per-person fee in the same row."""
    rows = []
    for p in sorted(PROVIDERS, key=lambda x: x["name"].lower()):
        name = f"[{p['name']}]({price_spot(p['slug'])})" if cost_slug(p["slug"]) in HAND else p["name"]
        for r, plan, b, e, tot in listed_rates(p["slug"]):
            rows.append(f"| {name}: {plan} | {money(b)} base + {money(e)} per person | "
                        + " | ".join(money(x) for _, x in tot) + f" | [{long(r['date_read'])}]({r['url']}) |")
    if not rows:
        return "No provider's plan line read today lists a monthly base fee plus a per-person fee."
    return ("| Provider: plan | Listed rate | " + " | ".join(f"{k} people" for k in LISTED_SIZES) + " | Read on the provider's page |\n"
            + "|---" * (len(LISTED_SIZES) + 3) + "|\n" + "\n".join(rows)
            + "\n\nThese totals add up each provider's listed base and per-person fee only; taxes, add-ons, state fees and "
              "offers are not included, and the price a business pays is the one in its own quote or agreement.")


def listed_range():
    """{{range:listed}} (cite-gap helper 2026-12-07: every page the engines cite for "how much does a payroll service
    cost" opens with a dollar range). The lowest and highest listed base fee and per-person fee across the same plan
    lines as {{table:listed}}; each end is a reading, nothing is added up, and no provider is named, so it ranks none."""
    lr = [(r, b, e) for p in PROVIDERS for r, _, b, e, _ in listed_rates(p["slug"])]
    if not lr:
        return "No provider's plan line read today lists a monthly base fee plus a per-person fee."
    n = len({r["provider"] for r, _, _ in lr})
    bs, es = sorted(b for _, b, _ in lr), sorted(e for _, _, e in lr)
    day = long(max(r["date_read"] for r, _, _ in lr))
    return (f"the plans that {n} payroll providers list on their own pricing pages as a monthly base fee plus a fee per "
            f"person paid ran from {money(bs[0])} to {money(bs[-1])} a month in base fees and from {money(es[0])} to "
            f"{money(es[-1])} per person")


# ---------------------------------------------------------------- one employee, the lowest listed price first (owner, 2026-12-22)
# Asked for the lowest-priced payroll service for one employee, an assistant gave Patriot's price as Gusto's: nobody lists them side
# by side. /payroll-cost-for-one-employee/ does, out of the day's own readings: {{one:short}} is its first answer (no full stop),
# {{one:table}} the table. The order is the price, then A to Z; who pays this site plays no part in it. One plan per provider, its
# lowest listed one, and where that plan leaves the tax filing to the employer also its lowest plan that files. A plan line that no
# longer reads as written here stops the build, so an old figure is never printed. check.py redoes every sum.
ONE = (    # provider, field, the reading's own words, plan, payroll taxes filed for you, W-2s at year-end
    ("patriot", "plan", r"^Basic Payroll: \$(?P<b>[\d.]+)/month base \+ \$(?P<p>[\d.]+) per worker", "Basic Payroll", "No, you file them", "You file them"),
    ("deel", "plan", r"\(Core\) bundle: \$(?P<p>[\d.]+) per employee per month", "HR and US payroll bundle (sold through a demo)", "Yes", "Filed; no charge named"),
    ("surepayroll", "plan", r"^No Tax Filing: \$(?P<b>[\d.]+)/month base \+ \$(?P<p>[\d.]+)/month per employee", "No Tax Filing", "No, you file them", "Not stated for this plan"),
    ("surepayroll", "plan", r"^Full Service: \$(?P<b>[\d.]+)/month base \+ \$(?P<p>[\d.]+)/month per employee", "Full Service", "Yes, the first state included; local taxes extra", "$50 a year plus $5 a form"),
    ("square-payroll", "plan", r"^Full-service payroll: \$(?P<b>[\d.]+)/month base \+ \$(?P<p>[\d.]+)/month per person", "Full-service payroll", "Yes", "Included"),
    ("patriot", "plan", r"^Full Service Payroll: \$(?P<b>[\d.]+)/month base \+ \$(?P<p>[\d.]+) per worker", "Full Service Payroll", "Yes, for one state; each further state is $12 a month", "Included"),
    ("paychex", "plan", r"^Paychex Flex Essentials .*?\$(?P<b>[\d.]+) per month plus \$(?P<p>[\d.]+) per employee", "Flex Essentials, limited-time price", "Yes; a tax administration fee may apply", "Filed; charge not stated"),
    ("wave-payroll", "plan", r"^US: \$(?P<b>[\d.]+) USD base fee \+ \$(?P<p>[\d.]+) per active employee", "US payroll", "Yes", "Filed; no charge named"),
    ("onpay", "plan", r"^Payroll Essentials .*?\$(?P<b>[\d.]+)/month base \+ \$(?P<p>[\d.]+)/month per worker", "Payroll Essentials", "Yes", "Included"),
    ("gusto", "plan", r"^Simple: \$(?P<b>[\d.]+)/month base \+ \$(?P<p>[\d.]+)/month per person", "Simple", "Yes, for one state; more states need its Plus plan", "Included"),
    ("quickbooks-payroll", "plan", r"^Workforce Payroll: \$(?P<b>[\d.]+)/month base \+ \$(?P<p>[\d.]+)/month per employee", "Workforce Payroll", "Federal and state, not local; a state filing fee is extra", "Not stated on the pages read"),
    ("buddy-punch", "plan", r"^Payroll add-on .*?\$(?P<b>[\d.]+)/month base \+ \$(?P<p>[\d.]+) per user", "Payroll add-on; its time-tracking plan comes on top", "Yes", "Electronic copies included"),
    ("justworks", "plan", r"^Payroll: \$(?P<b>[\d.]+)/month base fee \+ \$(?P<p>[\d.]+)/month per employee", "Payroll", "Yes", "Filed; no charge named"),
    ("adp", "roll_price", r"\$(?P<b>[\d.]+) per month plus \$(?P<p>[\d.]+) per employee", "Roll by ADP", "Yes", "Filed; no charge named"),
)


def one_rows():
    """[(price for one employee, provider name, slug, plan, base, per, taxes, w2, reading)], the lowest price first."""
    out = []
    for slug, field, pat, plan, tax, w2 in ONE:
        hits = [(r, m) for r in public_rows(slug, field) for m in [re.search(pat, r["value"])] if m]
        if not hits:
            raise SystemExit(f"{{{{one:}}}}: no reading of {slug} says {pat!r} any more; read its price page and correct ONE")
        r, m = max(hits, key=lambda h: h[0]["date_read"])
        b, e = float(m.groupdict().get("b") or 0), float(m["p"])
        name = next(p["name"] for p in PROVIDERS if p["slug"] == slug)
        out.append((b + e, name, slug, plan, b, e, tax, w2, r))
    return sorted(out, key=lambda x: (x[0], x[1].lower(), x[3]))


def one_token(arg):
    rows_ = one_rows()
    say = {"Roll by ADP": "Roll by ADP", "Full-service payroll": "Square Payroll"}
    who = lambda x: say.get(x[3]) or f"{x[1]}'s {x[3].split(';')[0].split(',')[0]}"
    if arg == "short":
        low, filed = rows_[0], [x for x in rows_ if x[6].startswith("Yes")][:4]
        pages = list(dict.fromkeys((x[1], x[8]["url"], x[8]["date_read"]) for x in [low] + filed))
        return (f"The lowest listed price for one employee is {who(low)} at {money(low[0])} a month ({money(low[4])} base plus {money(low[5])})"
                + ("" if low[6].startswith("Yes") else ", where you file the payroll taxes yourself")
                + ". With the payroll taxes filed for you, the four lowest are " + and_list(f"{who(x)} at {money(x[0])}" for x in filed)
                + " (" + ", ".join(f"[{n}]({u})" for n, u, _ in {(n, u): (n, u, d) for n, u, d in pages}.values())
                + f", read {long(min(d for _, _, d in pages))})")
    if arg == "table":
        # on a phone the first three columns show: who, what it costs, and whether the taxes are filed (the difference between $21 and $42)
        lines = ["| Provider: plan | A month | Files the payroll taxes for you | W-2s at year-end | Listed price | Read on its own page |", "|---|---|---|---|---|---|"]
        for t, name, slug, plan, b, e, tax, w2, r in rows_:
            shown = name if name not in plan else ""
            label = f"[{name}]({price_spot(slug)}): {plan}" if cost_slug(slug) in HAND else f"{name}: {plan}"
            price = f"{money(b)} base + {money(e)} per person" if b else f"{money(e)} per employee, no base fee"
            lines.append(f"| {label} | {money(t)} | {tax} | {w2} | {price} | [{long(r['date_read'])}]({r['url']}) |")
        return ("\n".join(lines) + "\n\nLowest price first. The order is the price only, not a judgement of the service, and who pays this site plays "
                "no part in it. These totals add up each provider's listed base and per-person fee only; taxes, add-ons, state fees and offers "
                "are not included, and the price a business pays is the one in its own quote or agreement.")
    if arg.startswith("sum,"):                      # {{one:sum,gusto,Simple,5}}: base + 5 x per-person fee of that plan
        _, slug, plan, n = arg.split(",")
        return money(one_total(slug, plan, int(n)))
    if arg.startswith("worked,"):                   # {{one:worked,gusto,Simple,5}}: "$84 a month ($49 base plus 5 × $7)"
        _, slug, plan, n = arg.split(",")
        x = next(x for x in rows_ if x[2] == slug and x[3] == plan)
        return f"{money(x[4] + x[5] * int(n))} a month ({money(x[4])} base plus {n} × {money(x[5])})"
    if arg in ("gap", "gap5"):                      # lowest and highest of the plans that file the payroll taxes and need no second plan
        lines = []
        for n in ONE_GAPS:
            (lo, a), (hi, z) = one_gap(n)
            if arg == "gap5":
                return money(hi - lo)
            lines.append(f"| {n} | {money(lo)}, {who(a)} | {money(hi)}, {who(z)} | {money(hi - lo)} |")
        return "\n".join(["| Employees | Lowest | Highest | Apart, a month |", "|---|---|---|---|"] + lines)
    raise SystemExit(f"{{{{one:{arg}}}}}: unknown part")


ONE_GAPS = (5, 10, 25)


def one_total(slug, plan, n):
    """Listed base + n x listed per-person fee of one plan in ONE."""
    _, _, _, _, b, e, _, _, _ = next(x for x in one_rows() if x[2] == slug and x[3] == plan)
    return b + e * n


def one_gap(n):
    """((lowest, row), (highest, row)) at n people, of the plans that file the payroll taxes for you; not a limited-time price, and not an
    add-on that needs another plan."""
    all_ = sorted(((x[4] + x[5] * n, x) for x in one_rows() if x[6].startswith("Yes") and "limited-time" not in x[3] and "on top" not in x[3]),
                  key=lambda y: (y[0], y[1][1].lower()))
    return all_[0], all_[-1]


# /payroll-cost-calculator/ (calculator helper 2026-12-07). The same plan lines as {{table:listed}} (listed_rates), no
# others: the visitor types a number of people and the page's script works out base + per-person fee x people for each
# plan, A to Z, as listed_table() does for 5, 10 and 25. With JavaScript off, the static {{table:listed}} is what shows.
def and_list(names):
    names = list(names)
    return ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else "".join(names)


def calc_md():
    """{{calc}}: listed_table() between two markers that calc_html() turns into the tool."""
    return "<!--calc-->\n\n" + listed_table() + "\n\n<!--/calc-->"


def calc_missing():
    """{{calc:missing}}: the providers this calculator leaves out, named from the readings, A to Z."""
    az = sorted(PROVIDERS, key=lambda x: x["name"].lower())
    none = [p["name"] for p in az if not listed_rates(p["slug"]) and not any("$" in r["value"] for r in rows(p["slug"], "plan", True))]
    other = [p["name"] for p in az if p["name"] not in none and not listed_rates(p["slug"])]
    out = ["- **ADP is shown with one product only:** Roll by ADP. The packages of RUN, its payroll for 1 to 49 employees, show no price."]
    if none:
        out.append(f"- **No dollar price on the pages this site reads:** {and_list(none)}. This site does not estimate one.")
    if other:
        out.append(f"- **A dollar price, but not as a monthly base fee plus a fee per person:** {and_list(other)}. Their "
                   "plan lines (a \"starting at\" price, a price for one person, a plan for contractors only, or a "
                   "different form) are on [What do payroll providers charge per month today?](/payroll-prices-today/)")
    return "\n".join(out)


def calc_html(body):
    """After markdown: the static table goes inside <div id="calc">, after the input; the plan lines go in as data and a
    few lines of script multiply them. Rows A to Z; no button and no referral link inside the tool."""
    if "<!--calc-->" not in body:
        return body
    have = {pg["slug"] for pg in SITE_PAGES}
    data = [{"p": p["name"], "l": plan, "b": b, "e": e, "d": long(r["date_read"]), "u": r["url"],
             "c": price_spot(p["slug"]) if cost_slug(p["slug"]) in have else ""}
            for p in sorted(PROVIDERS, key=lambda x: x["name"].lower()) for r, plan, b, e, _ in listed_rates(p["slug"])]
    label = ("These totals add up each provider's listed base and per-person fee only; taxes, add-ons, state fees and "
             "offers are not included, and the price a business pays is the one in its own quote or agreement.")
    tool = ('<div id="calc" class="pl"><p class="pl-note" id="calc-off">Turn on JavaScript to work out any number of '
            'people; the table below adds each listed rate for 5, 10 and 25.</p>'
            '<div class="pl-pick" id="calc-form" hidden><label for="calc-n">How many people do you pay in a month?</label>'
            '<input id="calc-n" type="number" inputmode="numeric" min="1" max="1000" step="1" value="5">'
            '<p class="pl-days" id="calc-say" aria-live="polite"></p></div><div id="calc-out"></div>'
            '<div id="calc-static"><p class="eyebrow">At the listed rate for 5, 10 and 25 people</p>')
    js = (
        '(function(){var R=window.CALC||[],d=document,n=d.getElementById("calc-n"),o=d.getElementById("calc-out"),'
        's=d.getElementById("calc-say"),st=d.getElementById("calc-static"),tm=null,sent=false;'
        'var q=/[?&]people=(\\d{1,4})(?:&|$)/.exec(window.PEOPLE||location.search);if(q)n.value=q[1];'
        'd.getElementById("calc-form").hidden=false;d.getElementById("calc-off").hidden=true;if(st)st.hidden=true;'
        'function m(x){return"$"+(Math.round(x*100)/100).toLocaleString("en-US",{minimumFractionDigits:2,'
        'maximumFractionDigits:2}).replace(".00","")}'
        'function el(t,x){var e=d.createElement(t);if(x!=null)e.textContent=x;return e}'
        'function draw(){var v=n.value.trim(),k=+v;o.textContent="";'
        'if(!/^\\d+$/.test(v)||k<1||k>1000){s.textContent="Type a whole number of people from 1 to 1,000.";return}'
        'var who=k+(k==1?" person":" people");s.textContent="Each plan\'s listed monthly price for "+who+", A to Z by provider (not a ranking).";'
        'var w=el("div"),t=el("table"),h=el("thead"),r=el("tr"),b=el("tbody");w.className="tw";'
        '["Provider: plan","Listed rate",who,"Read on the provider\'s page"].forEach(function(x){var c=el("th",x);c.scope="col";r.appendChild(c)});'
        'h.appendChild(r);t.appendChild(h);R.forEach(function(x){var tr=el("tr"),c=el("th"),td=el("td"),a=el("a",x.d);'
        'if(x.c){var cl=el("a",x.p);cl.href=x.c.replace(/(#.*)?$/,k!==5?"?people="+k+"$1":"$1");c.appendChild(cl);c.appendChild(d.createTextNode(": "+x.l))}else c.textContent=x.p+": "+x.l;'
        'c.scope="row";tr.appendChild(c);tr.appendChild(el("td",m(x.b)+" base + "+m(x.e)+" per person"));'
        'tr.appendChild(el("td",m(x.b+x.e*k)));a.href=x.u;a.rel="noopener";td.appendChild(a);tr.appendChild(td);b.appendChild(tr)});'
        't.appendChild(b);w.appendChild(t);o.appendChild(w);o.appendChild(el("p",' + json.dumps(label) + '))}'
        'n.addEventListener("input",function(){draw();clearTimeout(tm);tm=setTimeout(function(){var k=+n.value;'
        'if(!sent&&k>=1&&k<=1000&&typeof window.gtag==="function"){window.gtag("event","calc_used",{people:k});sent=true}},1500)});draw();addEventListener("pageshow",draw)})();')
    data_js = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return (body.replace("<!--calc-->", tool, 1)
                .replace("<!--/calc-->", f"</div></div>\n<script>window.CALC={data_js};</script>\n<script>{js}</script>", 1))


def cost_per(p):
    """The provider's own lines that name a fee per employee, per person or per worker (its formula, never a total);
    where none does, that is said and its plan lines are shown as they are."""
    n, slug = p["name"], p["slug"]
    for f in ("plan", "pricing_note"):
        hits = [r for r in public_rows(slug, f) if PER_PERSON.search(r["value"])]
        if hits:
            lr = listed_rate_md(p) if f == "plan" else ""
            return (f"These are the lines on {n}'s own pages that name a fee per employee, per person or per worker, as read."
                    + ("" if lr or slug == "paychex" else " This site works out no total from them.") + "\n\n" + "\n\n".join(sourced(r) for r in hits)
                    + ("\n\n" + lr if lr else ""))
    return (f"No line read from {n}'s pages on {long(read_day(slug))} named a fee per employee, per person or per worker. "
            f"What its pages showed for its plans:\n\n" + fact_paragraphs(p, "plan"))


def cost_sources(p):
    """The provider's own pages behind every line on its cost page, each with the day it was read."""
    seen = {}
    for f in COST_FIELDS:
        for r in public_rows(p["slug"], f, False):
            if r["url"].startswith("http"):
                seen.setdefault(r["url"], r["date_read"])
    return "\n".join(f"- [{p['name']}: {short_url(u)}]({u}) (read {long(d)})" for u, d in seen.items())


def starts_list():
    """{{list:starts}}: for every provider whose plan readings show a dollar figure, alphabetical (a list, not a
    ranking), its first such line from the sentence with the figure on, with its source and date, linked to its cost
    page. Providers that showed no dollar price are named after, so the list never reads as complete without them."""
    out, none = [], []
    for p in sorted(PROVIDERS, key=lambda x: x["name"].lower()):
        r = next((x for x in public_rows(p["slug"], "plan") if "$" in x["value"]), None)
        if not r:
            none.append(p["name"])
            continue
        parts = re.split(r"(?<=[.!?])\s+(?=[A-Z'\"])", r["value"])
        i = next((k for k, x in enumerate(parts) if "$" in x), 0)
        name = f"[{p['name']}](/{cost_slug(p['slug'])}/)" if cost_slug(p["slug"]) in HAND else p["name"]
        out.append(f"- **{name}:** {said({**r, 'value': ' '.join(parts[i:])})} Source: {src(r)}, read {long(r['date_read'])}.")
    if none:
        out.append(f"- **No dollar price on the pages this site could read:** {', '.join(none)}.")
    return "\n".join(out)


COST_PARTS = {"lead": cost_lead, "changes": cost_changes, "links": cost_links, "plans": cost_plans, "planheading": cost_planheading, "offers": cost_offers, "notes": cost_notes,
              "setup": cost_setup, "per": cost_per, "sources": cost_sources, "extras": cost_extras,
              "listed": listed_rate_md}  # cite-gap5 12-07: the "At the listed rate" lines near the top


def cost_cta(p):
    """The button on a cost page: the provider's approved, disclosed referral link if links.json has one (the same
    button its other pages get); otherwise a plain link to its own pricing page, labelled as not a referral link."""
    link = LINKS.get(p["slug"])
    r = next((x for f in ("pricing_page", "plan") for x in public_rows(p["slug"], f, False) if x["url"].startswith("http")), None)
    if (link and link.get("approved")) or not r:
        return cta_for(p)
    return {"url": r["url"], "label": f"Open {p['name']}'s own pricing page",
            "note": "This is not a referral link. This site earns nothing if you use it.", "sponsored": False, "key": p["slug"]}


# ---------------------------------------------------------------- tables for hand-written pages
def md_cell(s):
    return s.replace("|", "/").replace("\n", " ")


def ref_link(p, pos):
    """An approved, disclosed referral link for provider p, inline (table cells, fact bullets); '' if it has none.
    Counted like every provider button (data-out); the disclosure goes under the block with ref_notes()."""
    link = LINKS.get(p["slug"])
    if not (link and link.get("approved")):
        return ""
    # press2 helper 2026-12-07: the words were "<X>'s own page (referral link)", right under a fact whose own source
    # link is also <X>'s page, so a reader could not tell which link is the source. It now says what the button on
    # <X>'s pages says (links.json "label"), so the inline link and the button read the same.
    words = link.get("label") or f"{p['name']}'s own page (referral link)"
    # Boardroom 12-09 (FTC proximity): the disclosure sits right beside the link, not under the block or table.
    return (f'<br><a class="ref" href="{html.escape(link["url"])}" rel="sponsored nofollow noopener" target="_blank" data-out="{p["slug"]}" '
            f'data-pos="{pos}">{html.escape(words)}</a> <span class="ref-note">Paid link: {html.escape(p["name"])} may pay this site a fee. '
            f'The facts come from {html.escape(p["name"])}\'s own pages either way.{referee_html(p["slug"])}</span>')


TIMECLOCK = "buddy-punch"          # Z, 2026-12-09: the time clock whose own pages say how its hours reach each payroll provider
TIMECLOCK_HUB = "buddy-punch-payroll-integrations"


def timeclock_md(b, pos="timeclock"):
    """Z, 2026-12-09: on a page about moving to payroll provider b, what the time clock's own help pages say about getting
    hours into b, dated and linked, with its approved and disclosed referral link (counted as data-pos "timeclock").
    '' when its pages state nothing for b, or b is the time clock itself."""
    tc = next((p for p in PROVIDERS if p["slug"] == TIMECLOCK), None)
    bp = next((p for p in PROVIDERS if p["slug"] == b), None)
    rs = tc and bp and b != TIMECLOCK and public_rows(TIMECLOCK, f"payroll_export_{b}")
    if not rs:
        return ""
    inc = public_rows(TIMECLOCK, "payroll_integrations_included")
    out = [f"## Time clock hours into {bp['name']}",
           f"Hours tracked in a time clock have to reach {bp['name']} each pay period. If your team clocks in with "
           f"{tc['name']}, here is what {tc['name']}'s own pages say about that:"]
    out += [sourced(r) for r in rs + inc[:1]]
    link = ref_link(tc, pos)
    if link:
        out.append(link.replace("<br>", "", 1) + ref_notes([TIMECLOCK]))
    out.append(f"Every payroll provider {tc['name']}'s pages name, in one table: "
               f"[Which payroll providers does {tc['name']} connect to?](/{TIMECLOCK_HUB}/)")
    return "\n\n".join(out)


def timeclock_table():
    """Z: the hub page's table, one line per provider, from the time clock's own pages."""
    lines = ["| Payroll provider | What Buddy Punch's own page says | Source |", "|---|---|---|"]
    named = []
    for p in PROVIDERS:
        for r in public_rows(TIMECLOCK, f"payroll_export_{p['slug']}"):
            named.append(p["name"])
            lines.append(f"| {p['name']} | {md_cell(said(r))} | {src(r)}, read {long(r['date_read'])} |")
    quiet = [p["name"] for p in PROVIDERS if p["slug"] != TIMECLOCK and p["name"] not in named]
    return "\n".join(lines) + (f"\n\nNot named on Buddy Punch's integrations pages read {long(max(r['date_read'] for r in public_rows(TIMECLOCK, 'payroll_integrations_included')))}: "
                               + ", ".join(quiet) + "." if quiet else "")


def with_timeclock(body, md):
    """Z: the section goes above Quick answers (else Sources), so the page still ends with its sources."""
    if not md:
        return body
    for h in ("\n## Quick answers", "\n## Sources"):
        if h in body:
            i = body.index(h)
            return body[:i].rstrip() + "\n\n" + md + "\n\n" + body[i:].lstrip("\n")
    return body.rstrip() + "\n\n" + md


def ref_notes(slugs):
    """The disclosure for each referral link shown in a block, in the words links.json holds."""
    return ""   # Boardroom 12-09: each inline link now carries its own disclosure beside it (ref_link)
    names = {p["slug"]: p["name"] for p in PROVIDERS}
    return "".join(f"\n\nReferral link beside {names.get(s, s)}: {LINKS[s]['disclosure']}" for s in dict.fromkeys(slugs))


def field_table(field, head="What its own page said"):
    """| Provider | what its page said | source |  for every provider with a stated value; then one line naming the silent ones."""
    lines = [f"| Provider | {head} | Source |", "|---|---|---|"]
    quiet = []
    for p in PROVIDERS:
        st = rows(p["slug"], field, True)
        if not st:
            quiet.append(p["name"])
            continue
        lines.append(f"| [{p['name']}](/{p['page']}/) | {md_cell(one_line(p, field))} | {srcs(st)}, read {days_long(st)} |")
    out = "\n".join(lines) if len(lines) > 2 else ""
    if quiet:
        out += ("\n\n" if out else "") + "Pages read that did not state this: " + ", ".join(quiet) + "."
    return out


def field_facts(field, with_detail=True):
    """One bullet per provider with what its own pages said for a field, sources linked; then the silent ones named."""
    out, quiet, refs = [], [], []
    for p in PROVIDERS:
        st = rows(p["slug"], field, True)
        if not st and with_detail:
            # a provider that states no figure but says something related: shown in its own words, opening "Not stated."
            st = [r for r in rows(p["slug"], field) if silent(r["value"]) and len(r["value"]) > 70
                  and not r["value"].lower().startswith("could not be read")]
            if st:
                links = ", ".join(dict.fromkeys(src(r) for r in st))
                out.append(f"- **[{p['name']}](/{p['page']}/):** {' '.join(sentence(r['value']) for r in st)} Source: {links}, read {days_long(st)}.")
                continue
        if not st:
            quiet.append(p["name"])
            continue
        seen, links = set(), []
        for r in st:
            if r["url"] not in seen:
                seen.add(r["url"])
                links.append(src(r))
        ref = ref_link(p, f"facts-{field}")
        if ref:
            refs.append(p["slug"])
        out.append(f"- **[{p['name']}](/{p['page']}/):** {one_line(p, field)} Source: {', '.join(links)}, read {days_long(st)}.{ref}")
    text = "\n".join(out)
    if quiet:
        text += ("\n\n" if text else "") + "Providers whose pages did not state this when read: " + ", ".join(quiet) + "."
    return text + ref_notes(refs)


def price_table():
    lines = ["| Provider | Plan and price as its page showed it | Read | Source |", "|---|---|---|---|"]
    refs = []
    for p in PROVIDERS:
        plans = rows(p["slug"], "plan", True)
        ref = ref_link(p, "prices")
        if ref:
            refs.append(p["slug"])
        if not plans:
            pg = (rows(p["slug"], "pricing_page") or [None])[0]
            why = one_line(p, "pricing_note") or "No price was shown on the pages read."
            shown = rows(p["slug"], "pricing_note", True) or [pg]       # dates8 12-08: the day of what the row shows
            lines.append(f"| [{p['name']}](/{p['page']}/) | {md_cell(why)} | {days_long(shown, p['slug'])} | {src(pg) if pg and pg['url'].startswith('http') else ''}{ref} |")
            continue
        for i, r in enumerate(plans):
            lines.append(f"| [{p['name']}](/{p['page']}/) | {md_cell(sentence(r['value']))} | {long(r['date_read'])} | {src(r)}{ref if i == 0 else ''} |")
    return "\n".join(lines) + ref_notes(refs)


def offer_table():
    lines = ["| Provider | Offer its own page stated | Terms it stated | Source |", "|---|---|---|---|"]
    quiet, gone = [], []
    for p in PROVIDERS:
        st = rows(p["slug"], "current_offer", True)
        if not st:
            past = max(ended_rows(p["slug"], "current_offer"), key=lambda r: r["date_read"], default=None)
            if past:        # an offer that was read and has ended is not "no offer was shown" (2026-12-21)
                gone.append(f"{p['name']}'s offer ended on {long(offer_end(past['value'], past['date_read']).isoformat())}, "
                            f"the date its own page gave ({src(past)}, read {long(past['date_read'])}).")
            else:
                quiet.append(p["name"])
            continue
        both = st + rows(p["slug"], "offer_terms", True)
        lines.append(f"| [{p['name']}](/{p['page']}/) | {md_cell(one_line(p, 'current_offer'))} | {md_cell(one_line(p, 'offer_terms')) or 'Not stated'} | {srcs(both)}, read {days_long(both)} |")
    out = "\n".join(lines) if len(lines) > 2 else "No provider read showed an offer for new or switching customers."
    if gone:
        out += "\n\n" + " ".join(gone)
    if quiet:
        out += "\n\nNo offer for new or switching customers was shown on the pages read for: " + ", ".join(quiet) + "."
    return out


def offer_ends(go=False):
    """{{list:offer_ends}} (cite-gap6 12-08: the pages cited for "payroll switch promotions this month" name each offer
    and its end date up top). Each offer still running whose own row states an end date, by that date, in the
    provider's words, linked and dated; ended() drops it the day after, so nothing typed goes stale."""
    out = []
    for p in PROVIDERS:
        for f in ("current_offer", "limited_time_price"):
            days = {e for e, n, _ in out if n == p["name"]}       # a price card repeats an offer already listed with the same end
            for r in rows(p["slug"], f, True):
                e = offer_end(r["value"], r.get("date_read"))
                if e and e not in (days if f == "limited_time_price" else ()):
                    out.append((e, p["name"], {**r, "_slug": p["slug"]}))
    if not out:
        return "No offer read today states an end date."
    # Until 12-23 a second offer of the same company with the same last day was left out: Gusto's three free months stood behind its gift card.
    seen, lines = set(), []
    for e, name, r in sorted(out, key=lambda x: (x[0], x[1].lower(), "gift card" in x[2]["value"], "free" not in x[2]["value"][:30])):
        if (name, e, r["value"][:60]) in seen:
            continue
        seen.add((name, e, r["value"][:60]))
        own = next((f"/{f.stem}/" for f in sorted((ROOT / "content").glob(f"switch-to-{r['_slug']}-before-*.md"))), "") if go else ""      # 12-23: a reader sent by ChatGPT went from here to the offer's terms three times; the question is whether it can still be met
        lines.append(f"- **{name}**, ends {long(e.isoformat())}: {md_cell(said(r))}" + (f" [Can you still make it?]({own})" if own else "") + f" Source: {src(r)}, read {long(r['date_read'])}.")
    return "Offers whose own page states an end date, by that date (not a ranking):\n\n" + "\n".join(lines)


_CHG_DATE = re.compile(r"\b(January|February|March|April|May|June|July|August|September|October|November|December) (\d{1,2})\b|\b(\d{1,2})/(\d{1,2})(?:/\d{2,4})?\b")


def _marks(text):
    """The amounts, percentages and calendar days in a text, in one form: '$49', '70%', (12, 7)."""
    out = {re.sub(r"[\s,]", "", x).rstrip(".") for x in re.findall(r"\$\s?\d[\d,]*(?:\.\d+)?|\d+(?:\.\d+)?%", text)}
    for m in _CHG_DATE.finditer(text):
        out.add((_MONTHS[m[1].lower()], int(m[2])) if m[1] else (int(m[3]), int(m[4])))
    return out


def public_value(v):
    """A past reading as the public price history prints it: our own working notes left out, sentence by sentence."""
    v = re.sub(r"^(?:Confirmed still showing|Still showing|CHANGED from [^:]*): *", "", clean(v))
    v = re.sub(r"\s*\((?:confirmed|read|seen|checked)(?: on)? Dec(?:ember)? \d+\)|, with a countdown \([^)]*\)", "", v)
    if not WORKNOTE.search(v):
        return v.strip()
    return " ".join(s for s in re.split(r"(?:(?<=[.!?])|(?<=[.!?][\"']))\s+(?=[A-Z'\"])", v) if not WORKNOTE.search(s)).strip()


def price_history():
    path = ROOT / "research" / "pricing-history.csv"
    if not path.exists():
        return []
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def change_log():
    """Every real change in a listed price or an offer, newest first. research/price-changes.csv holds one line a change,
    written by whoever compared the provider's page on the two days: date, provider, kind (plan price or offer), before,
    before_read, after, url. Until 2026-12-21 a script made the lines from our own wording: 173 of the 177 it published
    were no change at the provider (kept in the owner's own files). A line stands only when each amount,
    percentage and calendar day in "before" and "after" is in that provider's readings of those two days in
    research/pricing-history.csv; one that fails is left out and named."""
    path = ROOT / "research" / "price-changes.csv"
    if not path.exists():
        return []
    said_on, newest = {}, {}                             # (provider, day) -> the marks of that day's readings
    for r in price_history():
        said_on.setdefault((r["provider"], r["date"]), set()).update(_marks(r["value"]))
        newest[r["provider"]] = max(newest.get(r["provider"], ""), r["date"])
    names = {p["slug"]: p["name"] for p in ALL_PROVIDERS}
    pages = {p["slug"]: p["page"] for p in ALL_PROVIDERS}
    out = []
    with path.open(newline="") as f:
        for r in csv.DictReader(f):
            prov, old, new = r["provider"], r["before"].strip(), r["after"].strip()
            lost = ((_marks(old) - said_on.get((prov, r["before_read"]), set())) if old else set()) | \
                   ((_marks(new) - said_on.get((prov, r["date"]), set())) if new else set())
            if lost:
                print(f"price change left out, {prov} {r['date']}: not in that day's reading: {sorted(map(str, lost))}")
                continue
            cs, last = cost_slug(prov), newest.get(prov)
            out.append({"date_observed": r["date"], "provider": names.get(prov, prov), "provider_slug": prov, "kind": r["kind"],
                        "change": "changed" if old and new else ("no longer shown" if old else "now shown"),
                        "old_value": old or None, "old_value_read": r["before_read"] or None, "new_value": new or None,
                        "source_url": r["url"],
                        # the newest reading still shows the new terms: that reading's day (None: they have changed since)
                        "still_shown_on": last if new and last and _marks(new) and _marks(new) <= said_on.get((prov, last), set()) else None,
                        "switch_page": f"{SITE}{pages[prov]}/" if prov in pages else None,
                        "cost_page": f"{SITE}{cs}/" if (ROOT / "content" / f"{cs}.md").exists() else None})
    out.sort(key=lambda r: (r["provider"].lower(), r["kind"]))      # newest day first; A to Z within a day
    out.sort(key=lambda r: r["date_observed"], reverse=True)
    return out


def _words(n):
    return {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}.get(n, str(n))


def change_summary(short=False):
    """{{changes:summary}}: what the log says in one sentence, true on the day it is built (no full stop);
    {{changes:short}}: the same for the description line."""
    days = sorted({r["date"] for r in price_history()})
    log = change_log()
    plans, offers = [r for r in log if r["kind"] == "plan price"], [r for r in log if r["kind"] == "offer"]
    who = lambda rs: and_list(sorted({r["provider"] for r in rs}, key=str.lower))
    many = lambda k, one: f"{_words(k)} {one}{'s' if k > 1 else ''}"
    a = "No listed plan price changed" if not plans else f"{many(len(plans), 'listed plan price').capitalize()} changed ({who(plans)})"
    if short:
        return (f"{a} at {len(PROVIDERS)} payroll providers since {long(days[0])}. "
                + (f"{many(len(offers), 'offer change').capitalize()}, each with before, after, both days and source." if offers else "Each reading is dated and linked."))
    b = (f"; {many(len(offers), 'offer change')} {'were' if len(offers) > 1 else 'was'} seen, at {who(offers)}" if offers else
         "; no offer changed either" if not plans else "; no offer changed")
    return f"{a} at the {len(PROVIDERS)} US payroll providers this site reads, in its readings from {long(days[0])} to {long(days[-1])}{b}"


def change_line(r):
    """One change as a sentence: what the page shows now, then what it said before and when that was read."""
    before = f" Before (read {long(r['old_value_read'])}): {sentence(r['old_value'])}" if r["old_value"] else ""
    return (f"{long(r['date_observed'])}, {r['provider']}, {r['kind']}: {sentence(r['new_value'] or 'no longer shown')}{before} "
            f"[{r['provider']}'s page]({r['source_url']})")


def history_changes(limit=40):
    """The newest N real changes as a Markdown list ({{changes:N}})."""
    log = change_log()
    if not log:
        return "No change in a listed price or an offer has been seen yet."
    return "\n".join(f"- {change_line(r)}" for r in log[:limit])


def change_table(limit=None):
    """{{changelog}} / {{changelog:N}}: the change log as a table, newest first. Internal links only (the provider's
    switch and cost pages) and the provider's own page as the source; no referral link."""
    rows_ = change_log()
    if not rows_:
        return "No change has been logged yet."
    total = len(rows_)
    if limit is not None:
        rows_ = rows_[:limit]
    out = ["| Seen on | Provider | What | Before | After | Source |", "|---|---|---|---|---|---|"]
    for r in rows_:
        who = f"[{r['provider']}]({r['switch_page'].replace(SITE, '/')})" if r["switch_page"] else r["provider"]
        if r["cost_page"]:
            who += f" ([price page]({r['cost_page'].replace(SITE, '/')}))"
        still = f" Still shown when read {long(r['still_shown_on'])}." if r["still_shown_on"] else ""
        before = f"{md_cell(sentence(r['old_value']))} Read {long(r['old_value_read'])}." if r["old_value"] else "Not shown."
        out.append(f"| {long(r['date_observed'])} | {who} | {r['kind'].capitalize()} | {before} "
                   f"| {md_cell(sentence(r['new_value'])) if r['new_value'] else 'No longer shown.'}{still} "
                   f"| [{r['provider']}'s page]({r['source_url']}) |")
    if limit is not None and total > limit:
        out.append(f"\nShowing the {limit} most recent of {total} changes. All {total} are in the [full change log (CSV)]({SITE}data/price-changes.csv).")
    return "\n".join(out)


def provider_list():
    out = []
    for p in PROVIDERS:
        out.append(f"- [How do I switch to {p['name']}, and what does it need from my old provider?](/{p['page']}/)")
    return "\n".join(out)


def is_jan1_cutoff(value):
    """A jan1_cutoff reading counts as a cutoff for a January 1 start only when it states one: words of a deadline
    ("no later than", "deadline", "cutoff", "sign up by"), not a row that says there is none ("No date stated", "No
    Rippling sign-up deadline"), and not an offer's end date (Gusto's January 31, 2027 date ends a migration support
    offer, a month after January 1). Operator, 2026-12-14: the count said 5 of 19 and named Gusto's offer date."""
    v = value.strip()
    if re.match(r"(?i)(?:no|not|none)\b", v) or re.search(r"(?i)\boffer|migration support|promotion|\bfree\b", v):
        return False
    return bool(re.search(r"(?i)no later than|deadline|cutoff|sign up by", v))


def counts():
    priced = [p for p in PROVIDERS if any("$" in r["value"] for r in rows(p["slug"], "plan", True))]
    cut = [p for p in PROVIDERS if any(is_jan1_cutoff(r["value"]) for r in rows(p["slug"], "jan1_cutoff", True))]
    # a provider counts only when its first time_stated reading gives a time (rows that open "No overall time",
    # "No fixed duration" or "No payroll-only setup time" say the page gave none)
    no_time = ("no overall", "no fixed", "no payroll-only")
    timed = [p for p in PROVIDERS if (lambda rs: bool(rs) and not silent(rs[0]["value"])
                                      and not rs[0]["value"].strip().lower().startswith(no_time))(rows(p["slug"], "time_stated"))]
    # the sentence reads "On {{n:day}}, N of ... stated an offer": count the offers running on that day, not on the build day
    newest = date.fromisoformat(max(read_day(p["slug"]) for p in PROVIDERS)) if PROVIDERS else TODAY
    offers = [p for p in PROVIDERS if any(not silent(r["value"]) and (offer_end(r["value"], r["date_read"]) or newest) >= newest
                                          for r in FACTS.get(p["slug"], {}).get("current_offer", []))]
    mid = [p for p in PROVIDERS if rows(p["slug"], "mid_year_mid_quarter", True)]
    w2 = [p for p in PROVIDERS if rows(p["slug"], "w2_and_tax_forms", True)]
    return {"n": len(PROVIDERS), "priced": len(priced), "unpriced": len(PROVIDERS) - len(priced), "cutoff": len(cut),
            "timed": len(timed), "offers": len(offers), "mid": len(mid), "w2": len(w2),
            "names": ", ".join(p["name"] for p in PROVIDERS),
            # calculator helper 12-07: {{n:unpriced_names}}, the providers behind {{n:unpriced}}, A to Z
            "cutoff_names": and_list([p["name"] for p in cut]) if cut else "none",
            "unpriced_names": and_list(sorted((p["name"] for p in PROVIDERS if p not in priced), key=str.lower)),
            "day": long(max(read_day(p["slug"]) for p in PROVIDERS)) if PROVIDERS else "",
            # 2026-12-14: the newest of the plan lines {{range:listed}} and the calculator use; "On {{n:day}}" put the
            # site's newest reading (any page) in front of price readings that were older
            "priceday": long(max((r["date_read"] for p in PROVIDERS for r, *_ in listed_rates(p["slug"])), default="")) if PROVIDERS and any(listed_rates(p["slug"]) for p in PROVIDERS) else "",
            "year": max(read_day(p["slug"]) for p in PROVIDERS)[:4] if PROVIDERS else "",
            # "December 2026": the month and year of the newest reading, for search titles and descriptions of dated pages
            "month": re.sub(r" \d+,", "", long(max(read_day(p["slug"]) for p in PROVIDERS))) if PROVIDERS else ""}



# ---------------------------------------------------------------- the count to January 1 (operator, 2026-12-14)
# The January 1 page typed "Counted from December 9, 2026, there are 23 calendar days ... and 15 business days"; five
# days later a stranger still read 23 and 15, and two providers "fit with no day to spare" that no longer fit. The count
# is now worked out on every build from the build day, and the fit column from the same count, so nothing typed can go
# stale (check.py fails a typed count). Business days are Monday to Friday less the Federal Reserve Banks' holidays
# (federalreserve.gov/aboutthefed/k8.htm, read 2026-12-14): a Sunday holiday is kept on the Monday; a Saturday one closes
# nothing. The same list keeps the handoff box's dates off holidays.
BANK_HOLIDAYS = ("2026-01-01", "2026-01-19", "2026-02-16", "2026-05-25", "2026-06-19", "2026-09-07", "2026-10-12",
                 "2026-11-11", "2026-11-26", "2026-12-25",
                 "2027-01-01", "2027-01-18", "2027-02-15", "2027-05-31", "2027-07-05", "2027-09-06", "2027-10-11",
                 "2027-11-11", "2027-11-25",
                 "2028-01-17", "2028-02-21", "2028-05-29", "2028-06-19", "2028-07-04", "2028-09-04", "2028-10-09",
                 "2028-11-23", "2028-12-25")
JAN1 = date(2027, 1, 1)     # the start every January 1 page is about; when it has passed, the tokens say so


def business_days(after, upto):
    """Weekdays after `after`, up to and including `upto`, bank holidays off."""
    n, d = 0, after
    while d < upto:
        d += timedelta(days=1)
        n += d.weekday() < 5 and d.isoformat() not in BANK_HOLIDAYS
    return n


def sent_day(payday, n):
    """The day n business days before a payday: the last day to send payroll when the company asks for n."""
    while n > 0:
        payday -= timedelta(days=1)
        n -= payday.weekday() < 5 and payday.isoformat() not in BANK_HOLIDAYS
    return payday


def jan1_left():
    """(calendar days, business days) from the build day to JAN1; business days run to December 31."""
    return (JAN1 - TODAY).days, business_days(TODAY, JAN1 - timedelta(days=1))


def payday_left():
    """(the next of the Friday paydays January 8 and 15, 2027, calendar days to it, business days before it), from the build day.
    January 1 is a bank holiday: a count to it said No where the payday table said there was still time (2026-12-21)."""
    d = next((x for x in (date(2027, 1, 8), date(2027, 1, 15)) if x > TODAY), date(2027, 1, 15))
    return d, (d - TODAY).days, business_days(TODAY, d - timedelta(days=1))


def payday_token(arg):
    """{{p1:day}} the payday counted to ("January 8"); {{p1:cal}} calendar days to it; {{p1:bd}} business days before it."""
    d, cal, bd = payday_left()
    out = {"day": d.strftime("%B %-d"), "cal": str(max(cal, 0)), "bd": str(max(bd, 0)), "from": long(TODAY.isoformat())}
    if arg not in out:
        raise SystemExit(f"{{{{p1:{arg}}}}}: unknown part")
    return out[arg]


def jan1_token(arg):
    """{{j1:from}} the build day; {{j1:cal}} calendar days to JAN1; {{j1:bd}} business days; {{j1:first}} the first of
    those business days; {{j1:off}} the bank holidays inside them, or 'no bank holiday'."""
    cal, bd = jan1_left()
    days = [TODAY + timedelta(days=i) for i in range(1, max(cal, 0))]
    work = [d for d in days if d.weekday() < 5 and d.isoformat() not in BANK_HOLIDAYS]
    off = [d for d in days if d.weekday() < 5 and d.isoformat() in BANK_HOLIDAYS]
    out = {"from": long(TODAY.isoformat()), "cal": str(cal), "bd": str(bd),
           "first": work[0].strftime("%B %-d") if work else "",
           "off": " and ".join(d.strftime("%B %-d") for d in off) or "no bank holiday"}
    # notice periods (ADP RUN to Gusto worked example, 12-14): {{j1:end30}} the earliest day an agreement with 30 days'
    # written notice can end if notice goes today; {{j1:by30}} the last day notice could go to end by January 1;
    # {{j1:past30}} how far past January 1 that end falls, in words.
    m = re.fullmatch(r"(end|by|past)(\d+)", arg)
    if m:
        n = int(m.group(2)); end = TODAY + timedelta(days=n); by = JAN1 - timedelta(days=n)
        if m.group(1) == "end":
            return long(end.isoformat())
        if m.group(1) == "by":
            return long(by.isoformat())
        over = (end - JAN1).days
        return (f"{over} calendar day{'s' if over != 1 else ''} after January 1, 2027" if over > 0
                else "on or before January 1, 2027")
    if arg not in out:
        raise SystemExit(f"{{{{j1:{arg}}}}}: unknown part")
    return out[arg]


def jan1_fit(spec, to=None):
    """{{j1fit:<short>,<long>}}: does each end of a provider's own stated setup time fit in the days left to JAN1? An end
    is '<n>d' (calendar days), '<n>bd' (business days), '?' (stated with no number) or '-' (not stated). Worked out from
    the same count as {{j1:cal}} and {{j1:bd}}, so the column and the sentence above it cannot disagree."""
    end, cal, bd = to or (JAN1, *jan1_left())      # {{p1fit:...}} is the same question for the payday in payday_left()
    if cal <= 0:
        return f"{long(end.isoformat())} has passed"
    ends = [x.strip() for x in spec.split(",")]
    if len(ends) == 3 and re.fullmatch(r"s\d", ends[2]):       # "s4": its time runs to the first payroll run, sent four business days before the payday (2026-12-22)
        run = sent_day(end, int(ends.pop()[1:]))
        cal, bd = (run - TODAY).days, business_days(TODAY, run - timedelta(days=1))
    if len(ends) != 2 or not all(re.fullmatch(r"\d+b?d|\?|-", x) for x in ends):
        raise SystemExit(f"{{{{j1fit:{spec}}}}}: needs two ends, each <n>d, <n>bd, ? or -, and s<n> when its time runs to the day payroll is sent")
    def fits(x):
        n = int(re.match(r"\d+", x).group(0))
        return n <= (bd if x.endswith("bd") else cal)
    def spare(x):
        n = int(re.match(r"\d+", x).group(0))
        return n == (bd if x.endswith("bd") else cal)
    num = [x not in ("?", "-") for x in ends]
    s, l = ends
    if all(num):
        if fits(s) and fits(l):
            return "Yes at both ends" + (f", with no {'business ' if l.endswith('bd') else ''}day to spare at the long end" if spare(l) else "")
        return "Short end yes; long end no" if fits(s) else "No"
    if num[0]:
        tail = "; long end not a number" if l == "?" else ""
        return ("Short end yes" + tail) if fits(s) else "No"     # the shortest time does not fit, so nothing does
    if num[1]:
        return "Yes" if fits(l) else "No"
    return "No number to compare"

# {{when:2026-12-25..2026-12-31|words}}: the words show only on builds inside those days (either end may be left out), so a
# sentence about an offer or a deadline is written once, ahead of time, and changes by itself (2026-12-21).
_WHEN = re.compile(r"\{\{when:(\d{4}-\d\d-\d\d)?\.\.(\d{4}-\d\d-\d\d)?\|((?:[^{}]|\{\{[^{}]*\}\}|\{#[a-z0-9-]+\})*)\}\}")


def _when(m):
    a, b, words = m.groups()
    return words if (not a or date.fromisoformat(a) <= TODAY) and (not b or TODAY <= date.fromisoformat(b)) else ""


def expand(body, pages_by_type):
    c = counts()
    for _ in range(2):                                            # twice: a dated piece may stand inside a dated section
        body = _WHEN.sub(_when, body)
    def tok(m):
        kind, _, arg = m.group(1).partition(":")
        if kind == "table" and arg == "prices":
            return price_table()
        if kind == "table" and arg == "listed":
            return listed_table()
        if kind == "range" and arg == "listed":
            return listed_range()
        if kind == "one":                                         # one employee, the lowest listed price first
            return one_token(arg)
        if kind == "mybill" and arg == "lead":                    # the listed range for five people, above the box that takes the reader's own bill
            return my_bill_lead()
        if kind == "firstyear" and arg == "lead":                 # the first 12 months for five people, above the table that takes the reader's own number
            return first_year_lead()
        if kind == "bill":                                        # {{bill:adp}}: what a cost page works out for its reader
            return bill_sentence(arg)
        if kind == "table" and arg == "offers":
            return offer_table()
        if kind == "table":
            return field_table(arg)
        if kind == "facts":
            return field_facts(arg)
        if kind == "stated":
            return field_facts(arg, False)
        if kind == "changes":
            return change_summary(arg == "short") if arg in ("summary", "short") else history_changes(int(arg) if arg.isdigit() else 40)
        if kind == "changelog":
            return change_table(int(arg) if arg and arg.isdigit() else None)
        if kind == "list" and arg == "providers":
            return provider_list()
        if kind == "list" and arg in ("questions", "pairs"):      # B: the switch-from-<a>-to-<b> pages are their own list
            return "\n".join(f"- [{q['title']}](/{q['slug']}/)" for q in pages_by_type.get("question", [])
                             if (q["slug"] in PAIRS or q["slug"] in VS) == (arg == "pairs") and q["slug"] not in COSTS
                             and not is_noindex(q)       # the home page does not send a first crawl into noindex pages
                             and (arg == "pairs" or q["slug"] not in BASICS))
        if kind == "list" and arg == "basics":                    # L: the payroll-basics pages are their own list
            return "\n".join(f"- [{q['title']}](/{q['slug']}/)" for q in pages_by_type.get("question", []) if q["slug"] in BASICS)
        if kind == "list" and arg == "costs":                     # J: the <provider>-payroll-cost pages are their own list
            return "\n".join(f"- [{q['title']}](/{q['slug']}/)" for q in pages_by_type.get("question", []) if q["slug"] in COSTS)
        if kind == "list" and arg == "offer_ends":                # cite-gap6 12-08: running offers by stated end date
            return offer_ends()
        if kind == "list" and arg == "offer_ends_go":             # the same with the way to this site's page on that offer
            return offer_ends(True)
        if kind == "list" and arg == "starts":                    # K: each priced provider's first dollar line, A to Z
            return starts_list()
        if kind == "cost":
            # ONE provider's price page: {{cost:<provider-slug>,<part>}}, parts in COST_PARTS. A misspelt provider or
            # part stops the build, for the same reason as {{pfacts}} below.
            slug, _, part = (x.strip() for x in arg.partition(","))
            p = next((x for x in PROVIDERS if x["slug"] == slug), None)
            if not p or part not in COST_PARTS:
                raise SystemExit(f"{m.group(0)}: needs the slug of a provider that has been read and one of {', '.join(COST_PARTS)}")
            return COST_PARTS[part](p)
        if kind == "n":
            return str(c[arg])
        if kind == "j1":
            return jan1_token(arg)
        if kind == "j1fit":
            return jan1_fit(arg)
        if kind == "p1":
            return payday_token(arg)
        if kind == "p1fit":
            return jan1_fit(arg, payday_left())
        if kind == "jan":
            return jan_token(arg)
        if kind == "site":
            return SITE
        if kind == "sites":
            return sites_token(arg)
        if kind == "official":
            key, _, i = arg.partition(",")
            if not official(key.strip(), int(i or 0)):   # 12-08: a missing row printed nothing (Jan 1 page step 1, 12-07 to 12-08)
                raise SystemExit(f"{m.group(0)}: no such row in research/official.csv")
            return official_line(key.strip(), int(i or 0))
        if kind == "oday":
            # {{oday:<question>,<i>}}: the day that official row was read, so an opening's date follows the reading
            # instead of being typed. A missing row stops the build rather than printing a wrong date.
            key, _, i = arg.partition(",")
            r = official(key.strip(), int(i or 0))
            if not r:
                raise SystemExit(f"{m.group(0)}: no such row in research/official.csv")
            return long(r["date_read"])
        if kind in ("pfacts", "pday", "purl"):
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
            first = (rows(slug, field, True) or ended_rows(slug, field) or rows(slug, field) or [{}])[0]
            if kind == "purl":
                return first.get("url") or SITE
            return long(first.get("date_read") or read_day(slug))
        if kind == "planner":
            return planner_md()
        if kind == "calc":                                        # /payroll-cost-calculator/: {{calc}} and {{calc:missing}}
            return calc_missing() if arg == "missing" else calc_md()
        raise SystemExit(f"unknown token {m.group(0)}")
    return re.sub(r"\{\{([^}]+)\}\}", tok, body)


# ---------------------------------------------------------------- the switch planner (/switch-planner/)
def planner_md():
    """{{planner}}: each provider's own readings on switch time, alphabetical, as a plain list (what a reader without
    JavaScript, the Markdown copy and check.py see), between two markers that planner_html() turns into the tool."""
    out = []
    for r in make_planner.planner():
        said = " ".join(f"{sentence(s['value'])} Source: {src(s)}, read {long(s['date_read'])}"
                        + (" (seen only through a page summary, not confirmed in the page's own text)" if s.get("summary_only") else "")
                        + "." for s in r["stated"])
        out.append(f"- **[{r['name']}](/{r['page']}/):** {said or 'Its pages read did not state a time.'}")
    return "<!--planner-->\n\n" + "\n".join(out) + "\n\n<!--/planner-->"


def planner_html(body):
    """After markdown: the static list goes inside <div id="planner">, followed by the data and planner.js."""
    if "<!--planner-->" not in body:
        return body
    rows_ = [{k: v for k, v in r.items() if k != "max_days_basis"} for r in make_planner.planner()]
    cta = {p["slug"]: {k: c[k] for k in ("url", "label", "note", "sponsored")} for p in PROVIDERS for c in [cta_for(p)] if c}
    for k in cta:       # the condition beside the paid link (12-22); the planner writes its note as plain text
        cta[k]["note"] = f"{cta[k]['note']} {referee_limit(k, links=False)}".strip()
    js = lambda x: json.dumps(x, ensure_ascii=False).replace("</", "<\\/")
    note = '<p class="pl-note">Turn on JavaScript to compare against your date; the stated times are below.</p>'
    return (body.replace("<!--planner-->", f'<div id="planner" class="pl">{note}', 1)
                .replace("<!--/planner-->", f"</div>\n<script>window.PLANNER={js(rows_)};window.PLANNER_CTA={js(cta)};window.PLANNER_HOL={js(list(BANK_HOLIDAYS))};</script>"
                         f'<script src="{BASE}planner.js?v={JS_V}" defer></script>', 1))


# ---------------------------------------------------------------- the date-and-cost box (2026-12-21)
# Assistants quote these pages and few readers come through, because the answer is whole without the page. The box works
# out the reader's own dates and price from the planner's and the calculator's readings, and the sentence under the opening
# (also in the Markdown copy) says so, because an assistant repeats words, not a tool. Neutral: A to Z, no partner link.
# The five pages were the most linked by assistants 12-15..12-21 with no running test on them. Undo: empty SWITCHBOX.
SWITCHBOX = ("switch-to-rippling", "offers", "do-payroll-providers-charge-a-setup-fee-to-switch",
             "who-does-the-setup-when-switching-payroll-providers", "cancel-adp-payroll",
             "payroll-provider-switching-checklist", "switch-payroll-providers-in-first-quarter",   # two more, 12-21 evening: Google still held both
             "switch-to-paychex")                    # 12-22: with the price changes, the page ChatGPT opened most for a person in 7 days (3 times)
SWITCHBOX_MD = ("**Your own dates and cost:** with JavaScript on, this page shows which providers' stated switch times fit "
                "before the first payday you pick, and what the listed plans come to a month for the number of people you pay. "
                "Both tools also have pages of their own: the [switch planner](/switch-planner/) and the "
                "[payroll cost calculator](/payroll-cost-calculator/).")
SWITCHBOX_LEAVE = ("**Before the last day with the old provider:** [which reports to download](/what-reports-do-i-need-from-my-old-payroll-provider/) "
                   "and [each provider's own list of steps](/payroll-provider-switching-checklist/).")


def with_switchbox(body, slug=""):
    """The sentence, between two markers that switchbox_split() turns into the box, right after the opening paragraph."""
    head, gap, rest = body.partition("\n\n")
    leave = SWITCHBOX_LEAVE
    if slug == "payroll-provider-switching-checklist":          # no link from the checklist to itself
        leave = leave.replace("[each provider's own list of steps](/payroll-provider-switching-checklist/)", "each provider's own list of steps, below")
    return f"{head}\n\n<!--switchbox-->\n\n{SWITCHBOX_MD}\n\n{leave}\n\n<!--/switchbox-->\n\n{rest}" if gap else body


def switchbox_data():
    times = [{"n": r["name"], "p": r["page"], "d": r["max_days"], "b": r.get("lead_bd")}
             for r in sorted(make_planner.planner(), key=lambda x: x["name"].lower()) if r.get("max_days") is not None]
    rates = [[b, e] for p in PROVIDERS for _, _, b, e, _ in listed_rates(p["slug"])]
    return {"k": len(PROVIDERS), "t": times, "r": rates, "h": list(BANK_HOLIDAYS)}


def switchbox_split(body):
    """(body without the box, the box). page_html() puts the box after the page's top button."""
    m = re.search(r"<!--switchbox-->(.*?)<!--/switchbox-->\s*", body, re.S)
    if not m:
        return body, ""
    data = json.dumps(switchbox_data(), ensure_ascii=False).replace("</", "<\\/")
    tool, _, leave = m.group(1).strip().partition("</p>")       # the leaving line shows with the box and without it
    box = (f'<section class="pl sb" id="your-dates" aria-label="Your own dates and cost"><div id="sb-off">{tool}</p></div>'
           '<div id="sb-on" class="sb-on" hidden><div class="sb-col"><p class="eyebrow">Your own dates</p>'
           '<label for="sb-date">First payday with the new provider</label><input type="date" id="sb-date">'
           '<p class="sb-q" id="sb-q">Or the start of a quarter:</p><div class="sb-a" id="sb-when" aria-live="polite"></div>'
           f'<a class="btn btn--sec" id="sb-go-when" href="{BASE}switch-planner/">What each provider says</a></div>'
           '<div class="sb-col"><p class="eyebrow">Your own cost</p>'
           '<label for="sb-n">People you pay in a month</label>'
           '<input id="sb-n" type="number" inputmode="numeric" min="1" max="1000" step="1" value="5">'
           '<div class="sb-a" id="sb-cost" aria-live="polite"></div>'
           f'<a class="btn btn--sec" id="sb-go-cost" href="{BASE}payroll-cost-calculator/">Each plan\'s price</a></div></div>'
           + leave.strip().replace("<p>", '<p class="sb-x">', 1) + '</section>\n'
           f'<script>window.SB={data};</script><script src="{BASE}switchbox.js?v={SB_V}" defer></script>\n')
    return body[:m.start()] + body[m.end():], box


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


def howto_steps(body):
    """AI desk 2026-12-09: the numbered steps under a '## <A> to <B>, in order, from both providers' own pages' heading
    (the shape Gemini cites on the Rippling pairs), as (heading, [(step name, step text)]). Nothing else is claimed."""
    # the heading ends with its own line (2026-12-22: re.S had let it run from an earlier heading into a table)
    m = re.search(r"^## ([^\n]+?in order,? from (?:both providers'|their) own pages)[ \t]*(?:\{#[\w-]+\})?[ \t]*\n(.*?)(?=^## |\Z)", body, re.S | re.M)
    if not m:
        return None, []
    steps = re.findall(r"^\d+\. \*\*(.+?)\*\*\s*(.+)$", m.group(2), re.M)
    if not steps:
        # Table format: | Step name | Whose page | What it said |
        rows = re.findall(r"^\| ([^|]+?) \| [^|]+ \| ([^|]+?) \|$", m.group(2), re.M)
        steps = [(n.strip(), t.strip()) for n, t in rows if not re.match(r"[-:]+", n.strip())]
    return m.group(1).strip(), [(plain(n).rstrip("."), plain(t)) for n, t in steps]


def plain(md):
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", md)
    t = re.sub(r"[*_`#>]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def all_pages():
    hand = [parse(p) for p in sorted((ROOT / "content").glob("*.md"))]
    HAND.clear()                    # B: the provider pages link the hand-written pages, so those are known first
    PAIRS.clear()
    VS.clear()
    COSTS.clear()
    BASICS.clear()
    for pg in hand:
        if pg.get("group") == "basics":
            BASICS.add(pg["slug"])
            pg.setdefault("crumb", BASICS_HEAD)
        if "{{" not in pg["title"]:
            HAND[pg["slug"]] = pg["title"]
        if cost_of(pg["slug"]):     # J: one provider's price on its own page
            COSTS[pg["slug"]] = pg["cost"] = cost_of(pg["slug"])
            pg.setdefault("crumb", COST_HEAD)
        if pair_of(pg["slug"]):
            PAIRS[pg["slug"]] = pg["pair"] = pair_of(pg["slug"])
            pg.setdefault("crumb", PAIR_HEAD)
            pa, pb = pg["pair"]
            own = pair_only_md(pa, pb)
            if own and "\n## Leaving " in pg["body"]:
                pg["body"] = pg["body"].replace("\n## Leaving ", "\n" + own + "## Leaving ", 1)
            if not own and not (LINKS.get(pb, {}).get("approved") and pa in PARTNER_PAIR_FROM) \
                    and (not pg.get("handoff_checked") or handoff_problem(pg, pa, pb)):   # W: a checked handoff section
                pg["noindex"] = "true"
        if vs_of(pg["slug"]):
            VS[pg["slug"]] = pg["vs"] = vs_of(pg["slug"])
            pg.setdefault("crumb", PAIR_HEAD)
    for pg in hand:                 # P: once every hand-written page is known (the slim pages link them by title)
        pg["body"] = slim_repeats(pg["slug"], pg["body"])[0]       # U: the shared sentences in their short form
        if pg.get("cost") in BILL:                                 # the box adds up too
            pg["body"] = pg["body"].replace('Its only sums are the labelled "At the listed rate" lines (', 'Its only sums are in the box at the top and in the labelled "At the listed rate" lines (', 1)
        if pg.get("pair"):
            pg["body"] = slim_pair(pg["body"], *pg["pair"])
        if pg.get("vs"):
            pg["body"] = slim_vs(pg["body"], *pg["vs"])
    prov = [provider_page(p) for p in PROVIDERS if FACTS.get(p["slug"])]
    by_type = {}
    for pg in hand + prov:
        by_type.setdefault(pg["type"], []).append(pg)
    newest = counts()["day"] and max(read_day(p["slug"]) for p in PROVIDERS)
    for pg in hand:
        if "{{" in pg["body"] and newest and pg.get("dated") == "reading":
            pg["checked"] = newest
        if pg["slug"] == "index" and PAIRS and "{{list:pairs}}" not in pg["body"]:
            # B: the home page lists the switch-from-<a>-to-<b> pages in their own group, right after the questions
            pg["body"] = pg["body"].replace("{{list:questions}}", "{{list:questions}}\n\n## " + PAIR_HEAD + " {#pairs}\n\n{{list:pairs}}", 1)
        pg["body"] = pg["body"].replace("{{timeclock_table}}", timeclock_table()).replace("{{referral_links}}", referral_links_md()).replace("{{earns_today}}", earns_today_md()).replace("{{earns_short}}", earns_short_md())
        pg["body"] = expand(pg["body"], by_type)
        if pg.get("pair"):          # the joining provider's button: its approved referral link from links.json, else its own page
            pg["cta"] = cta_for(next(p for p in PROVIDERS if p["slug"] == pg["pair"][1]))
            # N, 2026-12-06 review: when the joining provider has no approved link, the reader leaving <a> may still be
            # choosing, so a second button opens this site's <a>-to-<approved> page (a page here, not a referral link;
            # that page carries the disclosed button). Counted apart as data-out "<approved>-pair".
            pa = next(p for p in PROVIDERS if p["slug"] == pg["pair"][0])
            for ap in (p for p in PROVIDERS if LINKS.get(p["slug"], {}).get("approved")):
                other = f"switch-from-{pa['slug']}-to-{ap['slug']}"
                if pg["cta"] and not pg["cta"]["sponsored"] and ap["slug"] not in pg["pair"] and other in {h["slug"] for h in hand}:
                    pg["cta2"] = {"url": f"{SITE}{other}/", "label": f"Still choosing? {pa['name']} to {ap['name']}, from their own pages",
                                  "note": f"A page on this site, not a referral link. Its {ap['name']} button is a referral link and says so.",
                                  "sponsored": False, "key": f"{ap['slug']}-pair"}
                    break
        # H, changed 2026-12-05: a switch-from-<a>-to-<b> page carries its own ordered table (handoff_md), not the
        # same-topic table, which stays on the <a>-vs-<b> pages.
        if pg.get("vs"):            # an <a>-vs-<b> page: the same table with no direction; the button of whichever of the
            vp = [next(p for p in PROVIDERS if p["slug"] == s) for s in pg["vs"]]   # two has an approved, disclosed link
            pg["cta"] = cta_for(next((p for p in vp if LINKS.get(p["slug"], {}).get("approved")), vp[0]))
            if pg["cta"]:           # the other provider gets a button too: a plain link to its own pricing page
                pg["cta2"] = cost_cta(next(p for p in vp if p["slug"] != pg["cta"]["key"]))
            pg["body"] = with_pair_table(pg["body"], pg["vs"], sides=("", ""))
        if pg.get("cost"):          # J: the provider's approved, disclosed referral link, else its own pricing page
            pg["cta"] = cost_cta(next(p for p in PROVIDERS if p["slug"] == pg["cost"]))
            # J2, citation-to-click expert 2026-12-15: assistants quote a cost page's prices whole, so nobody needs to
            # click; the calculator (your own headcount and plan) is what an answer cannot carry, and no cost page linked it.
            if not pg.get("cta2") and "payroll-cost-calculator" in HAND and pg["cost"] not in BILL:     # the bill box does this on the page itself
                pg["cta2"] = {"url": f"{SITE}payroll-cost-calculator/", "label": "Work out your own monthly cost (free calculator)",
                              "note": "A page on this site, not a referral link: put in your headcount and see each provider's published price for it.",
                              "sponsored": False, "key": "calculator"}
                if not any("$" in r["value"] for r in public_rows(pg["cost"], "plan")):     # no price listed at all: the reader's own bill is the only one there is
                    who = next(p for p in PROVIDERS if p["slug"] == pg["cost"])["name"]
                    pg["cta2"] |= {"url": f"{SITE}payroll-price-changes/#my-bill", "label": f"Set your {who} bill next to {_words(len(bill_others('')))} listed prices",
                                   "note": f"A box on this site, not a referral link: type what {who} charges you a month and how many people you pay. The amount stays in your browser.",
                                   "key": "my-bill"}
        if pg["slug"].endswith("-payroll-fees") or pg["slug"].endswith("-fees"):   # M: a fees page carries its provider's button too
            fp = next((p for p in PROVIDERS if pg["slug"] in (f"{p['slug']}-fees", f"{p['slug']}-payroll-fees")), None)
            if fp:
                pg["cta"] = cost_cta(fp)
        # Q, press helper 2026-12-07: a cancel-<x> page (the site's most-seen pages in search) had no button, and the
        # <x>-to-<approved> page was buried in a list or missing. It now opens that page here under the opening (a page
        # on this site, not a referral link; that page carries the disclosed button). Counted as "<approved>-pair".
        cm = re.fullmatch(r"cancel-(.+?)(?:-payroll)?", pg["slug"])
        px = cm and next((p for p in PROVIDERS if p["slug"] in (cm.group(1), cm.group(1) + "-payroll")), None)
        # Demo test, owner 2026-12-16 (Dom's goal of that day): a cancel page with "demo: <slug>" in its front matter
        # carries that provider's disclosed referral button first (exactly as links.json issues it) and, second, this
        # site's page on moving from the provider being left to it (the pair page if it is in search, else its
        # switch-to page). Started on Paycor, Paychex and Paylocity, where search visitors already land.
        dp = pg.get("demo") and next((p for p in PROVIDERS if p["slug"] == pg["demo"]), None)
        if px and dp and not pg.get("cta") and LINKS.get(dp["slug"], {}).get("approved") and dp["slug"] != px["slug"]:
            pg["cta"] = cta_for(dp)
            pair = f"switch-from-{px['slug']}-to-{dp['slug']}"
            inside = any(h["slug"] == pair and not is_noindex(h) for h in hand)
            pg["cta2"] = {"url": f"{SITE}{pair if inside else dp['page']}/",
                          "label": f"Leaving {px['name']}? How a move to {dp['name']} works, from its own pages",
                          "note": f"A page on this site, not a referral link. Its {dp['name']} button is a referral link and says so.",
                          "sponsored": False, "key": f"{dp['slug']}-{'pair' if inside else 'to'}"}
        if px and not pg.get("cta"):
            for ap in (p for p in PROVIDERS if LINKS.get(p["slug"], {}).get("approved")):
                other = f"switch-from-{px['slug']}-to-{ap['slug']}"
                if ap["slug"] != px["slug"] and any(h["slug"] == other and not is_noindex(h) for h in hand):
                    pg["cta"] = {"url": f"{SITE}{other}/", "label": f"Leaving {px['name']}? {px['name']} to {ap['name']}, in order, from their own pages",
                                 "note": f"A page on this site, not a referral link. Its {ap['name']} button is a referral link and says so.",
                                 "sponsored": False, "key": f"{ap['slug']}-pair"}
                    break
            # press2 helper 2026-12-07: 11 cancel pages (Justworks, OnPay, Patriot, Square, Deel, Paylocity: 27 impressions
            # in Search Console 11-09 to 12-07, position 5-16) had no button because their <x>-to-<approved> page is noindex or missing. They now
            # open the approved provider's own switch-to page here, as the switch-to-<x> pages do (block T). Never on the
            # approved provider's own cancel page. Counted as "<approved>-to".
            ap = next((p for p in PROVIDERS if LINKS.get(p["slug"], {}).get("approved")), None)
            if not pg.get("cta") and ap and ap["slug"] != px["slug"] and ap.get("page"):
                pg["cta"] = {"url": f"{SITE}{ap['page']}/", "label": f"Leaving {px['name']}? How a switch to {ap['name']} works, from its own pages",
                             "note": f"A page on this site, not a referral link. Its {ap['name']} button is a referral link and says so.",
                             "sponsored": False, "key": f"{ap['slug']}-to"}
        # Until January (owner, 2026-12-22): "The only company it names to go to is Gusto ... felt like a Gusto ad" (a reader of the QuickBooks page). The first
        # way on is the table of six, the partner's own button comes second. The demo test of 12-16 (Paycor, Paychex, Paylocity: partner first) was read on 12-23:
        # nobody had landed on the three pages, so it says nothing; its order comes back by itself when the table ends.
        if px and pg.get("cta") and january_box(True, JAN_GO):
            was, pg["cta"] = pg["cta"], {**JAN1_CTA, **JAN1_BOX_CTA, "label": f"Leaving {px['name']}? Last day to start for January and price, six companies side by side"}
            direct = was if was["sponsored"] else cta_for(next(p for p in PROVIDERS if was["key"] in (f"{p['slug']}-pair", f"{p['slug']}-to")))
            if direct and direct["sponsored"] and pg["slug"] not in NO_REF_PAGES:
                pg["cta2"] = direct
        # Q2, owner 2026-12-15: 13 of the 18 tested visitors 12-06..12-14 landed on a cancel page or the home page and
        # none pressed; a cancel page's button opened another page here, and only that page had the referral button
        # (two hops). A cancel page now also carries that provider's disclosed referral button itself, one hop.
        if px and pg.get("cta") and not pg.get("cta2") and pg["slug"] not in NO_REF_PAGES:
            ap2 = next((p for p in PROVIDERS if pg["cta"]["key"] in (f"{p['slug']}-pair", f"{p['slug']}-to")), None)
            direct = ap2 and cta_for(ap2)
            if direct and direct["sponsored"]:
                pg["cta2"] = direct
        pg["title"] = expand(pg["title"], by_type)
        pg["description"] = expand(pg["description"], by_type)
        if not pg.get("keep_description"):    # titles helper 12-07: a page may keep its hand-written description
            # a page that opens with its answer keeps the description written for it
            pg["description"] = (None if pg.get("opening") == "answer" and pg.get("cost") not in BILL else own_description(pg)) or pg["description"]
        if pg.get("seo_title"):     # the search title may carry {{n:year}}, so it never names a year that has passed
            pg["seo_title"] = expand(pg["seo_title"], by_type)
        if pg.get("top_line"):
            pg["top_line"] = expand(pg["top_line"], by_type)
    # T, press helper 2026-12-07: a switch-to-<x> page whose provider has no approved link had one button, to <x>'s own
    # page. A reader there may still be choosing, so a second button opens this site's <approved>-vs-<x> page (else the
    # switch-to-<approved> page): a page here, not a referral link. Counted as "<approved>-vs" / "<approved>-to".
    hs = {h["slug"] for h in hand}
    jan = {**JAN1_CTA, **JAN1_BOX_CTA, "label": JAN1_CHOOSING} if january_box(True, JAN_GO) else None
    for pg in prov:
        if not pg.get("cta") or pg["cta"]["sponsored"] or pg.get("cta2"):
            continue
        if jan and pg["slug"] in JAN1_WAY_ON:     # until January: all six side by side (owner, 2026-12-22; a reader on SurePayroll's page asked "why Gusto?" and left)
            pg["cta2"] = dict(jan)
            continue
        for ap in (q for q in PROVIDERS if LINKS.get(q["slug"], {}).get("approved") and q["slug"] != pg["provider"]):
            px = next(q for q in PROVIDERS if q["slug"] == pg["provider"])
            vs = next((s for s in (f"{ap['slug']}-vs-{px['slug']}", f"{px['slug']}-vs-{ap['slug']}") if s in hs), None)
            if vs:
                pg["cta2"] = {"url": f"{SITE}{vs}/", "label": f"Still choosing? {ap['name']} vs {px['name']}, from their own pages",
                              "note": f"A page on this site, not a referral link. Its {ap['name']} button is a referral link and says so.",
                              "sponsored": False, "key": f"{ap['slug']}-vs"}
            else:
                pg["cta2"] = {"url": f"{SITE}{ap['page']}/", "label": f"Still choosing? How a switch to {ap['name']} works, from its own pages",
                              "note": f"A page on this site, not a referral link. Its {ap['name']} button is a referral link and says so.",
                              "sponsored": False, "key": f"{ap['slug']}-to"}
            pg["lead"], pg["lead_on"] = cta_lead(ap), "cta2"
            break
    for pg in hand:                 # S: the line above a button that leads to an approved provider
        keys = [c["key"] for c in (pg.get("cta"), pg.get("cta2")) if c]
        ap = next((p for p in PROVIDERS if LINKS.get(p["slug"], {}).get("approved")
                   and (p["slug"] in keys or f"{p['slug']}-pair" in keys or f"{p['slug']}-to" in keys)), None)
        if ap and not pg.get("vs") and not pg.get("cost") and (pg.get("pair") or pg["slug"].startswith("cancel-")):
            pg["lead"] = cta_lead(ap)
            pg["lead_on"] = "cta" if pg.get("cta") and pg["cta"]["key"] in (ap["slug"], f"{ap['slug']}-pair", f"{ap['slug']}-to") else "cta2"
    # Z, 2026-12-09: a page about moving to a payroll provider the time clock's pages name gets the time-clock section;
    # a page may name its own button with "button: <provider slug>" in its front matter.
    for pg in hand:
        if pg.get("pair"):
            pg["body"] = with_timeclock(pg["body"], timeclock_md(pg["pair"][1]))
        if pg.get("button") and not pg.get("cta"):
            bp = next((p for p in PROVIDERS if p["slug"] == pg["button"]), None)
            # "button: planner" (operator, 2026-12-14): a page about several providers' deadlines gets this site's switch
            # planner, where each provider has its own button, instead of one provider's
            pg["cta"] = dict(PLANNER_CTA) if pg["button"] == "planner" else (bp and cta_for(bp))
            if pg["slug"] == "index" and jan:     # a reader was sent past the January table, one flick below the button, into 26 screens of planner (owner, 2026-12-22)
                pg["cta"] = dict(jan, label=JAN1_BOX_CTA["label"])
    for pg in prov:
        pg["body"] = with_timeclock(pg["body"], timeclock_md(pg["provider"]))
    # Dom 2026-12-11 ("this is the most important month ... everything starts clean January 1st"): a deadline page with
    # no button of its own gets one to the January 1 page, which lists each provider's own cutoff with its disclosed
    # referral link where one is approved. A page here, not a referral link; counted as "jan1-bridge".
    for pg in hand:
        if pg["slug"] in JAN1_BRIDGE_FROM and not pg.get("cta"):
            pg["cta"] = dict(JAN1_CTA, **(JAN1_BOX_CTA if january_box(True, JAN_GO) else {}))
    # Outside audit round 4 (2026-12-06): an indexable page sends no link to a noindex page, so crawlers spend their
    # visits on the pages in search. Hand-written sentences and generated lists are both cleaned here, after every
    # page's noindex is known; check.py --built fails a page that still does it.
    noidx = {pg["slug"] for pg in hand + prov if is_noindex(pg)}
    for pg in hand + prov:
        if is_noindex(pg):
            continue
        pg["body"] = drop_noindex_links(pg["body"], noidx)
        if pg.get("cta2") and pg["cta2"]["url"].rstrip("/").rsplit("/", 1)[-1] in noidx:
            del pg["cta2"]
        if pg.get("cta") and pg["cta"]["key"].endswith("-pair") and pg["cta"]["url"].rstrip("/").rsplit("/", 1)[-1] in noidx:
            del pg["cta"]
    # Boardroom 12-09: no referral link on /offers/ or /payroll-prices-today/ (offer pages, and Gusto's and Buddy Punch's
    # no-coupon terms); their buttons open this site's switch planner instead. Noindex pages carry no time clock block.
    for pg in hand + prov:
        if is_noindex(pg):
            pg["body"] = re.sub(r"(?s)\n*## Time clock hours into .*?(?=\n## |\Z)", "\n", pg["body"])
        if pg["slug"] in NO_REF_PAGES:
            pg["body"] = re.sub(r'(?:<br>)?<a class="ref"[^>]*>.*?</a>(?: <span class="ref-note">.*?</span>)?', "", pg["body"])
            for k in ("cta", "cta2"):
                if pg.get(k) and pg[k].get("sponsored"):
                    pg[k] = dict(PLANNER_CTA)
    for pg in hand + prov:          # the date-and-cost box, last, so no step above reads its sentence as the page's own
        if pg["slug"] in SWITCHBOX and not is_noindex(pg) and not (pg["slug"] == "offers" and "<!--january-box-->" in pg["body"] and january_box(True, "offers")):     # one tool there, not two that seem to differ
            pg["body"] = with_switchbox(pg["body"], pg["slug"])
        pg["body"] = mark_last_days(pg["body"])
    SITE_PAGES[:] = hand + prov
    HOME_IDS.clear()               # the home page's section anchors, for the breadcrumb's middle step
    HOME_IDS.update(i for pg in hand if pg["slug"] == "index" for i in re.findall(r'id="([^"]+)"', to_html(pg["body"])))
    return hand + prov


NO_REF_PAGES = ("offers", "payroll-prices-today", "payroll-price-changes")
JAN1_BRIDGE_FROM = ("switch-payroll-before-january-1", "payroll-year-end-checklist", "when-are-w2s-due",
                    "when-are-payroll-tax-deposits-and-forms-due", "switch-to-adp-before-december-24", "what-is-futa-tax",
                    "switch-to-surepayroll-before-december-31", "switch-to-paylocity-before-december-31", "switch-to-paychex-before-december-31")
JAN1_CTA = {"url": f"{SITE}when-to-switch-payroll-to-start-january-1/",
            "label": "Starting payroll on January 1? Each provider's own cutoff, side by side",
            "note": "A page on this site, not a referral link. Some provider links on it are referral links and say so.",
            "sponsored": False, "key": "jan1-bridge"}
JAN1_BOX_CTA = {"url": f"{SITE}when-to-switch-payroll-to-start-january-1/#your-january",     # while the January box stands there (until January 8)
                "label": "Changing payroll for January? Last day to start and price, six providers side by side"}
JAN1_CHOOSING = "Still choosing? Last day to start for January and price, six companies side by side"
PLANNER_CTA = {"url": f"{SITE}switch-planner/", "label": "Plan your switch date (free switch planner)",
               "note": "A page on this site: pick a start date and see how long each provider's own pages say a switch takes.",
               "sponsored": False, "key": "planner"}


def drop_noindex_links(md, noidx):
    """Take every link to a noindex page out of one page's Markdown: a list line that is only that link goes; a sentence
    whose one link is that page ("... is on [T](/x/).") goes; any other such link becomes its plain words."""
    if not noidx:
        return md
    alt = "|".join(re.escape(s) for s in sorted(noidx))
    link = rf"\[([^\]]*)\]\((?:{re.escape(SITE)}|/)(?:{alt})/\)"
    md = re.sub(rf"(?m)^[ \t]*[-*][ \t]+{link}[ \t]*\n?", "", md)
    md = re.sub(rf"(?<=[.!?] )[^.!?\[\]\n]*{link}[^.!?\[\]\n]*[.!?](?: |(?=\n)|$)", "", md)
    md = re.sub(rf"(?m)^[^.!?\[\]\n]*{link}[^.!?\[\]\n]*[.!?] ?", "", md)
    def instead(m):     # (owner, 2026-12-22: on the Paychex page only the two companies that pay this site could be pressed)
        b = re.search(r"/switch-from-[a-z0-9-]+?-to-([a-z0-9-]+)/\)$", m.group(0))
        p = b and next((p for p in PROVIDERS if p["slug"] == b[1]), None)
        return f"[How do I switch to {p['name']}?](/{p['page']}/)" if p and m[1].startswith("How do I switch from ") else m[1]
    return re.sub(link, instead, md)


# ---------------------------------------------------------------- html
def abs_links(md):
    return re.sub(r"\]\(/([^)]*)\)", lambda m: f"]({SITE}{m.group(1)})", md)


def to_html(md):
    h = markdown.markdown(md, extensions=["tables", "sane_lists", "attr_list", "toc"])
    h = h.replace('href="/', f'href="{BASE}')
    h = h.replace("<table>", '<div class="tw"><table>').replace("</table>", "</table></div>")
    # T, tech helper 2026-12-07: header cells say what they head, so a reader or an answer engine can pair each cell with
    # its column and its row (WCAG H63). The first cell of every body row (the provider, the step, the form) is its row header.
    h = re.sub(r"<thead>.*?</thead>", lambda m: re.sub(r"<th(?=[ >])", '<th scope="col"', m.group(0)), h, flags=re.S)
    h = re.sub(r"(<tbody>.*?</tbody>)", lambda m: re.sub(r"<tr>\s*<td([^>]*)>(.*?)</td>", r'<tr>\n<th scope="row"\1>\2</th>',
                                                       m.group(1), flags=re.S), h, flags=re.S)
    h = re.sub(r'<a href="(https?://[^"]+)"', r'<a href="\1" rel="noopener"', h)
    return h


def cta_lead(ap):
    """S, press helper 2026-12-07: a page whose button leads to <ap> had nothing about <ap> right above it. One line, in
    <ap>'s own words, dated and linked: who does the setup, then what it imports from the old provider."""
    parts = []
    for f in ("who_does_setup_and_cost", "history_migration"):
        r = next(iter(public_rows(ap["slug"], f)), None)
        if r:
            s = re.split(r"(?<=[.!?])\s", sentence(r["value"]))[0]
            parts.append(f"{ap['name']}'s own [page]({r['url']}), read {long(r['date_read'])}: {s if s[-1:] in '.!?' else s + '.'}")
    return " ".join(parts)


def cta_html(c, pos):
    if not c:
        return ""
    rel = "sponsored nofollow noopener" if c["sponsored"] else "noopener"
    tgt = "" if c["url"].startswith(SITE) else ' target="_blank"'
    return (f'<aside class="cta{"" if c["sponsored"] else " cta--sec"}"><a class="btn" href="{html.escape(c["url"])}" rel="{rel}"{tgt} data-out="{c["key"]}" data-pos="{pos}">'
            f'{html.escape(c["label"])}</a><p class="note">{html.escape(c["note"])}'
            f'{referee_html(c["key"]) if c["sponsored"] else ""}</p></aside>')


EYEBROW = {"provider": "Switching to one provider", "question": "Questions about switching", "tracker": "Prices and offers, dated",
           "offers": "Prices and offers, dated", "site": "About this site"}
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


SITE_PAGES = []         # every page, filled by all_pages(); the related links under a page are made from it
HOME_IDS = set()        # the ids of the home page's sections, filled by all_pages()
STRAP = "Run by no payroll provider. Links that can earn us a fee say so."
# D. The link-preview image (1200x630) and the square logo (512x512): static files in this folder, copied to docs/ by
# main(). Both are drawn from the stylesheet's own values (paper, ink, the serif in fonts/); the logo is FAVICON's drawing.
OG_IMAGE, LOGO = "og.png", "logo.png"
SECTION_ANCHOR = {"provider": "providers", "question": "questions", "tracker": "prices-and-offers-read-every-day",
                  "offers": "prices-and-offers-read-every-day"}


def crumb_trail(pg):
    """[(name, address or None)] from the home page to this page. The middle step is the home-page section that lists
    the page, linked only when the home page really has that section."""
    kind = pg.get("type", "site")
    anchor = "pairs" if pg.get("pair") or pg.get("vs") else "costs" if pg.get("cost") else "basics" if pg["slug"] in BASICS else SECTION_ANCHOR.get(kind)
    url = SITE if pg["slug"] == "index" else f"{SITE}{pg['slug']}/"
    return [("Home", SITE), (pg.get("crumb") or EYEBROW.get(kind, "This site"), f"{SITE}#{anchor}" if anchor in HOME_IDS else None),
            (pg["title"], url)]


def page_provider_names(pg):
    """The providers a page is about: its provider, pair, vs or cost provider, or the one a cancel-<x> page leaves."""
    slugs = [pg.get("provider"), pg.get("cost"), *(pg.get("pair") or ()), *(pg.get("vs") or ())]
    if pg["slug"].startswith("cancel-"):
        slugs.append(next((p["slug"] for p in PROVIDERS if pg["slug"] in (f"cancel-{p['slug']}-payroll", f"cancel-{p['slug']}")), None))
    by = {p["slug"]: p["name"] for p in PROVIDERS}
    return list(dict.fromkeys(by[x] for x in slugs if x in by))


def json_ld(pg, url, published, modified):
    """C. Structured data (audit item 6). One block per Google documentation page, each a plain object:
    - home page, WebSite: https://developers.google.com/search/docs/appearance/site-names
      ("To indicate your site name preference, add WebSite structured data to your home page")
    - home page, Organization: https://developers.google.com/search/docs/appearance/structured-data/organization
      (no required property; the logo must be 112x112 at least)
    - inner pages, Article: https://developers.google.com/search/docs/appearance/structured-data/article
      (author.url is "a web page that uniquely identifies the author", here /about/; dates carry a time zone)
    - inner pages, BreadcrumbList: https://developers.google.com/search/docs/appearance/structured-data/breadcrumb
      (each ListItem has position, name and item)
    - FAQPage is kept exactly as it was (check.py --built wants 3 questions). Google retired its FAQ result in 2026, so
      it is not extended."""
    ctx = "https://schema.org"
    if pg["slug"] == "index":
        about = next((p["description"] for p in SITE_PAGES if p["slug"] == "about"), TAGLINE)
        ld = [{"@context": ctx, "@type": "WebSite", "@id": f"{SITE}#website", "name": NAME, "url": SITE,
               "description": TAGLINE, "inLanguage": "en", "publisher": {"@id": f"{SITE}#organization"}},
              {"@context": ctx, "@type": "Organization", "@id": f"{SITE}#organization", "name": NAME, "url": SITE,
               "logo": f"{SITE}{LOGO}", "description": about, "sameAs": [f"https://github.com/{REPO}", "https://huggingface.co/payrollswitchguide", "https://www.kaggle.com/payrollswitchguide"]}]  # each opens for a stranger (looked at 12-22). LinkedIn company URL removed 12-09: it answered 404 (Boardroom audit)
    else:
        who = {"@type": "Organization", "name": NAME, "url": f"{SITE}about/"}
        trail = [(n, u) for n, u in crumb_trail(pg) if u]
        ld = [{"@context": ctx, "@type": "Article", "headline": pg["title"], "description": pg["description"],
               "image": [f"{SITE}{(pg.get('card') or [OG_IMAGE])[0]}"], "datePublished": stamp(published), "dateModified": stamp(modified),
               "mainEntityOfPage": url, "author": who, "publisher": dict(who, logo=f"{SITE}{LOGO}")},
              {"@context": ctx, "@type": "BreadcrumbList", "itemListElement": [
                  {"@type": "ListItem", "position": i, "name": n, "item": u} for i, (n, u) in enumerate(trail, 1)]}]
    if pg.get("dataset"):       # a page that describes the public data files (Google Dataset Search reads this)
        ld.append({"@context": ctx, "@type": "Dataset", "name": "US Payroll Provider Switching Facts and Prices",
                   "alternateName": pg["title"], "description": pg["description"],
                   "url": url, "creator": who, "license": "https://creativecommons.org/licenses/by/4.0/",
                   "isAccessibleForFree": True, "dateModified": stamp(modified), "spatialCoverage": "United States",
                   "temporalCoverage": "2026-12-02/..",
                   "identifier": "https://doi.org/10.5281/zenodo.24948452",   # Zenodo concept DOI (all versions), 2026-12-07
                   "sameAs": ["https://doi.org/10.5281/zenodo.24948452",
                              "https://zenodo.org/records/24948453",
                              "https://www.kaggle.com/datasets/payrollswitchguide/us-payroll-provider-switching-facts-and-prices",
                              "https://huggingface.co/datasets/payrollswitchguide/us-payroll-provider-switching-facts",
                              "https://doi.org/10.23728/b2share.9deq2-1n879"],   # B2SHARE (EUDAT) record, 2026-12-08
                   "keywords": ["payroll", "payroll providers", "switching payroll", "payroll prices", "small business"],
                   "datePublished": stamp(published),
                   "distribution": [{"@type": "DataDownload", "name": n, "encodingFormat": t, "contentUrl": f"{SITE}data/{n}"}
                                    for n, t in (("switch-times-offers-prices.csv", "text/csv"), ("provider-facts.csv", "text/csv"),
                                                 ("pricing-history.csv", "text/csv"), ("price-changes.csv", "text/csv"),
                                                 ("official.csv", "text/csv"), ("state-unemployment-sites.csv", "text/csv"), ("prices-by-provider.json", "application/json"),
                                                 ("offers-today.json", "application/json"), ("price-changes.json", "application/json"))]})
    if pg.get("feed") == "changes":     # Live Feed #2 (12-10): the change log is its own dataset
        log = change_log()
        ld.append({"@context": ctx, "@type": "Dataset", "name": "US Payroll Provider Price and Offer Change Log",
                   "alternateName": pg["title"], "description": pg["description"], "url": url, "creator": who,
                   "license": "https://creativecommons.org/licenses/by/4.0/", "isAccessibleForFree": True,
                   "dateModified": stamp(modified), "datePublished": stamp(published), "spatialCoverage": "United States",
                   "temporalCoverage": f"2026-12-02/{log[0]['date_observed'] if log else '..'}",
                   "variableMeasured": ["date_observed", "provider", "kind", "old_value", "new_value", "source_url"],
                   "keywords": ["payroll prices", "payroll price changes", "payroll promotions", "small business payroll"],
                   "isBasedOn": f"{SITE}data/pricing-history.csv",
                   "distribution": [{"@type": "DataDownload", "name": n, "encodingFormat": t, "contentUrl": f"{SITE}data/{n}"}
                                    for n, t in (("price-changes.json", "application/json"), ("price-changes.csv", "text/csv"),
                                                 ("pricing-history.csv", "text/csv"))]})
    if pg["slug"] != "index":
        # T, tech helper 2026-12-07: the page itself. dateModified moves only when the words change (G); lastReviewed is
        # the visible "Checked" date, so the machine dates and the date a reader sees say the same thing.
        ld.append({"@context": ctx, "@type": "WebPage", "@id": url, "url": url, "name": pg["title"],
                   "description": pg["description"], "inLanguage": "en",
                   "isPartOf": {"@type": "WebSite", "@id": f"{SITE}#website", "name": NAME, "url": SITE},
                   "datePublished": stamp(published), "dateModified": stamp(modified),
                   "lastReviewed": pg["checked"], "reviewedBy": who})
        names = page_provider_names(pg)
        if names:       # the providers the page is about, by the name their own pages use; nothing else is claimed
            ld[0]["about"] = [{"@type": "Organization", "name": n} for n in names]
    h, steps = howto_steps(pg["body"])
    if len(steps) >= 2:     # AI desk 2026-12-09: the in-order steps as HowTo, so an engine reads them as steps
        ld.append({"@context": ctx, "@type": "HowTo", "name": h, "url": url, "step": [
            {"@type": "HowToStep", "position": i, "name": n, "text": t}
            for i, (n, t) in enumerate(steps, 1)]})
    pairs = faq_pairs(pg["body"])
    if pairs:
        ld.append({"@context": ctx, "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in pairs]})
    return ld


# N. Switch-from pairs (outside audit, 2026-12-05: 36 pairs were 96% the same rows as the two providers' own pages).
# A pair page stays in search only when it has something of its own: statements on the joined provider's pages that
# NAME the provider being left (import reports, per-provider guides), shown in a section of their own near the top, or
# an approved, disclosed partner link at the provider being joined. Any other pair is built and linked but `noindex`,
# and comes back by itself the day either becomes true.
PAIR_ONLY_FIELDS = ("steps", "data_needed", "history_migration", "who_does_setup_and_cost", "time_stated", "other_switching_note")
PAIR_ALIAS = {"QuickBooks Payroll": ("QuickBooks",), "Patriot Software": ("Patriot",), "Wave Payroll": ("Wave Payroll",),
              "Square Payroll": ("Square Payroll",), "Toast Payroll": ("Toast Payroll",), "Remote": ("Remote.com",)}


def pair_only_rows(a, b):
    """The readings of provider b (the one being joined) whose own words name provider a (the one being left)."""
    name = next(p["name"] for p in PROVIDERS if p["slug"] == a)
    names = PAIR_ALIAS.get(name, (name,))
    return [r for f in PAIR_ONLY_FIELDS for r in public_rows(b, f, True)
            if any(re.search(rf"\b{re.escape(n)}\b", r["value"]) for n in names)]


def pair_only_md(a, b):
    got = pair_only_rows(a, b)
    if not got:
        return ""
    an, bn = (next(p["name"] for p in PROVIDERS if p["slug"] == s) for s in (a, b))
    return (f"## What {bn}'s own pages say about coming from {an}\n\n"
            f"The lines on {bn}'s own pages that name {an}:\n\n"
            + "\n\n".join(f"{sentence(r['value'])} Source: {src(r)}, read {long(r['date_read'])}." for r in got) + "\n\n")


# P. Slimmer templated pages (outside audit, round 2, 2026-12-05). A switch-from-<a>-to-<b> page used to repeat, in full,
# the rows that are already on cancel-<a> and switch-to-<b>; an <a>-vs-<b> page repeated its own table provider by
# provider. Now the pair page keeps its opening, the side-by-side table, the lines only that pair has, one handoff table
# (what a's pages say you leave with beside what b's pages ask for) and its quick answers, and links the two pages that
# hold every reading. The vs page keeps its opening, the table and its quick answers. The content files are unchanged:
# the cut is made here, so every page of a kind has the same shape.
PARTNER_PAIR_FROM = {"adp", "gusto", "paychex", "quickbooks-payroll", "surepayroll"}   # the providers a searcher names
SWITCH_TITLE = "How do I switch to {n}, and what does it need from my old provider?"


def split_sections(body):
    parts = re.split(r"(?m)^## (.+)$", body)
    return [(None, parts[0])] + [(parts[i], parts[i + 1]) for i in range(1, len(parts), 2)]


def join_sections(secs):
    return "".join(t if h is None else f"## {h}{t}" for h, t in secs)


def cancel_page(slug):
    return next((c for c in (f"cancel-{slug}-payroll", f"cancel-{slug}") if c in HAND), None)


PAIR_STEPS = [     # (step, which side, field): the switch in order, the leaving side first
    ("Cancel {a}", 0, "leaving_how_to_cancel"),
    ("Notice and fees to leave {a}", 0, "leaving_notice_or_fees"),
    ("Your {a} records after you leave", 0, "leaving_record_access_after"),
    ("Who files after you leave {a}", 0, "leaving_who_files_after"),
    ("What {b} asks for", 1, "data_needed"),
    ("How long {b} says a switch takes", 1, "time_stated"),
    ("Who does the setup at {b}, and what it costs", 1, "who_does_setup_and_cost"),
    ("This year's pay history at {b}", 1, "history_migration"),
    ("W-2s and tax forms after a switch to {b}", 1, "w2_and_tax_forms"),
]
IRS_KEEP = ("employer_stays_liable,3", "one_941_per_quarter,0")      # the two IRS lines a pair or vs page still prints


def handoff_md(a, b):
    """One table for a switch from a to b, in the order it happens: what a's own pages say about leaving, then what b's
    own pages say about joining. Each row is the first reading on that step; the pages that hold every reading follow."""
    pp = [next(p for p in PROVIDERS if p["slug"] == s) for s in (a, b)]
    an, bn = pp[0]["name"], pp[1]["name"]
    table = ["| Step | Whose page | What it said |", "|---|---|---|"]
    table += [f"| {step.format(a=an, b=bn)} | {pp[side]['name']} | {pair_cell(pp[side], (field,), 1)} |" for step, side, field in PAIR_STEPS]
    where = []
    c = cancel_page(a)
    # U, dedupe helper 2026-12-08: the leads before these links and the line above the table were the same 150 words on
    # every pair page; they are a few words each now. Every link stays.
    if c:
        where.append(f"Leaving {an} in full: [{HAND[c]}](/{c}/)")
    where.append(f"Joining {bn} in full: [{SWITCH_TITLE.format(n=bn)}](/{pp[1]['page']}/)")
    if cost_slug(b) in HAND:
        where.append(f"{bn}'s prices: [{HAND[cost_slug(b)]}](/{cost_slug(b)}/)")
    vs = next((s for s, ab in VS.items() if set(ab) == {a, b}), None)
    if vs:
        where.append(f"{an} and {bn} side by side: [{HAND[vs]}](/{vs}/)")
    for slug, lead in (("what-reports-do-i-need-from-my-old-payroll-provider", "Reports"),
                       ("who-files-w2s-if-i-switch-payroll", "Year-end forms"),
                       ("can-i-switch-payroll-providers-mid-year", "Mid-year"),
                       ("offers", "Offers")):
        if slug in HAND:
            where.append(f"{lead}, every provider: [{HAND[slug]}](/{slug}/)")
    return "\n\n".join([
        f"## The switch from {an} to {bn} in order, from their own pages",
        f"Rows 1 to 4 are from {an}'s own pages, the rest from {bn}'s: the first reading on each step, dated and linked. "
        f"Nothing is ranked or worked out.",
        "\n".join(table),
        "\n".join("- " + w for w in where)]) + "\n\n"


def slim_irs(text):
    """The IRS section of a pair or vs page: two lines stay, the rest are one line of links to the pages that carry them."""
    kept = [l for l in text.split("\n") if not l.startswith("- {{official:") or any(k in l for k in IRS_KEEP)]
    more = [f"[{HAND[s]}](/{s}/)" for s in ("do-i-need-a-new-form-8655-when-i-switch-payroll-providers", "who-files-w2s-if-i-switch-payroll",
                                             "how-long-to-keep-payroll-records") if s in HAND]
    out = "\n".join(l for l in kept if not l.startswith(("More on the authorization form", "Form 8655 in full:")))  # U: its short form
    out = re.sub(r"\n{3,}", "\n\n", out).rstrip("\n")
    return out + ("\n\nMore IRS lines: " + ", ".join(more) if more else "") + "\n\n"


def slim_pair(body, a, b):
    out, placed = [], False
    for h, t in split_sections(body):
        if h and ((h.startswith("Leaving ") and cancel_page(a)) or h.startswith("Joining ")):
            if not placed:
                out.append((None, handoff_md(a, b)))
                placed = True
            continue
        out.append((h, slim_irs(t) if h and h.startswith("What the IRS says") else t))
    body = join_sections(out)
    return re.sub(r' is under "Notice and fees [^"\n]+ states" above\.', " is in the table above.", body)


def vs_opening(pa, pb):
    """The opening of a vs page (afternoon review, 2026-12-05: search visitors landed on vs pages and left at once; the
    opening said only that the site had read two pages). It now says, in each provider's own words, the first price
    sentence its pages showed and the first switch time they stated, each dated and linked. Nothing is ranked or added up."""
    def price(p):
        for r in public_rows(p["slug"], "plan", True) + public_rows(p["slug"], "pricing_note", True):
            for t in re.split(r"(?<=[.!?])\s", sentence(r["value"])):
                if "$" in t:
                    return r, t
        r = first_row(p["slug"], "plan", "pricing_note")
        return (r, re.split(r"(?<=[.!?])\s", sentence(r["value"]))[0]) if r else (None, "")
    def timed(p):
        for r in public_rows(p["slug"], "time_stated", True):
            if r["value"].strip().lower().startswith(("no overall", "no fixed", "no payroll-only")):
                continue                # the page gave no time (same rule as counts())
            for t in re.split(r"(?<=[.!?])\s", sentence(r["value"])):
                if re.search(r"\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|few)\b", t, re.I) and not t.lower().startswith("no "):
                    return r, t
        return None, ""
    (ra, xa), (rb, xb) = price(pa), price(pb)
    if not (ra and rb):
        return None
    end = lambda t: t if t[-1:] in ".!?" else t + "."
    what = lambda r: "pricing page" if "pric" in r["url"].lower() else "page"
    out = (f"On {long(ra['date_read'])}, {pa['name']}'s own [{what(ra)}]({ra['url']}) said this about its price: {end(xa)} "
           f"{pb['name']}'s own [{what(rb)}]({rb['url']}), read {long(rb['date_read'])}, said this: {end(xb)}")
    for p in (pa, pb):
        r, t = timed(p)
        if r:
            out += f" On timing, {p['name']}'s [own page]({r['url']}) said, on {long(r['date_read'])}: {end(t)}"
    # R, press helper 2026-12-07: the button sits after the first paragraph, and the line right above it was method talk.
    # The facts now end the first paragraph; the method sentences move to their own paragraph, below the button.
    return out + ("\n\nThose are plain links, not referral links; a referral button on this page says so beside it. "
                  "The table below has every topic side by side.")


def slim_vs(body, a, b):
    pa, pb = (next(p for p in PROVIDERS if p["slug"] == s) for s in (a, b))
    opening = vs_opening(pa, pb)
    if opening:
        head, sep, rest = body.lstrip("\n").partition("\n\n")
        if head.startswith("On {{pday:"):
            body = opening + sep + rest
    lines = []
    for p in (pa, pb):
        links = [f"[{HAND[s]}](/{s}/)" for s in (cost_slug(p["slug"]), cancel_page(p["slug"])) if s and s in HAND]
        links.insert(1, f"[{SWITCH_TITLE.format(n=p['name'])}](/{p['page']}/)")
        lines.append(f"- {p['name']}: " + "; ".join(links))
    both = [f"[{HAND[s]}](/{s}/)" for s in ("payroll-prices-today", "offers") if s in HAND]
    if both:
        lines.append("- Every provider this site reads, on one page: " + " and ".join(both))
    # the one-question box, in the page itself on vs pages (afternoon review, 2026-12-05: search visitors land here and
    # only 2 of 14 visits that day scrolled at all, so the footer box was not seen)
    # Boardroom 12-09: the in-page "One question:" line repeated the footer's own; only the footer's stays
    where = (f"## Where every reading for {pa['name']} and {pb['name']} is\n\n"
             f"The table shows the first reading per topic. Every reading, dated and linked:\n\n"
             + "\n".join(lines) + "\n\n")
    out, placed = [], False
    for h, t in split_sections(body):
        if h and (h.endswith(": what its own pages say") or h == "Who should not switch now"):
            if not placed:
                out.append((None, where))
                placed = True
            continue
        out.append((h, slim_irs(t) if h and h.startswith("What the IRS says") else t))
    return join_sections(out)


# U. Less repeated wording (dedupe helper, 2026-12-08). An outside audit (12-05) found the cancel, pair, vs and cost pages
# read as near-copies: besides the readings they share by design, each carried the same 100-word method paragraph, the
# same 15 to 25-word lead before every link and the same "who should not" bullets. Those sentences are cut short here,
# at build time, so the content files (written by owner/tools/make_*.py and edited by hand) keep their words and every
# page of a kind gets the same short form. No reading, date, source link or internal link is removed: only our own
# words around them. The advice line stays in short form ("This page is information, not tax, legal or payroll
# advice."). The two pages that win citations keep their opening as written (everything above their first heading).
SLIM_KEEP_OPENING = {"switch-from-quickbooks-payroll-to-rippling", "switch-from-adp-to-rippling"}
_L = r"\[[^\]\n]+\]\([^)\s]+\)"          # one Markdown link
_N = r"[A-Z][^.\n\[\]]*?"                # a provider's name
SLIM_RULES = [
    # the method paragraph of a pair page
    (rf"This page puts two sets of statements side by side and stops there: what (?P<a>{_N})'s own public pages say about "
     rf"leaving (?P=a), and what (?P<b>{_N})'s own public pages say about switching to (?P=b)\. Each statement has the date "
     r"it was read and a link to the page it came from\. Where a page was silent, this page says so\. It does not say which "
     r"provider suits a business\. The terms that apply to your business are in your own (?P=a) agreement, which this site "
     r"has not read\. This page is information, not tax, legal or payroll advice; ask your accountant about your own case\.",
     r"Each line below is dated and links the \g<a> or \g<b> page it came from; where a page was silent, this page says so. "
     r"It ranks neither, and your own \g<a> agreement, not read here, holds your terms. "
     r"This page is information, not tax, legal or payroll advice."),
    # the method paragraph of a cancel page
    (rf"This page states what (?P<n>{_N})'s own public pages say about cancelling its payroll service, and stops there\. "
     r"Each statement has the date it was read and a link to the page it came from\. Where a page was silent, or could not "
     r"be read, this page says so\. It does not say whether to stay or to leave\. The terms that apply to your business are "
     r"in your own (?P=n) agreement, which this site has not read\. This page is information, not tax, legal or payroll "
     r"advice; ask your accountant about your own case\.",
     r"Each line below is dated and links the \g<n> page it came from; where a page was silent or could not be read, this "
     r"page says so. Your own \g<n> agreement, not read here, holds your terms. "
     r"This page is information, not tax, legal or payroll advice."),
    # the method paragraph of a cost page, in parts (one page explains why it works out no total)
    (rf"This page states what (?P<n>{_N})'s own public pages show about its price, in (?P=n)'s own terms, and stops there\. "
     r"Each line has the day it was read and a link to the page it came from\. Where a page showed no price, or could not "
     r"be read, this page says so\. ",
     r"Each line below is dated and links the \g<n> page it came from; where a page showed no price, this page says so. "),
    (r"Its only totals are the labelled \"At the listed rate\" lines, which add up the provider's listed base and per-person "
     r"fee where it lists both, and it does not say whether the price suits a business\.",
     r'Its only sums are the labelled "At the listed rate" lines (listed base plus per-person fee).'),
    (rf"The price a business pays is the one in its own quote or agreement with (?P<n>{_N}), which this site has not read\. "
     r"This page is information, not tax, legal or payroll advice; ask your accountant about your own case\.",
     r"Your own quote or agreement with \g<n>, not read here, sets your price. "
     r"This page is information, not tax, legal or payroll advice."),
    # the method paragraph of a vs page
    (r"Each statement has the date it was read and a link to the page it came from\. Where a page was silent, this page "
     r"says so\. It does not rank the two or say which suits a business; the terms that apply to a business are in its own "
     r"agreement with the provider, which this site has not read\. This page is information, not tax, legal or payroll "
     r"advice; ask your accountant about your own case\.",
     r"Each line is dated and linked; where a page was silent, this page says so. It ranks neither, and a business's own "
     r"agreement, not read here, holds its terms. This page is information, not tax, legal or payroll advice."),
    # the lead before a link
    (rf"Everything this site has read from each provider is on ({_L}) and ({_L})\.", r"Each provider in full: \1 and \2."),
    (rf"The move in the other direction is on ({_L})\.", r"The other direction: \1."),
    (rf"Cancelling (?P<n>{_N}) on its own is on ({_L})\.", r"Cancelling \g<n> alone: \2."),
    (rf"A switch between the two, step by step from their own pages, is on ({_L})", r"A switch between the two, step by step: \1"),
    (rf"What (?P<n>{_N})'s pages say about switching to it, with its prices, is on ({_L})\.", r"Switching to \g<n>: \2."),
    (rf"What (?P<n>{_N})'s own pages show about its price, with the day it was read, is on ({_L})\.", r"\g<n>'s price, with the day it was read: \2."),
    (rf"The notice and any fee that apply to a business are the ones in its own (?P<n>{_N}) agreement\. The notice every "
     rf"provider's pages state, side by side, is on ({_L})", r"Every provider's stated notice: \2"),
    (rf"The reports to save while the account still opens are listed on ({_L})", r"Reports to save while the account still opens: \1"),
    (rf"What the IRS and every provider's pages say on these two filings is on ({_L}) and ({_L})",
     r"The IRS and every provider on these two filings: \1 and \2"),
    (rf"What each provider's pages say it charges for year-end W-2s and 1099s, including when you leave before December 31, is on ({_L})",
     r"Year-end form fees for every provider, including leaving before December 31: \1"),
    (rf"The reports each new provider asks for, which come out of the old system, are on ({_L})", r"Reports each new provider asks for: \1"),
    (rf"The reports each provider asks for are listed together on ({_L})", r"Reports each provider asks for: \1"),
    (rf"More on the authorization form is on ({_L})", r"Form 8655 in full: \1"),
    (rf"Changes for every provider are listed on ({_L})", r"Every provider's changes: \1"),
    (rf"The offers every provider states, with their terms and end dates, are on ({_L})", r"Every provider's offers, terms and end dates: \1"),
    (r"These lines are from the IRS pages this site reads\. They apply whichever (?:two providers are involved|provider is being cancelled)\.",
     r"From the IRS pages this site reads; they hold for any provider."),
    (r"Each line repeats something in the readings above\. None of it is advice\.", r"Each line repeats a reading above."),
    # the "who should not switch now" bullets of cancel and pair pages: the pointer sentences after a bullet are cut
    # (the section they point at is a heading on the same page) and the two bullets every page shares are shorter
    (rf" What {_N}'s public pages said is under \"[^\"\n]+\" above\.", ""),
    (rf" What {_N}'s pages said about access after (?:cancelling|leaving) is above\.", ""),
    (r"An employer in the middle of a quarter that has not settled, in writing, who files that quarter's Form 941 and state "
     r"returns and who issues the year's W-2s\.",
     r"An employer mid-quarter with nothing in writing on who files that quarter's Form 941 and state returns and the year's W-2s."),
    (rf"An employer in the middle of a quarter that has not agreed with both (?P<a>{_N}) and (?P<b>{_N}), in writing, which one "
     r"files that quarter's Form 941 and state returns, and which one issues the year's W-2s\.",
     r"An employer mid-quarter with nothing in writing from \g<a> and \g<b> on who files that quarter's Form 941 and state returns and the year's W-2s."),
    (r"Anyone unsure what (cancelling|a switch) does to their own taxes or filings: that is a question for an accountant, not for a website\.",
     r"Anyone unsure what \1 does to their own taxes or filings: a question for an accountant."),
]
SLIM_RULES = [(re.compile(p), r) for p, r in SLIM_RULES]


def slim_repeats(slug, body):
    """U: the shared sentences of a templated page in their short form. Returns (body, how many were cut)."""
    head, cut = "", 0
    if slug in SLIM_KEEP_OPENING and "\n## " in body:
        i = body.index("\n## ")
        head, body = body[:i], body[i:]
    for pat, rep in SLIM_RULES:
        body, k = pat.subn(rep, body)
        cut += k
    return head + body, cut


# O. A description of its own for each page of a templated kind (outside audit, 2026-12-05: every cost, cancel, pair and
# vs page had the same description with the provider's name swapped). The description now carries that page's own first
# reading, in the reading's own words, cut at a word. Where a provider has no such reading the hand-written one stays.
def clip(t, n):
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= n:
        return t
    cut = t[:n - 1]
    return cut[:cut.rfind(" ")].rstrip(" ,;:.(") + "…"


def first_row(slug, *fields):
    return next((r[0] for r in (public_rows(slug, f, True) for f in fields) if r), None)


def first_say(slug, *fields):
    r = first_row(slug, *fields)
    return re.split(r"(?<=[.!?])\s", sentence(r["value"]))[0] if r else ""


# 2026-12-21: the newest Paychex row is about its 401(k) contract, and Paycom's opens with the name of a report, so the
# descriptions and llms.txt said nothing (or the wrong thing) about leaving payroll. Short forms of the payroll row; each
# is used only while a reading still says "30 days'" and "annual report".
LEAVE_SHORT = {"paychex": "Generally 30 days' notice, per its 2026 annual report.",
               "paycom": "30 days' notice for many clients, per its 2025 annual report."}


def leave_say(slug):
    said = [r["value"] for r in public_rows(slug, "leaving_notice_or_fees", True)]
    if slug in LEAVE_SHORT and any("30 days'" in v and "annual report" in v for v in said):
        return LEAVE_SHORT[slug]
    return first_say(slug, "leaving_notice_or_fees", "leaving_how_to_cancel")


def price_say(slug):
    """The first sentence of a provider's price readings that shows a dollar figure; else its first sentence."""
    for r in public_rows(slug, "plan", True) + public_rows(slug, "pricing_note", True):
        for t in re.split(r"(?<=[.!?])\s", sentence(r["value"])):
            if "$" in t:
                return t
    return first_say(slug, "plan", "pricing_note")


def own_description(pg):
    name = lambda s: next(p["name"] for p in PROVIDERS if p["slug"] == s)
    day = lambda s: long(read_day(s))
    if pg.get("cost") in BILL:         # the price, then what the page works out for the reader (owner, 2026-12-22)
        s, n = pg["cost"], len(bill_others(pg["cost"]))
        if s in BILL_OWN:
            plan, b, e, r = bill_own(s)[0]
            if s == "rippling":
                return clip(f"Rippling pricing, read {long(r['date_read'])}: payroll from {money(b)} a month plus {money(e)} per person. See it for your number of people, next to {n} other providers.", 160)
            return clip(f"Buddy Punch pricing, read {long(r['date_read'])}: payroll {money(b)} a month plus {money(e)} per person, on top of a time plan. See both added up for your team.", 160)
        x = next(x for x in one_rows() if x[2] == s and x[6].startswith(("Yes", "Federal and state")))
        rate = f"{money(x[4])} a month plus {money(x[5])} per person"
        if s == "adp":
            return clip(f"ADP shows no price for RUN. Roll by ADP lists {rate} (read {long(x[8]['date_read'])}). See what {n} others list for your number of people.", 160)
        return clip(f"{name(s)} pricing, read {long(x[8]['date_read'])}: {rate} on {x[3]}. See your own monthly bill, next to {n} other providers.", 160)
    if pg.get("cost"):
        s = pg["cost"]
        say = price_say(s)
        others = public_rows(s, "price_of_other_product", True)
        if others and "$" not in say:      # its plans page shows no price, a separate product of its own does
            o = re.split(r"(?<=[.!?])\s", sentence(others[0]["value"]))[0]
            plan_day = long(first_row(s, "plan", "pricing_note")["date_read"])
            return clip(f"{name(s)} pricing: its plans page showed no price on {plan_day}. Read {long(others[0]['date_read'])}: {o}", 160)
        coded = []  # Boardroom 12-09: visible prices only
        if coded and "$" not in say:       # its plan cards display no price, the page's own code holds figures
            o = re.split(r"(?<=[.!?])\s", sentence(coded[0]["value"]))[0]
            return clip(f"{name(s)} pricing, read {long(coded[0]['date_read'])}: no price displayed on its plan cards. In the page's code: {o}", 160)
        return clip(f"{name(s)} pricing on {long(first_row(s, 'plan', 'pricing_note')['date_read'])}: {say}", 160) if say else None
    if pg.get("pair"):
        a, b = pg["pair"]
        x = leave_say(a)
        timed = [t for r in public_rows(b, "time_stated", True) for t in re.split(r"(?<=[.!?])\s", sentence(r["value"]))
                 if re.search(r"\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|few)\b", t, re.I) and not t.lower().startswith("no ")]
        y = timed[0] if timed else first_say(b, "steps", "time_stated")
        if x and y:
            return clip(f"Leaving {name(a)}: {clip(x, 62)} Joining {name(b)}: {clip(y, 62)}", 160)
        return None
    if pg.get("vs"):
        a, b = pg["vs"]
        x, y = price_say(a), price_say(b)
        return clip(f"{name(a)}: {clip(x, 64)} {name(b)}: {clip(y, 64)}", 160) if x and y else None
    if pg["slug"].startswith("cancel-"):
        s = next((p["slug"] for p in PROVIDERS if pg["slug"] in (f"cancel-{p['slug']}-payroll", f"cancel-{p['slug']}")), None)
        say = s and first_say(s, "leaving_notice_or_fees", "leaving_how_to_cancel")
        return (clip(f"Cancelling {name(s)}, from its own pages on "
                     f"{long(first_row(s, 'leaving_notice_or_fees', 'leaving_how_to_cancel')['date_read'])}: {say}", 160) if say else None)
    return None


# Hidden from Google only (owner, 2026-12-24): Google read these "How do I switch to X" pages and refused every one of them (owner/index-reasons.json,
# read 12-22), and so many pages of one build are our best guess why it stopped showing the site on 12-14. Readers, Bing, ChatGPT and Perplexity see no
# difference. Not in the list: Paycom and QuickBooks (Google holds them), Rippling (assistants link it most) and Gusto (its test runs until 2027-01-05).
HUBS_HIDDEN_FROM_GOOGLE = {"switch-to-adp", "switch-to-buddy-punch", "switch-to-deel", "switch-to-justworks", "switch-to-onpay", "switch-to-patriot-software", "switch-to-paychex", "switch-to-paycor", "switch-to-paylocity", "switch-to-remote", "switch-to-square-payroll", "switch-to-surepayroll", "switch-to-toast-payroll", "switch-to-trinet", "switch-to-wave-payroll"}


def is_google_noindex(pg):
    """Front matter `google_noindex: true` (owner, 2026-12-20): Google stopped keeping the site's pages on 12-14, most likely
    judging the near-copy templates (pairs, Rippling-vs, before-date) as scaled content. These pages carry a Googlebot-only
    noindex: Bing, ChatGPT and Perplexity ignore it, so the page stays in the sitemap, llms files, internal links and their
    indexes. Diagnosis: _work/payroll-switch/scratch/1220/google-drop.md. Take the line out to undo."""
    return str(pg.get("google_noindex", "")).strip().lower() in ("true", "yes", "1") and not is_noindex(pg)


def recheck_rows(pages):
    """[(address, date)] for sitemap-recheck.xml: the pages we hid from Google that it has not visited since
    (google-recheck.csv: slug, hidden_on). On 2026-12-21 that was 32 of 39, some still held as they were on December 3, so
    hiding them had changed nothing for Google yet. Google's John Mueller (2019, seroundtable.com/404-sitemaps-google-removal-26926.html):
    hide the pages, then list them in a temporary sitemap with the day they changed, so Google knows to look again. Handed in
    by hand in Search Console and named nowhere else (not in robots.txt), so no other search engine is asked. The date is the
    later of the day it was hidden and the day its words last changed. owner/tools/index_watch.py counts Google's visits and
    says when the list can go; delete google-recheck.csv and the file goes with it."""
    f = ROOT / "google-recheck.csv"
    if not f.exists():
        return []
    by = {p["slug"]: p for p in pages}
    out = []
    with f.open(newline="") as fh:
        for r in csv.DictReader(fh):
            p = by.get(r["slug"])
            if p and (is_noindex(p) or is_google_noindex(p)):      # a page brought back to Google drops out by itself
                out.append((f"{SITE}{p['slug']}/", max(r["hidden_on"], p["modified"], key=datetime.fromisoformat)))
    return out


def is_noindex(pg):
    """Front matter `noindex: true` (outside audit, 2026-12-05): a page that is mostly the same rows as other pages stays
    reachable and readable but is kept out of search indexes, the sitemap, urls.txt, llms.txt and the blocks under pages,
    until it carries facts of its own. Take the line out of the front matter to bring it back."""
    return str(pg.get("noindex", "")).strip().lower() in ("true", "yes", "1")


RELATED_MAX = 12        # links under a page (outside audit, 2026-12-05: every page carried all 74 question pages)


def related_html(pg):
    """B. Under every page but the home page: at most RELATED_MAX links, the pages nearest to this one. First the other
    pages about the same provider(s) (8 at most, a provider's cost and vs pages before its pairs), then the page's own
    question group, starting just after this page in the list and wrapping round, so every page of a group is linked
    from its neighbours and none depends on being first. The full list is one link away, on the home page. A page marked
    `noindex` in its front matter is never listed. Made from the page list, never by hand."""
    if pg["slug"] == "index":
        return ""

    def block(label, items):
        lis = "".join(f'<li><a href="{BASE}{q["slug"]}/">{html.escape(q["title"])}</a></li>' for q in items)
        return (f'<nav class="more" aria-label="{html.escape(label)}"><p class="eyebrow">{html.escape(label)}</p>'
                f'<ul>{lis}</ul></nav>\n') if items else ""

    def about(q):       # the provider(s) a switch-from, vs or cost page is about (J: a cost page is about one)
        return q.get("pair") or q.get("vs") or ((q["cost"],) if q.get("cost") else ())

    def listed(q):
        return q["slug"] != pg["slug"] and not is_noindex(q)

    out, shown = "", 0
    two = about(pg)
    if two:
        names = " or ".join(p["name"] for s in two for p in PROVIDERS if p["slug"] == s)
        same = [q for q in SITE_PAGES if about(q) and listed(q) and set(about(q)) & set(two)]
        same.sort(key=lambda q: (bool(q.get("pair")), not set(about(q)) >= set(two)))     # cost and vs pages first
        same = same[:8]
        shown = len(same)
        out += block(f"Other pages on {names}", same)
    group = question_group(pg["slug"]) if pg["type"] == "question" else QUESTION_GROUPS[0][0]
    ring = [q for q in SITE_PAGES if q["type"] == "question" and not q.get("pair") and not q.get("vs")
            and not is_noindex(q) and question_group(q["slug"]) == group]
    at = next((i for i, q in enumerate(ring) if q["slug"] == pg["slug"]), -1)
    ring = [q for q in ring[at + 1:] + ring[:max(at, 0)] if listed(q)][:max(0, RELATED_MAX - shown)]
    return out + questions_block(ring, label=group, flat=True)


# I. The "Questions about switching" block (debt 5), in short labelled groups so a reader and a crawler see its shape.
# A page's group is found from its slug; one that matches no rule goes under the first group, so no link is ever lost.
QUESTION_GROUPS = [
    ("Before you switch", None),
    ("Taxes and forms", r"w-?2|941|940|8655|1099|tax|wage-base|form-"),
    ("Leaving a provider", r"^cancel-|when-i-leave-|^leaving-|-leaving-"),
    ("What one provider charges", r"-payroll-(cost|fees)$"), # J: the <provider>-payroll-cost pages; M: the -payroll-fees pages
    (BASICS_HEAD, None),                                     # L: pages with frontmatter `group: basics`
]


def question_group(slug):
    if slug in BASICS:
        return BASICS_HEAD
    for label, pat in reversed(QUESTION_GROUPS[:-1]):   # most specific first: leaving, then taxes, then the rest
        if pat and re.search(pat, slug):
            return label
    return QUESTION_GROUPS[0][0]


def questions_block(items, label="Questions about switching", flat=False):
    if not items:
        return ""
    if flat:        # under a page: one short list of its own group, then the way to the full list
        lis = "".join(f'<li><a href="{BASE}{q["slug"]}/">{html.escape(q["title"])}</a></li>' for q in items)
        return (f'<nav class="more" aria-label="{html.escape(label)}"><p class="eyebrow">{html.escape(label)}</p>'
                f'<ul>{lis}<li><a href="{BASE}#questions">Every question on this site</a></li></ul></nav>\n')
    groups = ""
    for g, _ in QUESTION_GROUPS:
        mine = [q for q in items if question_group(q["slug"]) == g]
        if mine:
            lis = "".join(f'<li><a href="{BASE}{q["slug"]}/">{html.escape(q["title"])}</a></li>' for q in mine)
            groups += f'<h3>{html.escape(g)}</h3><ul>{lis}</ul>'
    return (f'<nav class="more" aria-label="{html.escape(label)}"><p class="eyebrow">{html.escape(label)}</p>'
            f'{groups}</nav>\n')


ASK_FORM = "https://docs.google.com/forms/d/e/1FAIpQLScX69JY-jjFmjE7c71AZwTJE134ZlhSqxSYazbPNlZ9hDLxtw/viewform"


def yes_no_html(url):
    """O, 2026-12-06 review: a one-press answer under the top buttons (the footer line was not reached: 2 of 14 visits
    scrolled on 12-05). Each link opens the form with the page and the answer filled in; the reader still presses Send,
    so a crawler following a link records nothing."""
    q = lambda a: (f"{ASK_FORM}?usp=pp_url&amp;entry.368672093={urllib.parse.quote(url, safe='')}"
                   f"&amp;entry.226594696={urllib.parse.quote(a, safe='')}")
    return (f'<p class="note ask">Did this page answer your question? <a href="{q("Yes, it answered my question.")}" '
            f'rel="noopener nofollow">Yes</a> · <a href="{q("No. What it did not answer: ")}" rel="noopener nofollow">No, '
            f'it missed something</a> (a Google form with your answer filled in; press Send. No name or email asked.)</p>')


# V. Say something in one press (words7 helper, 2026-12-08). No stranger had written since the box went live on 12-04:
# the links above open the form and still ask for a Send there (two steps, a new page), and the footer line is below
# where most visits stop. This box sits on the page itself, where the quick answers end: one press on Yes, No or
# Something is missing sends that answer, or one typed line and Send. It posts to the same form (ASK_FORM, same two
# fields: 226594696 the answer, 368672093 the page) and opens Google's own "recorded" page in a new tab, so the reader
# keeps this page; a crawler follows links but does not press buttons, so nothing is sent without a person.
ASK_POST = ASK_FORM.rsplit("/", 1)[0] + "/formResponse"
ASK_TAPS = [("Yes", "Yes, it answered my question."), ("No", "No, it did not answer my question."),
            ("Something is missing", "Something is missing.")]


def ask_box_html(url):
    e = html.escape
    sent = ("this.closest('.ask-box').classList.add('sent');"
            "window.gtag&&gtag('event','ask_sent',{page_path:location.pathname,transport_type:'beacon'})")
    form = (f'<form method="post" action="{ASK_POST}" target="_blank" accept-charset="utf-8" onsubmit="{sent}">'
            f'<input type="hidden" name="entry.368672093" value="{e(url)}">')
    taps = "".join(f'<button type="submit" name="entry.226594696" value="{e(v)}">{e(k)}</button>' for k, v in ASK_TAPS)
    return (f'<section class="ask-box" aria-labelledby="ask-q">\n<p class="eyebrow">One question</p>\n'
            f'<p class="ask-q" id="ask-q">Did this page answer what you came to find?</p>\n'
            f'{form}<p class="ask-taps">{taps}</p></form>\n'
            f'{form}<label for="ask-what">What were you trying to find? One line is enough.</label>'
            f'<p class="ask-line"><input type="text" id="ask-what" name="entry.226594696" required minlength="2" '
            f'maxlength="500" autocomplete="off"><button type="submit">Send</button></p></form>\n'
            f'<p class="ask-done" role="status">Sent. Thank you; the team reads every answer.</p>\n'
            f'<p class="ask-note">Each press sends one answer to a Google form the team reads; it opens in a new tab. '
            f'No name or email is asked. Please leave out personal and payroll details.</p>\n</section>\n')


# W. A pair's own handoff section (Multi-AI Visibility, 2026-12-14). Assistants answered "how do we move from Paycom to
# Justworks" without sending anyone here, and the pair page was noindex because Justworks's pages never name Paycom.
# A pair also has something of its own when its content file carries a hand-checked section "## Handoff from A to B"
# that links at least two of A's own pages and two of B's, and front matter `handoff_checked:` is a reading day no
# older than 60 days. A section that fails either test leaves the page noindex, and check.py says why.
HANDOFF_MAX_AGE = 60
HANDOFF_JS = r"""function hoSend(f){var d=new Date(f.ho_date.value+"T12:00:00");if(isNaN(d))return false;
var iso=function(x){return x.getFullYear()+"-"+("0"+(x.getMonth()+1)).slice(-2)+"-"+("0"+x.getDate()).slice(-2);};
var work=function(x){var w=x.getDay();return w&&w<6&&HOL.indexOf(iso(x))<0;};
var bd=function(n){var x=new Date(d);while(n>0){x.setDate(x.getDate()-1);if(work(x))n--;}return x;};
var cd=function(n){var x=new Date(d);x.setDate(x.getDate()-n);while(!work(x))x.setDate(x.getDate()-1);return x;};
var fmt=function(x){return x.toLocaleDateString("en-US",{weekday:"long",month:"long",day:"numeric",year:"numeric"});};
var q=Math.floor(d.getMonth()/3)+1,y=d.getFullYear(),A=HO.a,B=HO.b;
var L=["<b>Between "+fmt(bd(15))+" and "+fmt(bd(6))+":</b> send "+B+" your pay history from "+A+": year-to-date per employee, this quarter's payroll journal, the 941, 940 and state returns already filed, and the list of tax deposits "+A+" made. "+B+"'s payroll-only pages say 6 to 15 business days before the first payroll ("+HO.hist+").",
"<b>By "+fmt(cd(30))+":</b> written notice to "+A+", if your agreement has the 30 days' prior written notice that "+HO.notice+" describes for many clients. Your own agreement sets the real term.",
"<b>Quarter "+q+" of "+y+":</b> agree in writing, with both providers, who files that quarter's Form 941 and state returns and who issues the "+y+" W-2s ("+HO.q+")."];
var o=f.parentNode.querySelector(".ho-out");o.innerHTML=L.map(function(t){return"<li>"+t+"</li>";}).join("");o.hidden=false;
f.elements["entry.226594696"].value="Switching request. Leaving: "+A+". Joining: "+B+". First payroll date: "+f.ho_date.value+".";
f.closest(".handoff").classList.add("sent");window.gtag&&gtag("event","handoff_sent",{page_path:location.pathname,transport_type:"beacon"});return true;}"""


def provider_domains(slug):
    out = set()
    for rs in FACTS.get(slug, {}).values():
        for r in rs:
            host = urllib.parse.urlparse(r.get("url", "")).netloc.lower()
            if host:
                out.add(".".join(host.split(".")[-2:]))
    return out


def handoff_section(pg, a, b):
    an, bn = (next(p["name"] for p in PROVIDERS if p["slug"] == s) for s in (a, b))
    m = re.search(rf"^## Handoff from {re.escape(an)} to {re.escape(bn)}\b.*?(?=^## |\Z)", pg["body"], re.M | re.S)
    return m.group(0) if m else ""


def handoff_problem(pg, a, b):
    """'' when the hand-checked handoff section passes; otherwise the reason it does not."""
    sec = handoff_section(pg, a, b)
    if not sec:
        return "no '## Handoff from A to B' section"
    day = str(pg.get("handoff_checked", "")).strip()
    try:
        age = (TODAY - date.fromisoformat(day)).days
    except ValueError:
        return "handoff_checked is not a date"
    if age > HANDOFF_MAX_AGE:
        return f"handoff_checked is {age} days old"
    hosts = [".".join(urllib.parse.urlparse(u).netloc.lower().split(".")[-2:]) for u in re.findall(r"\]\((https?://[^)\s]+)\)", sec)]
    for s in (a, b):
        n = sum(h in provider_domains(s) for h in hosts)
        if n < 2:
            return f"handoff section links {n} of {s}'s own pages (2 needed)"
    return ""


def reading(slug, field, url_part):
    return next((r for r in public_rows(slug, field, True) if url_part in r["url"]), None)


def handoff_req_html(pg, url):
    """The handoff request: the reader puts in the first payroll date with the new provider, sees the dates both
    providers' own pages set, and the same press sends 'leaving, joining, first payroll date' to the team's form.
    No name or email is asked; nothing is sent without a person pressing."""
    a, b = pg["pair"]
    an, bn = (next(p["name"] for p in PROVIDERS if p["slug"] == s) for s in (a, b))
    hist = reading(b, "time_stated", "Payroll-History-Reports")
    notice = reading(a, "leaving_notice_or_fees", "q4cdn")
    cl = reading(a, "w2_and_tax_forms", "switching-payroll-companies-checklist")
    e = html.escape
    src_ = lambda r, t: f'<a href="{e(r["url"])}" rel="noopener">{t}</a>, read {long(r["date_read"])}' if r else t
    facts = {"a": an, "b": bn, "hist": src_(hist, f"{bn}'s payroll history article"),
             "notice": src_(notice, f"{an}'s 2025 annual report"), "q": src_(cl, f"{an}'s switching checklist")}
    js = lambda x: json.dumps(x, ensure_ascii=False).replace("</", "<\\/")
    return (f'<section class="ask-box handoff" id="handoff" aria-labelledby="ho-q">\n<p class="eyebrow">Your handoff dates</p>\n'
            f'<p class="ask-q" id="ho-q">Leaving {e(an)} for {e(bn)}? Put in your first payroll date with {e(bn)}.</p>\n'
            f'<form method="post" action="{ASK_POST}" target="_blank" accept-charset="utf-8" onsubmit="return hoSend(this)">'
            f'<input type="hidden" name="entry.368672093" value="{e(url)}"><input type="hidden" name="entry.226594696" value="">'
            f'<p class="ho-row"><label>First payroll date with {e(bn)} <input type="date" name="ho_date" required></label></p>'
            f'<p class="ask-line"><button type="submit">Show my dates and send my switching request</button></p></form>\n'
            f'<ol class="ho-out" hidden></ol>\n'
            f'<p class="ask-done" role="status">Sent. The team reads every request; the dates above are yours to keep.</p>\n'
            f'<p class="ask-note">The dates come from the two providers\' own pages, linked in each line. The same press sends '
            f'"leaving {e(an)}, joining {e(bn)}" and your date to a Google form the team reads (it opens in a new tab), as a '
            f'switching request. No name or email is asked. Please leave out personal and payroll details.</p>\n</section>\n'
            f'<script>window.HO={js(facts)};var HOL={js(list(BANK_HOLIDAYS))};{HANDOFF_JS}</script>\n')


ASK_KINDS = ("question", "provider", "tracker", "offers")


AFTER_ANSWER = re.compile(r"<h2[^>]*>(?:The switch from [^<]* in order|[^<]* side by side|How much does [^<]* cost per month"
                          r"|[^<]*plans and prices, in its own terms|What [^<]* charges, as its pricing page"
                          r"|How [^<]* says to cancel)")   # Boardroom 12-09: the 18 cancel-<x> pages too


_TW = re.compile(r'<div class="tw">\s*<table[^>]*>\s*<thead>(.*?)</thead>(.*?)</table>', re.S)


def phone_tables(body):
    """Tables on a phone (owner, 2026-12-23). 162 tables on 224 pages hid columns at 390 points: every "switch from A to B" page the
    column "What it said", every "A vs B" page the second company, the price log what a price was before and after. A table of up to
    three columns, or four short ones, now shrinks to the screen (tw-p); with more, each row becomes a block in which every cell stands
    under its column's name (tw-s; the names travel as CSS variables, so the cells, the copies and the page's own scripts see the same
    table as before). Not touched: tables with a layout of their own (tw-n, and tw-l on the year-end page, whose test is read first)."""
    def words(x):
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()

    def one(m):     # a web address as a link's words may break after its slashes and dots, a mail address after its @
        t = re.sub(r"(<a [^>]*>)([^<\s]*/[^<\s]*)(</a>)", lambda a: a[1] + re.sub(r"(\w{16})(?=\w{5})", r"\1<wbr>", re.sub(r"([/.])(?=\w)", r"\1<wbr>", a[2])) + a[3], m[0])
        t = re.sub(r"(?<=[\w.+-]{4}@)(?=[\w-]+\.\w)(?![^<>]*>)", "<wbr>", t)
        if re.search(r'<div class="tw-[nl]"[^>]*>\s*$', body[max(0, m.start() - 80):m.start()]):
            return t
        names = [words(x) for x in re.findall(r"<th[^>]*>(.*?)</th>", m[1], re.S)]
        rows = [[words(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r, re.S)] for r in re.findall(r"<tr[^>]*>(.*?)</tr>", m[2], re.S)]
        if not names or not rows:
            return t
        if len(names) <= 3 or (len(names) == 4 and sum(len("".join(r)) for r in rows) / len(rows) <= 90):
            return t.replace('<div class="tw">', '<div class="tw tw-p">', 1)
        css = []
        for i, name in enumerate(names[1:], 2):
            longest = max([len(r[i - 1]) for r in rows if len(r) >= i] or [0])
            css.append(f"--c{i}:'" + name.replace("\\", "").replace("'", "\\27 ") + "'" + (f";--d{i}:inline-block" if longest <= 24 and len(name) <= 28 else ""))
        return t.replace('<div class="tw">', f'<div class="tw tw-s" style="{html.escape(";".join(css))}">', 1)
    return _TW.sub(one, body)


def page_html(pg, published, modified=None):
    url = SITE if pg["slug"] == "index" else f"{SITE}{pg['slug']}/"
    body, box = switchbox_split(calc_html(planner_html(to_html(pg["body"]))))
    if "<!--paste-->" in body:
        head, tail = body.split("<!--paste-->", 1)
        i = head.rfind('<div class="tw">')
        body = head[:i] + '<div class="tw-d">' + live_days(head[i:]).rstrip() + "</div>\n" + paste_box(pg["body"], url) + LAST_DAYS_JS + tail
    if "<!--lastdays-->" in body:
        head, tail = body.split("<!--lastdays-->", 1)
        i = head.rfind('<div class="tw">')
        table = live_days(head[i:])
        if pg["slug"] != "index":     # columns of words: the last day itself fits on a phone, and the headings wrap
            table = '<div class="tw-l">' + table.rstrip() + "</div>\n"
        if "<!--paste-days-->" in tail:     # the copy button stands under the table's note; the script marks both, so it comes after
            note, tail = tail.split("<!--paste-days-->", 1)
            body = head[:i] + table + note + paste_days_box(pg["body"], url) + LAST_DAYS_JS + tail
        else:
            body = head[:i] + table + LAST_DAYS_JS + tail
    while "<!--slim-->" in body:     # a table of short cells: every column shows on a phone without swiping
        head, tail = body.split("<!--slim-->", 1)
        i = head.rfind('<div class="tw">')
        body = head[:i] + '<div class="tw-n">' + head[i:].rstrip() + "</div>\n" + tail
    for mark in ("<!--january-box-->", "<!--january-line-->"):
        if mark in body:
            body = body.replace(mark, january_box(mark == "<!--january-box-->", pg["slug"]), 1)
    if "<!--my-bill-->" in body:
        body = body.replace("<!--my-bill-->", my_bill_box(), 1)
    if "<!--first-year-->" in body:
        body = body.replace("<!--first-year-->", first_year_box(), 1)
    if "<!--w2-forms-->" in body:
        body = body.replace("<!--w2-forms-->", w2_forms_box(), 1)
    if "<!--notice-box-->" in body:
        head, tail = body.split("<!--notice-box-->", 1)
        i = head.rfind('<div class="tw">')
        body = head[:i] + notice_box(head[i:].rstrip()) + tail
    if "<!--from-box-->" in body:
        body = body.replace("<!--from-box-->", from_box(pg["provider"]), 1)
    if "<!--paycheck-->" in body:
        body = body.replace("<!--paycheck-->", paycheck_box(), 1).replace("<!--paycheck-table-->", paycheck_table(), 1)
    if "<!--pay-calendar-->" in body and not pg.get("cta"):
        body = body.replace("<!--pay-calendar-->", pay_calendar_box(), 1)
    if "<!--state-box-->" in body:
        body = body.replace("<p><!--state-box--></p>", "<!--state-box-->").replace("<!--state-box-->", state_box(), 1)
    if "<!--my-last-day-->" in body and not pg.get("cta"):
        body = _MY_LAST_DAY.sub(lambda m: my_last_day_box(pg["body"], m[1]), body, 1)
    if "<!--checklist-print-->" in body:
        body = body.replace("<!--checklist-print-->", CHECKLIST_PRINT)
    if "<!--records-request-->" in body:
        body = _RECORDS_REQUEST.sub(lambda m: records_request_box(m[1]), body, 1)
    if "<!--notice-letter-->" in body:
        body = _NOTICE_LETTER.sub(lambda m: notice_letter_box(m[1]), body, 1)
    if "<!--handoff-->" in body and pg.get("pair"):
        body = body.replace("<!--handoff-->", handoff_req_html(pg, url), 1)
    kind = pg.get("type", "site")
    if pg.get("cta"):   # the same button near the top, after the opening paragraph, so a reader need not reach the end
        lead = f'<p class="lead-note">{to_html(pg["lead"])[3:-4]}</p>\n' if pg.get("lead") else ""
        l1, l2 = (lead, "") if pg.get("lead_on") == "cta" else ("", lead)
        bill, rest = bill_box(pg["cost"]) if pg.get("cost") in BILL else ("", "")     # opening, the reader's own month, the button, the others
        if "<!--pay-calendar-->" in body:     # the calendar comes before the button too
            body, bill = body.replace("<!--pay-calendar-->", "", 1), pay_calendar_box()
        if "<!--my-last-day-->" in body:      # and so does "Who runs your payroll now?"
            m = _MY_LAST_DAY.search(body)
            body, bill = body[:m.start()] + body[m.end():], my_last_day_box(pg["body"], m[1])
        top = bill + l1 + cta_html(pg["cta"], "top") + l2 + cta_html(pg.get("cta2"), "top") + rest + box + ("" if kind in ASK_KINDS else yes_no_html(url))
        # <!--button--> on a page says where that stands, so the answer in its title comes first (owner, 2026-12-22: a button between the question and the fee "felt like an ad")
        body = body.replace("<!--button-->", top, 1) if "<!--button-->" in body else body.replace("</p>", "</p>\n" + top, 1)
    # press2 helper 2026-12-07: on a page with a referral button, the next button after the top one sat below the
    # Sources list (word 3,219 of 3,535 on /switch-to-rippling/, 2,168 of 2,413 on the QuickBooks-to-Rippling page).
    # The same buttons now also sit where the answer a searcher came for ends (the in-order switch, the side-by-side
    # table, the price), counted as data-pos "after-answer"; and the end buttons sit above Sources, not under it.
    # moneypath helper 2026-12-08: the same for a page whose buttons are plain links (switch-to-<x>, <x> cost and
    # pair pages with no referral link): its next button after the top one sat 10 to 20 phone screens down.
    k = body.find('<section class="jb jb--l fb"')
    if pg.get("cta") and k >= 0:         # 12-22: under "Which payroll company do you have now?", right where the reader's own answer appears
        k = body.find("</script>", k) + 9
        same = {**pg["cta"], "note": pg["cta"]["note"] + (" It is the same link as at the top of this page, where two of Gusto's offers are set out." if pg["cta"]["sponsored"] and referee_html(pg["cta"]["key"]) else "")}
        body = body[:k] + "\n" + cta_html(same, "from-box") + body[k:]
    elif pg.get("cta"):
        m = AFTER_ANSWER.search(body)
        n = body.find("<h2", m.end()) if m else -1
        if n > 0:
            body = body[:n] + cta_html(pg.get("cta"), "after-answer") + cta_html(pg.get("cta2"), "after-answer") + "\n" + body[n:]
    end = cta_html(pg.get("cta"), "bottom") + cta_html(pg.get("cta2"), "bottom")
    if end and '<h2 id="sources">' in body:
        body, end = body.replace('<h2 id="sources">', end + '\n<h2 id="sources">', 1), ""
    nf = pg.get("notfound")     # F: the 404 page has no address of its own, so no canonical, og:url, Markdown copy or JSON-LD
    pg["card"] = None if (nf or pg["slug"] == "index") else preview_cards.card_for(pg["slug"], body, TODAY)    # (file, its words, its headline) or None: the general picture and the page's own title
    ld = [] if nf else json_ld(pg, url, published, modified or published)
    ld_html = "\n".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in ld)
    full_title = head_title(pg)          # A: a shorter <title> for search; the <h1> below keeps the full question
    e = html.escape
    md_url = f"{url}index.md"
    # the one-question box (owner review, 2026-12-04): a Google form owned by team@; the second field arrives filled with this page's address
    ask_url = ASK_FORM if nf else f"{ASK_FORM}?usp=pp_url&amp;entry.368672093={urllib.parse.quote(url, safe='')}"
    home = pg["slug"] == "index"
    if not nf and not home and kind in ASK_KINDS:     # V: the one-press box where the quick answers end. The one-line Yes/No that asked the same under the first button, before the answer, went on 12-22
        if box and not pg.get("cta") and body.lstrip().startswith("<p>"):   # the date-and-cost box, on a page without a button
            c = max(body.find("<script>window.CALC="), body.find("<script>window.PC="))     # the calculator page and the 2027 calendar: after the tool, not between the reader and its box (2026-12-21)
            c = body.find("</script>", body.find("</script>", c) + 9) + 9 if c >= 0 else body.find("</p>") + 4
            if pg["slug"] == "offers" and 'id="your-january"' in body:     # under the January box
                c = body.find("</script>", body.find(f"<script>{JAN_BOX_JS[:60]}")) + 9
            body = body[:c] + "\n" + box + body[c:]
        q = body.find('id="quick-answers"')
        n = body.find("<h2", q) if q >= 0 else -1
        n = n if n >= 0 else body.find('<h2 id="sources">')
        body = body[:n] + ask_box_html(url) + body[n:] if n >= 0 else body + "\n" + ask_box_html(url)
    if not home:
        body = phone_tables(body)
    wide = kind in ("tracker", "offers")
    rail = "" if (home or wide) else toc_html(body)
    # moneypath helper 2026-12-08: no page showed a button on its first screen (top button at 672 to 935 px on a
    # 1366x768 laptop, under the opening paragraph). On wide screens the page's first button, with its note, now heads
    # the side rail (first screen, and it stays in view with the rail). Counted as data-pos "rail".
    if rail and pg.get("cta"):
        # Boardroom 12-09: a paid (sponsored) second button heads the rail before a plain first one
        c2 = pg.get("cta2")
        first = c2 if (c2 and c2.get("sponsored") and not pg["cta"].get("sponsored")) else pg["cta"]
        rail = rail.replace('<aside class="rail">', '<aside class="rail">' + cta_html(first, "rail"), 1)
    if home:        # the provider index: the name set large, the searcher's question under it (same link, same words)
        body = re.sub(r'<li><a href="([^"]+)">(How do I switch to (.+?), and [^<]*)</a></li>',
                      r'<li><a href="\1"><span class="pn">\3</span> <span class="pq">\2</span></a></li>', body)
    sec_name, sec_url = crumb_trail(pg)[1]          # C: the visible trail links the same section the BreadcrumbList names
    sec = f'<a href="{BASE}#{sec_url.split("#")[1]}">{e(sec_name)}</a>' if sec_url else e(sec_name)
    eyebrow = "" if home else f'<p class="eyebrow crumb"><a href="{BASE}">Home</a><span aria-hidden="true"> / </span>{sec}</p>'
    self_links = "" if nf else (f'<link rel="canonical" href="{url}">\n'
                                f'<link rel="alternate" type="text/markdown" href="{md_url}">\n'
                                f'<link rel="alternate" type="application/rss+xml" title="{e(NAME)}: price and offer changes" href="{SITE}feed.xml">\n')
    robots = ('<meta name="robots" content="noindex">\n' if nf else
              '<meta name="robots" content="noindex,follow">\n' if is_noindex(pg) else
              '<meta name="googlebot" content="noindex,follow">\n' if is_google_noindex(pg) else
              '<meta name="robots" content="max-image-preview:large">\n')     # Google shows a page's picture at full width only where this stands (12-22)
    og_url = "" if nf else f'<meta property="og:url" content="{url}">\n'
    md_link = "" if nf else f'<li><a href="{md_url}">This page as Markdown</a></li>'
    og_img, og_alt, og_title = pg.get("card") or (OG_IMAGE, f"{NAME}. {STRAP}", None)
    og_title = og_title or pg["title"]      # the link card's own headline (cards.json); <title>, h1 and llms.txt keep theirs
    art_dates = "" if (home or nf) else (f'<meta property="article:published_time" content="{stamp(published)}">\n'
                                         f'<meta property="article:modified_time" content="{stamp(modified or published)}">\n')
    layout = "page" + (" wide" if wide else "") + (" has-rail" if rail else "")
    newest = counts()["day"]
    bar = ("Read from each provider's own pages", "Latest fact check: " + newest)
    if pg["slug"] == SITES_PAGE:      # this page is read several times a day, the providers' pages on days of their own
        bar = ("Read from each state agency's page", "Last read: " + sites_token("day").split(",")[0] + ", " + sites_token("hour").replace("Pacific time", "PT"))
    # U, dedupe helper 2026-12-08: the closing line was the same 42 words inside every article. A page whose own words
    # already say it is not advice gets one short line; any other keeps the advice sentence, short. Short site pages
    # (about, disclosure and the like) keep the whole line, so none of them loses words.
    if pg.get("type") not in ("provider", "question", "tracker", "offers", "home"):
        fine = (f"{ADVICE} It reports what each provider's own pages and official government pages said on the date shown. "
                "Pages change; open the source before you act, and ask your accountant about your own case.")
    elif "information, not tax, legal or payroll advice" in pg["body"]:
        fine = "Pages change; open the source before you act."
    else:
        fine = f"{ADVICE} Pages change; open the source before you act."
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(full_title)}</title>
<meta name="description" content="{e(pg['description'])}">
{robots}{self_links}<meta property="og:type" content="{'website' if home else 'article'}">
<meta property="og:title" content="{e(og_title)}">
<meta property="og:description" content="{e(pg['description'])}">
{og_url}{art_dates}<meta property="og:site_name" content="{e(NAME)}">
<meta property="og:image" content="{SITE}{og_img}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{e(og_alt)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{e(og_title)}">
<meta name="twitter:description" content="{e(pg['description'])}">
<meta name="twitter:image" content="{SITE}{og_img}">
<meta name="theme-color" content="#fbf9f2" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#151412" media="(prefers-color-scheme: dark)">
<link rel="icon" href="{BASE}favicon.ico" sizes="48x48">
<link rel="icon" href="{BASE}favicon.svg" type="image/svg+xml">
<link rel="preload" href="{BASE}{FONT}" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{BASE}style.css?v={CSS_V}">
{people_js(body)}{VERIFY}{ld_html}
{ANALYTICS}</head>
<body class="t-{e(kind)}">
<a class="skip" href="#main">Skip to the page</a>
<div class="bar"><div class="wrap"><span>{bar[0]}</span><span>{e(bar[1])}</span></div></div>
<header class="mast"><div class="wrap">
<a class="brand" href="{BASE}">{e(NAME)}</a>
<p class="strap">{e(STRAP)}</p>
</div></header>
<nav class="sections" aria-label="Sections"><div class="wrap">
<a href="{BASE}#providers">Providers</a><a href="{BASE}#questions">Questions</a><a href="{BASE}payroll-prices-today/">Prices today</a><a href="{BASE}offers/">Offers</a><a href="{BASE}payroll-cost-calculator/">Calculator</a><a href="{BASE}how-we-check-facts/">How we check</a>
</div></nav>
<main class="wrap" id="main">
<div class="head">
{eyebrow}
<h1>{e(pg['title'])}</h1>
<p class="meta"><span class="dot" aria-hidden="true"></span>Checked <time datetime="{pg['checked']}">{long(pg['checked'])}</time> against the sources linked on this page{checked_but(pg)}.{updated_html(pg, modified)} <a href="{BASE}how-we-check-facts/">How we check facts</a></p>{top_line(pg)}
</div>
{home_strip() if home else ''}
<div class="{layout}">
<article class="prose">
{body}
{end}
<p class="fine">{fine}</p>
</article>
{rail}
</div>
{related_html(pg)}</main>
<footer><div class="wrap">
<div class="cols">
<div><p class="brand2">{e(NAME)}</p><p>No payroll provider runs {e(NAME)} or approves what it says. A few can pay it a fee when a reader signs up through a link here, and each of those links says so. Provider names are the trademarks of their owners and are used only to say whose page was read.</p></div>
<div><p class="eyebrow">Prices and offers</p><ul><li><a href="{BASE}payroll-prices-today/">Prices today</a></li><li><a href="{BASE}offers/">Offers</a></li><li><a href="{BASE}payroll-switching-data/">Free data file</a></li><li><a href="{BASE}#providers">Provider pages</a></li><li><a href="{BASE}#questions">Questions</a></li></ul></div>
<div><p class="eyebrow">This site</p><ul><li><a href="{BASE}how-we-check-facts/">How we check facts</a></li><li><a href="{BASE}disclosure/">How this site earns</a></li><li><a href="{BASE}about/">About</a></li><li><a href="{BASE}contact/">Contact</a></li><li><a href="{BASE}privacy/">Privacy policy</a></li><li><a href="{BASE}terms/">Terms of use</a></li>{md_link}</ul></div>
</div>
<p class="colophon"><strong>One question: what did this page not answer?</strong> <a href="{ask_url}" rel="noopener nofollow">Tell us in one line</a> (a Google form; no name or email asked). Found a mistake? Write to <a href="mailto:team@payrollswitchguide.com">team@payrollswitchguide.com</a> or <a href="https://github.com/{REPO}/issues" rel="noopener">open an issue</a>, with the page address. <a href="{BASE}">Home</a></p>
<p class="colophon">Product names and trademarks belong to their owners. No payroll provider named on this site runs or endorses it. <a href="{BASE}disclosure/">How this site earns</a></p>
</div></footer>
</body>
</html>
"""


def updated_day(pg, modified):
    """llms8 helper 2026-12-08: the day the page's words last changed (G), when that is after its visible Checked date.
    26 live pages said "Checked December 4" while their dateModified and sitemap lastmod said December 8 (a build or
    wording change after the check). The page and its Markdown copy now show that day too, so the date a reader sees
    and the machine dates agree. The Checked date itself never moves without a re-check."""
    day = (modified or "")[:10]
    return day if re.fullmatch(r"\d{4}-\d\d-\d\d", day) and day > pg.get("checked", "") else ""


def top_line(pg):
    """`top_line: words` in the front matter: one line with a link, between the title and the text, for a reader whose link preview
    asked a question of its own (owner, 2026-12-23: the year-end page's picture asks about a payday on January 1, while the page
    opens with the last day to send payroll). It may hold {{when:..DATE|words}} and leaves the page when its days are over."""
    s = pg.get("top_line", "").strip()
    return '\n<p class="topline">' + re.sub(r"^<p>|</p>$", "", to_html(s).strip()) + "</p>" if s else ""


def checked_but(pg):
    """`checked_but: except where another date is given` in the front matter: a page whose table holds readings of other days
    says so in its top line (owner, 2026-12-22, after a second reader found the W-2 page's single date untrue for its table)."""
    return ", " + pg["checked_but"].strip() if pg.get("checked_but") else ""


def updated_html(pg, modified):
    day = updated_day(pg, modified)
    return f' Page updated <time datetime="{stamp(modified)}">{long(day)}</time>.' if day else ""


# ---------------------------------------------------------------- "passed" on a last day that is over (owner, 2026-12-21)
# <!--paste--> or <!--lastdays--> under a table of last days: a day that is over reads "December 21 (passed)". The build writes it
# for the days already over; LAST_DAYS_JS does the same in the reader's browser for the days that end before the next build. A day
# is over at 11:30 PM Eastern, the latest hour any of the six pages gives (OnPay). Undo: take the marker out of the page.
_LASTDAY = re.compile(r"\b(December|January) (\d{1,2})(?: to (\d{1,2}))?(?!\d| to \d|,? 20\d\d| \(passed)")
_LASTDAY_TABLE = re.compile(r"((?:^\|.*\n)+)(?=\n*<!--(?:paste|lastdays)-->)", re.M)


def _last_day(m):      # "December 21 to 23" is over when the 23rd is
    return date(2026 if m.group(1) == "December" else 2027, 12 if m.group(1) == "December" else 1, int(m.group(3) or m.group(2)))


def first_open_day():
    if os.environ.get("BUILD_TODAY"):
        return TODAY
    return (datetime.now(ZoneInfo("America/New_York")) + timedelta(minutes=30)).date()


def mark_last_days(body):
    """The page's own words with every day that is over marked, in the cells between the provider and the "Times" column."""
    first = first_open_day()
    def cell(c):
        c = _LASTDAY.sub(lambda m: m.group(0) + (" (passed)" if _last_day(m) < first else ""), c)
        return c.replace(" (passed) (", " (passed; ")
    def table(t):
        lines = t.group(1).splitlines()
        heads = [c.strip() for c in lines[0].strip().strip("|").split("|")]
        rows = [[c if i == 0 or heads[i].startswith("Times") else cell(c) for i, c in enumerate(ln.strip().strip("|").split("|"))] for ln in lines[2:]]
        return "\n".join(lines[:2] + ["|" + "|".join(r) + "|" for r in rows]) + "\n"
    return _LASTDAY_TABLE.sub(table, body)


def live_days(table):
    """The same table in HTML, its days that are still open named for the script below."""
    return re.sub(r"<td.*?</td>", lambda c: _LASTDAY.sub(lambda m: f'<span data-d="{_last_day(m)}">{m.group(0)}</span>', c.group(0)), table, flags=re.S)


LAST_DAYS_JS = ("<script>(function(){var d=document,k=new Date(Date.now()-162e5).toISOString().slice(0,10);"     # 11:30 PM EST is 04:30 UTC
                "d.querySelectorAll('[data-d]').forEach(function(e){if(e.getAttribute('data-d')>=k)return;var n=e.nextSibling,v=n&&n.nodeType===3?n.nodeValue:'';"
                "if(v.slice(0,2)===' (')n.nodeValue=' (passed; '+v.slice(2);else e.insertAdjacentText('afterend',' (passed)')});"
                "d.querySelectorAll('[data-text]').forEach(function(e){e.setAttribute('data-text',e.getAttribute('data-text').replace(/\\[\\[(.+?)\\]\\]/g,"
                "function(m,x){return x<k?' (passed)':''}))})})();</script>\n")


# ---------------------------------------------------------------- the January answer, from the payday table itself (owner, 2026-12-21)
# An assistant told a reader that this site "has inconsistent dates and wording": one page answered two headings down, the next
# said only that there is no deadline, and a paragraph under the table counted a second set of days. Every sentence that names
# the last days to start now comes from here, out of the table on JAN_PAGE, and moves by itself as days pass:
#   {{jan:5}} {{jan:8}} {{jan:15}}      the days still open for that payday, over the six providers: "between December 23 and 31"
#   {{jan:over5}}                       at how many of the six the last day for that payday is over, in words
#   {{jan:late}} {{jan:when}}           the first sentence of the "too late" page and of the January 1 page (no full stop)
#   {{jan:table}}                       the answer above the table itself
#   {{jan:late_short}} {{jan:when_short}}  the same, for the description lines
#   {{jan:8,Gusto}}                     one provider's own cell for that payday: "bank check by December 28, payroll by January 4"
JAN_PAGE = "is-it-too-late-to-switch-payroll-before-january-1"
JAN_WORDS = ("none", "one", "two", "three", "four", "five", "six")


def jan_open(day):
    """(the last days to start that are still open for the payday on January <day>, how many providers have none left)."""
    table = PASTE.search((ROOT / "content" / f"{JAN_PAGE}.md").read_text(encoding="utf-8")).group(1)
    lines = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in table.strip().splitlines()]
    col = next((i for i, c in enumerate(lines[0]) if re.fullmatch(rf"Payday \w+, January {day}", c)), None)
    first = first_open_day()
    if col is None:
        if date(2027, 1, day) > first:
            raise SystemExit(f"{{{{jan:{day}}}}}: the table on {JAN_PAGE} has no column for January {day}")
        return [], len(lines) - 2
    left, over = [], 0
    for c in lines[2:]:
        ok = [d for d in [_last_day(m) for m in _LASTDAY.finditer(c[col])][:-1] if d >= first]     # the last date is the day to send payroll
        left += ok
        over += not ok
    return sorted(left), over


def jan_token(arg):
    f = lambda d: d.strftime("%B %-d")
    def span(day, lead=True):
        left, _ = jan_open(day)
        if not left:
            return ""
        a, b = left[0], left[-1]
        if a == b:
            return ("on " if lead else "") + f(a)
        end = str(b.day) if a.month == b.month else f(b)
        return f"between {f(a)} and {end}" if lead else f"{f(a)} to {end}"
    if arg in ("5", "8", "15"):
        return span(int(arg))
    if arg.startswith("over"):
        return JAN_WORDS[jan_open(int(arg[4:]))[1]]
    if arg == "cell":           # both paydays in one table cell; a payday whose last day to start has passed drops out
        return "; ".join(f"payday January {JAN_PAYDAYS[i].day}: {jan_starts(i)}" for i in (0, 1) if jan_starts(i)) or "passed for paydays up to January 15"
    if arg == "who":            # the two payday lines of jan_who() alone, with the day they were counted on
        return f"Counted on {f(first_open_day())} from six providers' own pages:\n\n" + "\n".join(f"- {jan_who(i)}" for i in (0, 1))
    if arg == "whole,Gusto":    # on Gusto's January page, after its bank and payroll days
        r = next(x for x in jan_rows() if x[0] == "Gusto")
        left = [(i, d) for i, d in ((i, jan_by(r[3][i], r[9][i], r[9][i][3])) for i in (0, 1)) if d >= str(first_open_day())]
        return "By the two weeks Gusto's offer page shows, " + (f"the whole setup has to start earlier: by {' and by '.join(f'{f(date.fromisoformat(d))} for January {JAN_PAYDAYS[i].day}' for i, d in left)}."
                                                            if left else "the last day to start the whole setup has passed for both paydays.")
    who, last = "by the times six payroll providers publish", "the last day to start the bank setup"
    four = "by the times four of six payroll providers give"        # for the whole setup; QuickBooks and Square give none
    s8, s15 = span(8), span(15)
    over, w8, w15 = jan_open(8)[1], *map(jan_starts, (0, 1))
    if arg == "whole":          # after the first sentence of the January 1 page, which dates the bank step only: "stop there and you think you have until the 31st" (a test reader, 2026-12-22)
        days = " and ".join(f"{w} for January {d}" for w, d in ((w8, 8), (w15, 15)) if w)
        return f" The whole setup takes longer than that step: by the times four of the six give for it, the last day to start it is {days}." + ("" if first_open_day() >= date(2027, 1, 1) else " For a January 1 payday it is too late at all six.") if days else ""
    if arg == "bank":           # after the first sentence of the "too late" page, which dates the whole setup
        days = ", ".join(f"{span(d, False)} for January {d}" for d in (8, 15) if span(d))
        return f"One step, your bank account, has a last day of its own: {days}. [The table just below](#first-january-payday) has both days, company by company. " if days else ""
    if s8 and over >= 3:        # near the end the span is no longer that of "six providers"
        s8 += f" at the {JAN_WORDS[6 - over]} still open"
    if arg == "table":          # the answer above the box and the table
        if s8:              # which of the six, not a bare yes: one of four readers read "Yes" on the day five of the six had a condition (2026-12-22)
            both = [jan_who(0), jan_who(1)]
            some = " fit" in both[0]
            if both[0].split(":** ")[1] == both[1].split(":** ")[1]:        # one line instead of the same line twice
                both = [f"**Payday January 8 or 15:** {both[0].split(':** ')[1]}"]
            if first_open_day() < date(2027, 1, 1):     # a reader paid every other Friday looked for this one between the two buttons (2026-12-22)
                both.append("**Payday Friday, January 1:** by the same count it is too late at all six, so that pay stays with the company you have now. The money comes on December 31 or January 4: [what nine companies do](/payroll-year-end-checklist/#payday-january-1).")
            return (f"{'At some companies, yes.' if some else 'For January 15 at some companies, yes; for January 8 not by the times they give.'} Counted on {f(first_open_day())}, "
                    f"for the whole setup, from what the six companies' own pages say:\n\n" + "\n".join(f"- {x}" for x in both))
        if s15:
            who15 = jan_who(1)
            return (f"For January 15 {'at some companies, yes' if ' fit' in who15 else 'not by the times they give'}; for January 5 and 8 the last day has passed. Counted on {f(first_open_day())}, "
                    f"for the whole setup, from what the six companies' own pages say:\n\n- {who15}")
        return "No: by the times six providers publish, the last day to start has passed for paydays up to January 15."
    if arg == "late":
        if s8:                  # "Not at every company, if ...": is that a yes or a no? asked a test reader (2026-12-22)
            lead = f"At some companies there is still time, if your first January payday is January {8 if w8 else 15} or later"
            return (f"{lead}: {four}, the whole setup has to start by {w8} for a payday on January 8 and by {w15} for one on January 15" if w8 else
                    f"{lead}: {four}, the whole setup has to start by {w15} for a payday on January 15; for January 8 none of those times still fits")
        if s15:
            return (f"For a payday on January 8 it is, for one on January 15 not yet: {four}, the whole setup has to start by {w15}" if w15 else
                    f"For a payday on January 8 it is; for one on January 15 only one step is still open: {who}, the last day for your bank account falls {s15}, and none of the times they give for the whole setup still fits")
        return f"For a first payday up to January 15, 2027 it is: {who}, {last} has passed"
    if arg == "when":
        if s8:
            return (f"There is no single deadline, but your first January payday sets one: {who}, {last} falls {s8} for a payday on January 8 "
                    f"and {s15} for one on January 15, depending on the provider")
        if s15:
            return (f"There is no single deadline, but your first January payday sets one: {who}, {last} has passed for a payday on January 8 "
                    f"and falls {s15} for one on January 15, depending on the provider")
        return f"There was no single deadline, but the first January payday set one: {who}, {last} has passed for paydays up to January 15, 2027"
    m = re.fullmatch(r"(5|8|15),(.+)", arg)
    if m:                       # one provider's own cell: {{jan:8,Gusto}} is "bank check by December 28, payroll by January 4"
        table = PASTE.search((ROOT / "content" / f"{JAN_PAGE}.md").read_text(encoding="utf-8")).group(1)
        cells = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in table.strip().splitlines()]
        col = next((i for i, c in enumerate(cells[0]) if re.fullmatch(rf"Payday \w+, January {m[1]}", c)), None)
        row = next((c for c in cells[2:] if c[0].startswith(f"[{m[2]}]")), None)
        if row is None:
            raise SystemExit(f"{{{{jan:{arg}}}}}: no such provider in the table on {JAN_PAGE}")
        days = list(_LASTDAY.finditer(row[col])) if col is not None else []
        if not days or _last_day(days[-1]) < first_open_day():
            return "both last days have passed"
        if _last_day(days[0]) < first_open_day():
            return f"the last day to start the bank step, {days[0].group(0)}, has passed; payroll by {days[-1].group(0)}"
        return row[col][:1].lower() + row[col][1:]
    s15 = span(15, False)
    if arg in ("late_short", "when_short"):
        late = arg == "late_short"
        if s8 and w8:
            return f"{'There is still time at some companies: the' if late else 'No single deadline. By their own times, the'} whole setup has to start by {w8} for a January 8 payday, by {w15} for January 15."
        if w15:
            return f"{'For January 8 hardly.' if late else 'No single deadline.'} For a payday on January 15, 2027 the whole setup has to start by {w15}, by the times payroll providers publish."
        if s15:
            return (f"For January 15 only the bank step is still open: its last day is {s15}, by the times six providers publish. The whole setup takes longer." if late else
                    f"No single deadline. For a payday on January 15, 2027 only the bank step is still open, until {s15}, by the times six providers publish.")
        return ("The last days to start for the January 8 and 15 paydays have passed. "
                + ("The dates six providers gave, and the routes that are left." if late else "What each provider's own pages say about its setup time."))
    raise SystemExit(f"{{{{jan:{arg}}}}}: unknown part")


# ---------------------------------------------------------------- the copy button under a payday table (owner, 2026-12-21)
# For the bookkeeper or editor who wants to pass the January dates on: <!--paste--> under a payday table becomes a button that
# copies its last two paydays, ready for an email, a newsletter or a web page, with the provider's own page and the day it was
# read under each date. Made from the page's own table, so the two cannot differ. Undo: take <!--paste--> out of the page.
PASTE = re.compile(r"((?:^\|.*\n)+)\n*<!--paste-->\n*", re.M)
# which of the sources in a row's "times" cell speak of the bank step and which of the payroll step (0 = the first one)
PASTE_SRC = {"Gusto": ([1], [0]), "OnPay": ([1, 2], [0]), "Patriot Software": ([0], [0]), "QuickBooks Payroll": ([1], [0]),
             "Square Payroll": ([2], [0, 1]), "SurePayroll": ([1], [0])}
PASTE_COUNT = {"Gusto": 2, "OnPay": 3, "Patriot Software": 2, "QuickBooks Payroll": 2, "Square Payroll": 3, "SurePayroll": 3}


def paste_rows(body):
    """([payday, payday], [(provider, [(first step, its last day or days, last day to send payroll)], bank pages, payroll pages)], the day read)."""
    m = PASTE.search(body)
    lines = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in m.group(1).strip().splitlines()]
    cols = [i for i, c in enumerate(lines[0]) if c.startswith("Payday")][-2:]
    times = next(i for i, c in enumerate(lines[0]) if c.startswith("Times"))
    read = re.search(r"All pages in the table were read (\w+ \d+, \d{4})", body).group(1)
    rows = []
    for c in lines[2:]:
        name = re.match(r"\[([^\]]+)\]", c[0]).group(1)
        src = re.findall(r"\(\[source\]\((https?://[^)\s]+)\)\)", c[times])
        if len(src) != PASTE_COUNT[name]:
            raise SystemExit(f"copy button: {name} has {len(src)} sources in the payday table, expected {PASTE_COUNT[name]}; set PASTE_SRC again")
        steps = []
        for i in cols:
            ds = re.findall(r"(?:December|January) \d+", c[i])
            if len(ds) not in (2, 3):
                raise SystemExit(f"copy button: cannot read {name}'s dates in {c[i]!r}")
            steps.append(("Apply for direct deposit by" if name.startswith("Patriot") else "Start the bank check by", ds[:-1], ds[-1]))
        rows.append((name, steps, [src[k] for k in PASTE_SRC[name][0]], [src[k] for k in PASTE_SRC[name][1]]))
    return [lines[0][i].replace("Payday ", "") + ", 2027" for i in cols], rows, read


def paste_box(body, url):
    days, rows, read = paste_rows(body)
    here = url + "?utm_source=table"
    iso = lambda s: str(_last_day(_LASTDAY.match(s)))
    over = lambda s: iso(s) < str(first_open_day())
    day = lambda s: f"<b>{s}</b> (passed)" if over(s) else f'<b data-d="{iso(s)}">{s}</b>'
    txt = lambda s: s + (" (passed)" if over(s) else f"[[{iso(s)}]]")      # LAST_DAYS_JS turns [[day]] into the mark or into nothing
    # two dates: Patriot's review of a direct deposit application takes 5 to 7 business days, and the table gives both
    span = lambda ds, f=day: f(ds[0]) if len(ds) == 1 else f"{f(ds[0])} if its review takes 7 business days, {f(ds[1])} if it takes 5"
    link = lambda us, w: " and ".join(f'<a href="{html.escape(u)}" rel="noopener">{w if i == 0 else "more"}</a>' for i, u in enumerate(us))
    cell = "border:1px solid #bbb;padding:8px 10px;text-align:left;vertical-align:top"
    small = "font-size:12px;color:#555"
    tr, tx = [], []
    for name, steps, bank, pay in rows:
        srcs = (f"{name}'s own page: {link(bank, 'both times')}" if bank == pay else
                f"{name}'s own pages: {link(bank, 'bank check')}, {link(pay, 'payroll')}")
        tr.append(f'<tr><th scope="row" style="{cell}">{name}</th>' + "".join(
            f'<td style="{cell}">{w} {span(ds)}<br>Send payroll by {day(p)}<br><span style="{small}">{srcs}, read {read}</span></td>' for w, ds, p in steps) + "</tr>")
        tx.append(f"{name}: " + "; ".join(f"payday {d.split(', ')[1]}: {w[0].lower() + w[1:]} {span(ds, txt)}, send payroll by {txt(p)}" for d, (w, ds, p) in zip(days, steps))
                  + f".\n{name}'s own page{'' if len(set(bank + pay)) == 1 else 's'}, read {read}:\n" + "\n".join(dict.fromkeys(bank + pay)))
    title = "Last dates for the first January 2027 payday, by payroll provider"
    note = ("Counted back from each payday at the longest time each provider's own page gives, with weekends, December 25 and January 1 left out. "
            "Bank and payroll steps only; the whole setup can take longer. ADP, Paychex and Rippling are not listed: the pages read do not say how "
            "many days before payday a new customer has to send payroll.")
    out = (f'<p style="margin:0 0 8px"><b>{title}</b></p><table style="border-collapse:collapse;font-size:14px;line-height:1.45"><thead><tr><th scope="col" style="{cell}">Provider</th>'
           + "".join(f'<th scope="col" style="{cell}">Payday {d}</th>' for d in days) + "</tr></thead><tbody>" + "".join(tr) + "</tbody></table>"
           f'<p style="margin:8px 0 0;{small}">{note} Source: <a href="{here}">Payroll Switch Guide</a>.</p>')
    text = title + "\n\n" + "\n\n".join(tx) + f"\n\n{note}\nSource: Payroll Switch Guide, {here}\n"
    return copy_box("Copy the January 8 and 15 dates into an email, a newsletter or a web page. Each date comes with the provider's own page "
                    "and the day we read it.", text, out)


# ---------------------------------------------------------------- the January box: last day to start and listed price together (owner, 2026-12-22)
# A reader who comes from a letter lands on a table of days; the price for their own number of people was three pages away. The box shows both
# on a phone's first screen, from what the site already holds: the days from the payday table on JAN_PAGE (paste_rows), the prices from ONE.
# <!--january-box--> is the whole box, above that table; <!--january-line--> is one sentence with the ranges, on another page. Providers A to Z,
# never by price; no partner link in it. It goes by itself when the last day for both paydays is over. Undo: take the marker out of the page.
JAN_PLAN = {"Gusto": ("Gusto", "gusto", "Simple"), "OnPay": ("OnPay", "onpay", "Payroll Essentials"),
            "Patriot Software": ("Patriot", "patriot", "Full Service Payroll"), "QuickBooks Payroll": ("QuickBooks", "quickbooks-payroll", "Workforce Payroll"),
            "Square Payroll": ("Square", "square-payroll", "Full-service payroll"), "SurePayroll": ("SurePayroll", "surepayroll", "Full Service")}
JAN_BOX_PEOPLE = 5
JAN_BOX_OPEN = 3     # the box opens at the first payday while this many providers can still be started for it, then at the next one
# The whole setup, beside the last day for the bank step (owner, 2026-12-22): four readers walked the site as owners who have to be on a new payroll in January, and
# three of them left on a company's own page, because "two to four weeks" or "not stated" stood there against the day in this table. Now the table says it first.
# name: (the words, shortest and longest time as jan1_fit() takes them, the day it runs to, what the newest 'time_stated' readings must hold; else the build stops until the
# line is written again). "run": its words end with the first payroll run ("first live payroll run"), so it is set against the last day to send payroll. "payday": they count to
# the payday itself (Gusto's timeline ends with "Day 14: your team gets paid"; OnPay's week lies before the first check date). No longest time: a minimum ("at least one week").
# Gusto's short end is the 2 weeks, not the survey's "less than seven days" on its switching page, and its long end the glossary's 6 weeks, a general sentence counted
# like SurePayroll's (2026-12-23: until then the company that pays us was counted more kindly).
# A planning lead is no setup time (QuickBooks' month covers looking for a provider, too). All after a fact check of 2026-12-22.
JAN_TIME = {
    "Gusto": ("2 to 6 weeks for most companies, by its glossary; 2 weeks from the kickoff with its team until your team is paid, by its offer page; less than a week, by its switching page", "14d", "42d", "payday", ("Less than seven days", "Switch within 2 weeks", "Your team gets paid")),
    "OnPay": ("its help page recommends a first payday at least 1 week away", "7d", "", "payday", ("first check date at least one week away",)),
    "Patriot Software": ("6 to 15 business days to the first payroll run, the steps in its guide added up", "6bd", "15bd", "run",
                         ("data gathering 2-5 business days", "import and setup 3-7 business days", "payroll test 1-3 business days")),
    "QuickBooks Payroll": ("its pages give no time for it; its blog says to plan at least a month ahead", "", "", "", ("plan at least one month ahead", "No overall setup time is stated")),
    "Square Payroll": ("its pages give no time for it", "", "", "", ("No overall time to switch or set up is stated",)),
    "SurePayroll": ("2 to 4 weeks from the decision to the first payroll run, for most switches, by its blog", "14d", "28d", "run", ("most payroll transitions take two to four weeks from decision to first live payroll run",)),
}
# what a reader of one company's own page has to know beside its January days, from the same readings
JAN_NOTE = {"Patriot Software": "Its review of the application takes 5 to 7 business days: the last day shown counts on 5, and on a bank it can link at once.",
            "SurePayroll": "Its year-end article says payroll is likely due several business days before the payday, so ask for your day."}
JAN_PAYDAYS = (date(2027, 1, 8), date(2027, 1, 15))


def jan_by(days, t, size):
    """The last day to start so that a setup of `size` days still ends in time: counted back from t's day, never on a weekend or a bank holiday, never later than the last day for the bank
    check. Two of two test readers read "Last day to start: December 28" above "2 weeks until your team is paid", with the payday on January 8 (2026-12-22). The box's script counts the same way."""
    off = lambda x: x.weekday() > 4 or x.isoformat() in BANK_HOLIDAYS
    d, n = date.fromisoformat(t[1]), size
    while n or off(d):
        d -= timedelta(days=1)
        n -= 1 if n and (t[0] == "d" or not off(d)) else 0
    return min(str(d), max(days))


def jan_time(name, send):
    """(the words, [[unit, the day it is set against, longest or 0 where none is given, shortest] for January 8 and 15]; [] where no time is stated). send: the last days to send payroll."""
    words, short, long_, upto, held = JAN_TIME[name]
    said = " ".join(r["value"] for r in rows(JAN_PLAN[name][1], "time_stated"))
    if any(w not in said for w in held):
        raise SystemExit(f"JAN_TIME: the newest 'time_stated' readings of {name} no longer say {held}. Read the time and write its line again")
    if not short:
        return words, [[], []]
    size = lambda x: int(re.match(r"\d+", x).group(0)) if x else 0
    return words, [["bd" if short.endswith("bd") else "d", s if upto == "run" else d.isoformat(), size(long_), size(short)] for d, s in zip(JAN_PAYDAYS, send)]


def jan_size(t):
    unit, _, _, least = t
    return f"{least} business days" if unit == "bd" else f"{least} days" if least % 7 else f"{least // 7} week{'' if least == 7 else 's'}"


def jan_fits(short, i, days, t, first):
    """Does the whole setup still end before the payday, and by which day does it have to start? On the companies' own pages; the table has the day in its column (jan_start()).
    A company that asks for "at least" a time gets the same words as one whose longest time fits: both fit by what their pages say (fact reading, 2026-12-23)."""
    day, said = JAN_PAYDAYS[i].strftime("%B %-d"), lambda d: date.fromisoformat(d).strftime("%B %-d")
    if not any(d >= first for d in days):
        return f"The last day to start for {day} has passed; ask {short} whether it still works."
    if not t:
        return f"Ask {short} whether {day} works."
    most, least = t[2:]
    by = jan_by(days, t, most or least)
    if first <= by:
        return f"By the times its pages give, it fits before {day} if you start by {said(by)}."
    by = jan_by(days, t, least)
    if first <= by:
        return f"It fits before {day} only if it takes no more than {jan_size(t)} and you start by {said(by)}."
    return f"Even {jan_size(t)} is longer than the time left; ask {short} whether {day} works."


def jan_start(short, i, days, t, first):
    """(the column "Start by", the verdict under the company, the last day for the bank account). One day to act on in each row: five of five test readers stumbled over
    "December 31" in the column above "start by December 23" (2026-12-22), one over "START BY December 31" beside "by December 29 to 31" (Patriot's 7-day and 5-day review, 2026-12-23):
    the line names the later day and says when the earlier one counts. The box's script says the same three."""
    if len(days) > 1 and short != "Patriot":
        raise SystemExit(f"{short} has two last days for the bank account; the words 'if its review takes 7 business days' are Patriot's")
    said, f, ok = jan_fits(short, i, days, t, first), lambda d: date.fromisoformat(d).strftime("%B %-d"), sorted(d for d in days if d >= first)
    bank = f(max(days)) + (f" ({f(ok[0])} if its review takes 7 business days)" if len(ok) > 1 else "")
    by = re.search(r" (?:if|and) you start by (\w+ \d+)\.$", said)
    return (by[1] if by else "passed" if " has passed; " in said else "ask"), said[:by.start()] + "." if by else said, bank


def jan_who(i):
    """'**Payday January 8:** Gusto (start by December 24) and OnPay (December 24) fit by the times their pages give; Patriot (December 23) fits if it takes no more than 6 business days;
    SurePayroll (December 23) if it takes no more than 2 weeks; QuickBooks and Square give no time, so ask.' From jan_fits()."""
    first, day, kinds = str(first_open_day()), JAN_PAYDAYS[i].strftime("%B %-d"), {}
    for r in jan_rows():
        said = jan_fits(r[0], i, r[3][i], r[9][i], first)
        by = re.search(r"start by (\w+ \d+)\.$", said)
        kinds.setdefault(said.split(" ")[0], []).append((r[0], by and by[1], jan_size(r[9][i]) if r[9][i] else ""))
    full, short, ask, long_, late = (kinds.get(k, []) for k in ("By", "It", "Ask", "Even", "The"))
    names, one = lambda x: and_list(n for n, _, _ in x), lambda x: len(x) == 1
    dated = and_list(f"{n} ({'' if k else 'start by '}{d})" for k, (n, d, _) in enumerate(full))
    out = [f"{dated} {'fits by the times its' if one(full) else 'fit by the times their'} pages give" if full else ""]
    out += [f"{n} ({'' if full or k else 'start by '}{d}) {'' if k else 'fits '}if it takes no more than {size}" for k, (n, d, size) in enumerate(short)]
    out += [f"at {n}, even {size} is longer than the time left, so ask" for n, _, size in long_]
    out += [f"the last day to start has passed at {names(late)}" if late else "", f"{names(ask)} {'gives' if one(ask) else 'give'} no time, so ask" if ask else ""]
    return f"**Payday {day}:** " + "; ".join(x for x in out if x) + "."


def jan_starts(i):
    """The last days to start the whole setup for that payday, at the companies whose own time still fits: "December 23 or 24", "December 30 to January 4"; "" when none does."""
    first = str(first_open_day())
    days = sorted(_last_day(_LASTDAY.match(d)) for d in {jan_start(r[0], i, r[3][i], r[9][i], first)[0] for r in jan_rows()} - {"ask", "passed"})
    if not days:
        return ""
    a, z, f = days[0], days[-1], lambda d: d.strftime("%B %-d")
    return f(a) if a == z else f"{f(a)} {'or' if (z - a).days == 1 else 'to'} {z.day if a.month == z.month else f(z)}"


def jan_rows():
    """[(short name, switch page, price page, [the days to start for January 8, for January 15], base, per person, taxes, day the price was read, whole setup in words,
    jan_time()'s numbers for January 8 and for January 15)]."""
    md = (ROOT / "content" / f"{JAN_PAGE}.md").read_text(encoding="utf-8")
    page = dict(re.findall(r"^\| \[([^\]]+)\]\((/[^)]+)\)", PASTE.search(md).group(1), re.M))
    one = {(x[2], x[3]): x for x in one_rows()}
    out = []
    for name, steps, _, _ in paste_rows(md)[1]:
        short, slug, plan = JAN_PLAN[name]
        x = one[slug, plan]
        out.append((short, page[name], price_spot(slug), [[str(_last_day(_LASTDAY.match(d))) for d in s[1]] for s in steps], x[4], x[5], x[6], x[8]["date_read"],
                    *jan_time(name, [str(_last_day(_LASTDAY.match(s[2]))) for s in steps])))
    return sorted(out, key=lambda r: r[0].lower())


def jan_when(days, first):
    """The last day or days to start that are still open: "December 28", "December 21 to 23" or "passed"."""
    ok = [date.fromisoformat(d) for d in days if d >= first]
    f = lambda d: d.strftime("%B %-d")
    return "passed" if not ok else f(ok[0]) if ok[0] == ok[-1] else f"{f(ok[0])} to {ok[-1].day if ok[0].month == ok[-1].month else f(ok[-1])}"


# Under SurePayroll's button (owner, 2026-12-23): a reader who was leaving Paychex nearly picked it without knowing. check.py holds it to the reading of Paychex's home page.
SURE_IS_PAYCHEX = '<span class="ref-note">SurePayroll belongs to <a class="tx" href="https://www.paychex.com/" rel="noopener">Paychex</a>.</span>'
JAN_GO = "when-to-switch-payroll-to-start-january-1"     # the one page whose box also has a way out per provider: the January button leads here


def jan_go(name):
    """The line under a provider's row on JAN_GO (owner, 2026-12-22): its approved, disclosed referral link, or a plain link to its own pricing page.
    Every row has one, in the same style and A to Z, whoever pays this site; each says beside it which kind it is."""
    p = next(p for p in PROVIDERS if p["slug"] == JAN_PLAN[name][1])
    c = cost_cta(p)
    rel, note = (("sponsored nofollow noopener", f"Paid link: {html.escape(p['name'])} may pay this site a fee.") if c["sponsored"]
                 else ("noopener", "Not a paid link."))
    return (f'<tr class="jb-o"><td colspan="3"><a href="{html.escape(c["url"])}" rel="{rel}" target="_blank" data-out="{c["key"]}" data-pos="january">'
            f'Go to {JAN_PLAN[name][0]}{" (referral link)" if c["sponsored"] else ""}</a> <span class="ref-note">{note}</span>'
            + ('<span class="ref-note">Its three free months are a separate offer: <a class="tx" href="#jb-free">see below</a>.</span>' if c["sponsored"] and referee_limit(p["slug"]) else "")
            + (SURE_IS_PAYCHEX if p["slug"] == "surepayroll" else "") + '</td></tr>')


def jan_offers():
    """{short name: "Offer: 3 months free; account by January 31, 2027. "} for the box on /offers/, in the words of the first-12-months table, held there to the newest readings."""
    out, said = {}, {x[0]: x[7] for x in first_year()}
    for short, slug, _ in JAN_PLAN.values():
        words = re.sub(r", counted with no fee per person, as its offer terms say \(.*?\)", "", said[BILL_NAMES[slug]])
        out[short] = f"No offer shown on its pages. " if words == "no offer shown" else f"Offer: {html.escape(words)}. "
    return out


def january_box(full, slug=""):
    first, rows, n = str(first_open_day()), jan_rows(), JAN_BOX_PEOPLE
    left = [sorted(d for r in rows for d in r[3][i] if d >= first) for i in (0, 1)]
    if not left[0] and not left[1]:
        return ""
    i, days = (0 if sum(any(d >= first for d in r[3][0]) for r in rows) >= JAN_BOX_OPEN else 1), ("January 8", "January 15")
    price = lambda r: r[4] + r[5] * n
    data = json.dumps([[r[3], r[4], r[5], r[9], r[0]] for r in rows])
    field = f'<label for="jb-n">People you pay</label><input id="jb-n" type="number" inputmode="numeric" min="1" max="1000" step="1" value="{n}">'
    there = f"{BASE}{JAN_PAGE}/"
    if full:
        tax = "; ".join(f"{r[0]}: {re.sub('^Yes, ', '', r[6])[:1].lower() + re.sub('^Yes, ', '', r[6])[1:].replace('; ', ', and ')}" for r in rows if r[6] != "Yes")
        read = and_list(long(d) for d in sorted({r[7] for r in rows}))
        go = {JAN_PLAN[k][0]: jan_go(k) for k in JAN_PLAN} if slug == JAN_GO else {}
        deal = jan_offers() if slug == "offers" else {}       # no partner link stands on that page
        early = ("" if first > "2027-01-01" or slug == JAN_PAGE else          # paid every Friday: "nothing says who pays my people that day" (a test reader, 2026-12-22); the other page has it in its list
                 f'<p class="jb-y">Paid on Friday, January 1, too? It is a bank holiday, and by the same count too late at all six, so that pay stays with your present company. <a href="{BASE}payroll-year-end-checklist/#last-day-2026-payroll">That company\'s last day to send payroll for money on December 31.</a></p>')
        box = (f'<section class="jb{" jb--o" if go else ""}" id="your-january" aria-label="The day to start by, the whole setup and the listed price, by provider">'
               '<div class="jb-f" id="jb-f" hidden><fieldset><legend>First payday</legend>'
               + "".join(f'<button type="button" value="{k}" aria-pressed="{"true" if k == i else "false"}">{d}</button>' for k, d in enumerate(days))
               + f'</fieldset><p>{field}</p></div>' + early +
               f'<div class="tw"><table><thead><tr><th scope="col">Provider</th><th scope="col">Start by</th><th scope="col"><span id="jb-h">{n} people</span>, a month</th></tr></thead><tbody id="jb-t">'
               + "".join(f'<tr><th scope="row"><a href="{r[1]}">{r[0]}</a></th><td>{by}</td><td><a href="{r[2]}">{money(price(r))}</a></td></tr>'
                         f'<tr class="jb-w"><td colspan="3">{deal.get(r[0], "")}Whole setup: {r[8]}. {"Direct deposit applied for" if r[0] == "Patriot" else "Bank account entered"} by <span>{bank}</span>. <b>{fits}</b></td></tr>'
                         + go.get(r[0], "") for r in rows for by, fits, bank in [jan_start(r[0], i, r[3][i], r[9][i], first)])
               + '</tbody></table></div>' + ("" if go else f'<p class="jb-y"><b>To start with one of them:</b> <a href="{BASE}{JAN_GO}/#your-january">the same table with a button to each company</a>; referral links are marked there.</p>')
               + f'<p class="jb-y">{_words(sum(s.startswith("Offer: ") for s in jan_offers().values())).capitalize()} of the {_words(len(rows))} have an offer for new customers. '
               f'<a id="jb-y" href="{BASE}switch-payroll-before-january-1/#first-12-months">What the first 12 months cost with each offer, for <span>{n} people</span></a></p>'
               f'<div class="jb-s jb-k"><p>A to Z, for a first payday on <span id="jb-p">{days[i]}</span>.</p>'
               '<p><b>Start by:</b> the day the whole setup has to begin to be done in time, by the time that company\'s own pages give. This site counted it back from the payday, or from the last day to send payroll where the time runs to the first payroll run; it is never later than the day for the bank account. For Patriot, this site added up the steps in its guide. <b>Ask:</b> the pages give no time, or a longer one than is left. A day ends here at 11:30 PM Eastern time. Only the company can confirm a date '
               f'(<a href="{BASE}{JAN_GO}/#setup-times">each time with its source</a>).</p>'
               '<p><b>Bank account entered by:</b> the last day for that one step. The company checks the account before it can pay anyone; the whole switch can take longer than that check. At Patriot the step is the application for direct deposit; its review takes 5 to 7 business days, and the day shown counts on 5 and on an instant bank link'
               + (".</p>" if slug == JAN_PAGE else f' (<a href="{there}#first-january-payday">each day with its source</a>).</p>')     # there the table stands right below
               + f'<p><b>Price:</b> the lowest listed plan that files payroll taxes for you ({tax}), read {read}, before add-ons (<a href="{BASE}payroll-cost-calculator/">every plan with its source</a>) and before offers.</p>'
               + (f'<p id="jb-free">{referee_limit("gusto").replace("<!--rg--> ", "<!--rg-->", 1)}</p>' if go else "")
               + '</div></section>\n')
    else:
        lo, hi = min(map(price, rows)), max(map(price, rows))
        box = ('<section class="jb jb--l" id="your-january" aria-label="Changing provider for January">'
               f'<p class="jb-f" id="jb-f" hidden><b>Changing provider for January?</b> {field}</p>'
               f'<p class="jb-a" aria-live="polite">For a first payday on <span id="jb-p">{days[i]}</span>, the last day for the first step, your bank account, is <b id="jb-w">{jan_when([left[i][0], left[i][-1]], first)}</b>, by provider; the whole switch can take longer. '
               f'Listed price with the payroll taxes filed, for <span id="jb-h">{n} people</span>: <b id="jb-m">{money(lo)} to {money(hi)}</b> a month. '
               f'<a id="jb-go" href="{BASE}{JAN_GO}/#your-january">Six providers, side by side</a>.</p></section>\n')
    return box + f"<script>window.JB={data};</script>\n<script>{JAN_BOX_JS}</script>\n"


# ---------------------------------------------------------------- the bill box on the cost pages (owner, 2026-12-22)
# A cost page's prices can be repeated whole in an assistant's answer; a reader's own bill cannot. Under the opening: type how many people
# you pay, and see each of the provider's listed plans for that number. Then the page's button, then what the same number lists at the others.
# The same order on every page, whoever pays this site.
# "Others": every provider whose own page lists a regular monthly base fee plus a fee per person for a plan that files federal and state
# payroll taxes, A to Z, never by price. No partner link in the box. The January box and the calculator hand their number over (?people=), but only one
# that is not the 5 every page starts with: robots run the script too, and would find a second address for each page.
# The two sentences that open the page come from the same readings. Undo: empty BILL, and take "opening: answer" out of the pages.
BILL_NAMES = {"adp": "Roll by ADP", "gusto": "Gusto", "justworks": "Justworks", "onpay": "OnPay", "patriot": "Patriot", "quickbooks-payroll": "QuickBooks",
              "square-payroll": "Square", "surepayroll": "SurePayroll", "wave-payroll": "Wave"}
BILL = {    # provider: its opening, where f(plan, "person") is "$49 a month plus $7 per person" and f(plan) "$49 plus $7"; None: the page writes its own
    "adp": None,
    "gusto": lambda f: f"At its listed prices, Gusto costs {f('Simple', 'person')} on Simple, {f('Plus')} on Plus and {f('Premium')} on Premium",
    "justworks": lambda f: f"At its listed price, Justworks costs {f('Payroll', 'employee')} for payroll alone; its PEO plans, which add HR and benefits, are in the table below",
    "onpay": lambda f: f"At its listed price, OnPay costs {f('Payroll Essentials', 'worker')} for Payroll Essentials, its one base plan; add-ons and bundles come on top",
    "patriot": lambda f: f"At its listed prices, Patriot Software costs {f('Full Service Payroll', 'worker')} on Full Service Payroll, where Patriot files the payroll taxes, or {f('Basic Payroll')} on Basic Payroll, where you file them yourself",
    "quickbooks-payroll": lambda f: f"At its regular prices, QuickBooks Payroll costs {f('Workforce Payroll', 'employee')} on Workforce Payroll, {f('Workforce Premium')} on Workforce Premium and {f('Workforce Elite')} on Workforce Elite",
    "square-payroll": lambda f: f"At its listed price, Square Payroll costs {f('Full-service payroll', 'person paid')} for full-service payroll, with the payroll taxes filed for you",
    "wave-payroll": lambda f: f"At its listed price, Wave Payroll costs {f('US payroll', 'active employee')} in the US, with the payroll taxes filed for you",
    "surepayroll": lambda f: f"At its listed prices, SurePayroll costs {f('Full Service', 'employee')} on Full Service, where it files the payroll taxes, or {f('No Tax Filing')} on No Tax Filing, where you file them yourself",
}
BILL["rippling"] = lambda f: f"Rippling lists payroll from {f('Payroll, starting at', 'person')}; the price you pay is in its quote"
BILL["buddy-punch"] = lambda f: (f"Buddy Punch sells payroll as an add-on for {f('Payroll add-on', 'person')}, on top of a time-tracking plan that starts at "
                                 f"{f('Starter time-tracking plan')} per person, billed monthly")
BILL_OWN = {"rippling": "Rippling", "buddy-punch": "Buddy Punch"}       # a box on their own page, but in no other page's list: a starting price, and an add-on to another plan
BILL_SELF = ("Basic Payroll", "No Tax Filing")      # plans where the employer files the payroll taxes
BILL_PEOPLE = 5


def bill_others(slug):
    """[(name, price page, base, per person, reading)], A to Z, without this provider."""
    out = [(BILL_NAMES[x[2]], price_spot(x[2]), x[4], x[5], x[8]) for x in one_rows()
           if x[2] != slug and x[2] in BILL_NAMES and x[6].startswith(("Yes", "Federal and state"))]
    return sorted(out, key=lambda x: x[0].lower())


def bill_own(slug):
    """[(plan, base, per person, reading)], as the provider lists them. Rippling's is a starting price; Buddy Punch's payroll needs a time plan, so the two are added up."""
    if slug not in BILL_OWN:
        return [(plan, b, e, r) for r, plan, b, e, _ in listed_rates(slug)]
    words = {"rippling": r"Starting at \$(?P<e>\d+(?:\.\d\d)?) per user per month, plus a \$(?P<b>\d+(?:\.\d\d)?) per month base fee",
             "buddy-punch": r"Starter \$(?P<e>\d+\.\d\d), .* per user per month billed monthly, .* each plus a \$(?P<b>\d+(?:\.\d\d)?) base fee per month"}[slug]
    hit = [(r, m) for r in public_rows(slug, "plan") for m in [re.search(words, r["value"])] if m]
    if not hit:
        raise SystemExit(f"the box on /{cost_slug(slug)}/ cannot read its price: the newest 'plan' readings of {slug} no longer say it in the words bill_own() looks for")
    r, m = hit[0]
    b, e = float(m["b"]), float(m["e"])
    if slug == "rippling":
        return [("Payroll, starting at", b, e, r)]
    ar, _, ab, ae, _ = next(x for x in listed_rates(slug) if x[1].startswith("Payroll add-on"))
    return [("Payroll add-on", ab, ae, ar), ("Starter time-tracking plan", b, e, r), ("Both together", ab + b, ae + e, r)]


def bill_sentence(slug):
    if slug == "rippling":
        return f"This page works out that starting price for the number of people you pay, next to {_words(len(bill_others(slug)))} other providers."
    if slug == "buddy-punch":
        return f"This page adds the two up for the number of people you pay, next to {_words(len(bill_others(slug)))} other providers."
    if slug == "adp":
        return (f"To hold next to a RUN quote, this page works out what Roll by ADP and {_words(len(bill_others(slug)))} other providers list a month "
                f"for your number of people.")
    return f"This page works out your month for the number of people you pay, next to {_words(len(bill_others(slug)))} other providers."


def bill_lead(p):
    """The opening of a cost page with the box: the listed prices, their source and day, and what the page works out."""
    lr = {plan: (b, e, r) for plan, b, e, r in bill_own(p["slug"])}
    used = []

    def f(plan, unit=""):
        b, e, r = lr[plan]
        used.append(r)
        return f"{money(b)} a month plus {money(e)} per {unit}" if unit else f"{money(b)} plus {money(e)}"
    say, pages = BILL[p["slug"]](f), {}
    for r in used:
        pages.setdefault(r["url"], r)
    src_ = "; ".join(f"[{p['name']}'s {'small-business' if 'small-business' in u else 'pricing' if i == 0 else 'switch'} page]({u}), read {long(r['date_read'])}" for i, (u, r) in enumerate(pages.items()))
    more = "".join(f" A second {p['name']} page showed other figures for the same plans: {said(o)} (That line is from {src(o)}, read "
                   f"{long(o['date_read'])}.)" for o in public_rows(p["slug"], "plan_on_other_page"))
    if p["slug"] == "buddy-punch":                       # its payroll page shows a lower price than its pricing page and help articles
        more += "".join(f" Buddy Punch's [payroll page]({r['url']}) showed {money(b)} plus {money(e)} for the payroll part when read {long(r['date_read'])}; its pricing "
                        f"page and its help articles show the higher price used here." for r, plan, b, e, _ in listed_rates(p["slug"]) if plan == "Payroll")
    n = len(public_rows(p["slug"], "plan"))
    more += f" {'Both' if n == 2 else f'All {n}'} lines read from {p['name']}'s pages about its plans and prices are in the table below, each with the day it was read." if n > len(used) else ""
    return f"{say} ({src_}). {bill_sentence(p['slug'])}" + (f"\n\n{more.strip()}" if more else "")


def bill_box(slug):
    """(the reader's month at this provider, the same number of people at the others); the page's button stands between the two."""
    p, n = next(p for p in PROVIDERS if p["slug"] == slug), BILL_PEOPLE
    own = bill_own(slug)
    others = bill_others(slug)
    name = "ADP" if slug == "adp" else BILL_NAMES.get(slug) or BILL_OWN[slug]
    row = lambda plan, price: f'<tr><th scope="row">{html.escape(plan)}{" (you file the taxes)" if plan in BILL_SELF else ""}</th><td>{price}</td></tr>'
    body = "".join(row(plan, money(b + e * n)) for plan, b, e, _ in own) + (row("RUN, 1 to 49 employees", "ADP gives a quote") if slug == "adp" else "")
    read = and_list(long(d) for d in sorted({r["date_read"] for *_, r in own + others}))
    note = {"rippling": f"The listed starting price: base fee plus the fee per person, before other products. Read {read}.",
            "buddy-punch": f"Listed base fees plus the fees per person, the plan billed monthly, before offers. Read {read}."}.get(
                slug, f"Listed base fee plus the fee per person, before add-ons and offers, read {read}.")
    data = json.dumps({"o": [[b, e] for _, b, e, _ in own], "e": [[b, e] for _, _, b, e, _ in others]})
    return (f'<section class="jb yb" id="your-bill" aria-label="Your monthly bill at {name}">'
            f'<p class="jb-f" id="yb-f" hidden><label for="yb-n">How many people do you pay?</label>'
            f'<input id="yb-n" type="number" inputmode="numeric" min="1" max="1000" step="1" value="{n}"></p>'
            f'<div class="tw"><table><thead><tr><th scope="col">{name} plan</th><th scope="col"><span class="yb-h">{n} people</span>, a month</th></tr></thead>'
            f'<tbody id="yb-t">{body}</tbody></table></div>'
            f'<p class="jb-s">{note}</p></section>\n',
            f'<section class="jb yb" id="others-bill" aria-label="The same number of people at other providers">'
            f'<p class="yb-l">The same <span class="yb-h">{n} people</span> at other providers, a month:</p><ul class="yb-o" id="yb-o">'
            + "".join(f'<li><a href="{u}">{o}</a> <span>{money(b + e * n)}</span></li>' for o, u, b, e, _ in others)
            + f'</ul><p class="jb-s">A to Z: the lowest listed plan that files federal and state payroll taxes, before add-ons and offers. '
              f'<a id="yb-c" href="{BASE}payroll-cost-calculator/">Every plan with its source</a>.</p></section>\n'
              f"<script>window.YB={data};</script>\n<script>{BILL_JS}</script>\n")


# ---------------------------------------------------------------- the reader's own bill next to the listed prices (owner, 2026-12-22)
# For the employer whose bill went up, or whose provider lists no price (ADP RUN, Paychex, Paycom, TriNet): only the reader knows that figure, so no
# assistant can finish the sum. <!--my-bill--> stands on one page only, and the others link to it. The same plans, order and readings as "others" in
# the bill box above, A to Z. The amount typed stays in the browser: it is in no event, no link and no address (check.py looks).
# Undo: take the marker, its section and the links to #my-bill out.
def my_bill_lead():
    rows, n = bill_others(""), BILL_PEOPLE
    sums = [b + e * n for _, _, b, e, _ in rows]
    read = and_list(long(d) for d in sorted({r["date_read"] for *_, r in rows}))
    return (f"For {_words(n)} people, {_words(len(rows))} providers list {money(min(sums))} to {money(max(sums))} a month for their lowest plan that files federal and state "
            f"payroll taxes, before add-ons and offers ([every plan with its source](/payroll-cost-calculator/), read {read}).")


def my_bill_box():
    rows, n = bill_others(""), BILL_PEOPLE
    read = and_list(long(d) for d in sorted({r["date_read"] for *_, r in rows}))
    return ('<section class="jb yb mb" id="my-bill-box" aria-label="Your bill next to nine listed prices">'.replace("nine", _words(len(rows)))
            + '<div class="jb-f" id="mb-f" hidden><p><label for="mb-b">You pay now, a month</label><input id="mb-b" type="text" inputmode="decimal" autocomplete="off" maxlength="12" placeholder="$"></p>'
              f'<p><label for="mb-n">People you pay</label><input id="mb-n" type="number" inputmode="numeric" min="1" max="1000" step="1" value="{n}"></p></div>'
              f'<div class="tw"><table><thead><tr><th scope="col">Provider</th><th scope="col"><span id="mb-h">{n} people</span>, a month</th></tr></thead><tbody id="mb-t">'
            + "".join(f'<tr><th scope="row"><a href="{u}">{o}</a></th><td>{money(b + e * n)}</td></tr>' for o, u, b, e, _ in rows)
            + f'</tbody></table></div><p class="jb-s">A to Z: the lowest listed plan that files federal and state payroll taxes, read {read}, before add-ons and offers. Your bill may '
              f'hold things these plans charge extra for or leave out, such as W-2 forms, time tracking or HR help; the invoice shows them line by line. The amount you type stays in this browser. '
              f'<a id="mb-c" href="{BASE}payroll-cost-calculator/">Every plan with its source</a>.</p></section>\n'
              f"<script>window.MB={json.dumps([[b, e] for _, _, b, e, _ in rows])};</script>\n<script>{MY_BILL_JS}</script>\n")


MY_BILL_JS = (
    '(function(){var d=document,R=window.MB,g=function(i){return d.getElementById(i)},b=g("mb-b"),n=g("mb-n"),T=g("mb-t"),C=g("mb-c"),tm,sent=false;if(!R||!b)return;'
    'var q=/[?&]people=(\\d{1,4})(?:&|$)/.exec(window.PEOPLE||location.search),A=[].map.call(T.rows,function(r){return r.cells[0].firstChild}).concat(C),H=A.map(function(a){return a.getAttribute("href")}),h=d.createElement("th");'
    'if(q&&+q[1]>0&&+q[1]<1001)n.value=+q[1];g("mb-f").hidden=false;h.scope="col";h.textContent="Next to your bill";T.parentNode.tHead.rows[0].appendChild(h);[].forEach.call(T.rows,function(r){r.insertCell(-1)});'
    'function m(x){return"$"+(Math.round(x*100)/100).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2}).replace(".00","")}'
    'function draw(){var v=n.value.trim(),c=+v,ok=/^\\d+$/.test(v)&&c>0&&c<1001,t=b.value.replace(/[$,\\s]/g,""),p=+t,has=ok&&/^\\d+(\\.\\d{1,2})?$/.test(t)&&p>0&&p<=1e6;'
    'g("mb-h").textContent=ok?(c===1?"1 person":c.toLocaleString("en-US")+" people"):"1 to 1,000 people";'
    'R.forEach(function(r,i){var x=r[0]+r[1]*c,y=Math.round((x-p)*100)/100,w=T.rows[i].cells;w[1].textContent=ok?m(x):"\\u2013";w[2].textContent=!has?"\\u2013":y===0?"the same":m(Math.abs(y))+(y<0?" less":" more")});'
    'A.forEach(function(a,i){a.setAttribute("href",H[i].replace(/(#.*)?$/,ok&&c!==5?"?people="+c+"$1":"$1"))})}'
    'function used(){draw();clearTimeout(tm);tm=setTimeout(function(){if(!sent&&typeof window.gtag==="function"){sent=true;window.gtag("event","mybill_used",{people:+n.value})}},1500)}'
    'n.addEventListener("input",used);b.addEventListener("input",used);draw();addEventListener("pageshow",draw)})();')


# ---------------------------------------------------------------- the first 12 months after each company's own offer (owner, 2026-12-22)
# <!--first-year--> stands on /switch-payroll-before-january-1/ only: what the nine plans of the bill box come to over 12 months once the company's own offer for
# new customers is taken off, and the same for a bill or a quote the reader types. Each offer is held to the words of its newest reading: when a company changes
# it, the build stops here until the line is written again; from the day after an offer's last day its months count in full, in the build and in the browser.
# The amount typed is in no event, link or address (check.py looks). Undo: take the marker, its section and the links to #first-12-months out.
FIRST_YEAR = {   # slug: months paid in full out of the first 12, dollars on top, the offer, what it asks for, its last day, field of the reading, words it must hold
    "adp": (9, 0, "3 months free", "for new Roll customers; no end date given", None, "roll_free_trial", ("Three months free", "have not bought or processed payroll with Roll before")),
    "gusto": (9, 0, "3 months free", "account by January 31, 2027, payroll run by February 28", "2027-01-31", "current_offer", ("Three months free on the Simple", "by January 31, 2027 and run payroll by February 28, 2027")),
    "justworks": (12, 0, "no offer shown", "", None, "current_offer", ("shows no offer for new or switching customers",)),
    "onpay": (11, 0, "first month free", "no end date given", None, "current_offer", ("First month free for new customers",)),
    "patriot": (9.5, 0, "30 days free, then half price for 3 months", "no end date given", None, "current_offer", ("30 days free + 50% off for 3 months", "Full Service $18.50/mo plus $2.50")),
    "quickbooks-payroll": (9, 3, "$1 a month for 3 months, counted with no fee per person, as its offer terms say (its plan card shows $7 a person a month)", "on the monthly plan; ends by February 8, 2027 at the latest", "2027-02-08", "current_offer", ("$1 a month for 3 months, with no per-employee fee", "by February 8, 2027 at the latest")),
    "square-payroll": (12, 0, "no offer shown", "", None, "current_offer", ("no free months, discount, waived fee or credit",)),
    "surepayroll": (6, 0, "9 months free, every other month for 18 months: 6 of them in the first 12", "agreement signed by December 31, 2026, account kept for 18 months", "2026-12-31", "current_offer", ("months 1, 3, 5, 7, 9, 11, 13, 15 and 17", "between December 1 and December 31, 2026", "active account for 18 consecutive months")),
    "wave-payroll": (11, 0, "up to 30 days free", "from the first payroll; no end date given", None, "current_offer", ("free for 30 days",)),
}
FIRST_QUOTE = (   # the reader's own amount: the name in the list, the name of its row, months paid in full, words under it, last day, slug and field of the reading, words it must hold
    ("What I pay now", "What you pay now", 12, "no new customer's offer", None, None, None, ()),
    ("A quote from ADP (RUN)", "Your ADP RUN quote", 9, "3 of up to 6 free months fall in the first 12 (months 4, 5 and 6); the others are months 13, 14 and 15; for 5 to 49 employees, payroll started by December 24, 2026", "2026-12-24", "adp", "offer_terms", ("Free months are 4, 5, 6 and 13, 14, 15",)),
    ("A quote from Paychex", "Your Paychex quote", 6, "all 6 free months: credits in months 4 to 9; for a business with 1 to 49 employees that runs payroll with Paychex 12 months in a row", "2026-12-31", "paychex", "offer_december_2026", ("credits in months 4 to 9",)),
    ("A quote from Paycor", "Your Paycor quote", 9, "half price for the first 6 months", None, "paycor", "current_offer", ("50% off for the first 6 months",)),
    ("A quote from Paylocity", "Your Paylocity quote", 11, "the second month free", "2027-06-30", "paylocity", "current_offer", ("the second month of payroll free",)),
)


def first_year_reading(slug, field, words):
    r = next((r for r in rows(slug, field, True) or rows(slug, field) if all(w in r["value"] for w in words)), None)      # "not stated ..." when no offer is shown
    if not r:
        raise SystemExit(f"the first-12-months table cannot use {slug}'s offer: the newest '{field}' readings no longer hold {words}. Read the offer and write its line in FIRST_YEAR or FIRST_QUOTE again")
    return r


def first_year():
    """[(name, price page, plan, base, per person, months, dollars on top, words, last day, offer's reading, price's reading)], the lowest first 12 months at BILL_PEOPLE first."""
    out, day = [], TODAY.isoformat()
    plans = {x[2]: x[3] for x in one_rows() if x[6].startswith(("Yes", "Federal and state"))}
    for name, url, b, e, price in bill_others(""):
        slug = next(k for k, v in BILL_NAMES.items() if v == name)
        months, extra, offer, needs, end, field, words = FIRST_YEAR[slug]
        if end and day > end:
            months, extra, said, r = 12, 0, f"its offer ended on {long(end)}", None
        else:
            r, said = first_year_reading(slug, field, words), offer + (f"; {needs}" if needs else "")
        plan = "" if plans[slug] == name else plans[slug][0].lower() + plans[slug][1:] if slug == "square-payroll" else plans[slug]
        out.append((name, url, plan, b, e, months, extra, said, end, r, price))
    return sorted(out, key=lambda x: ((x[3] + x[4] * BILL_PEOPLE) * x[5] + x[6], x[0].lower()))


def first_year_sum(x, n=BILL_PEOPLE):
    return (x[3] + x[4] * n) * x[5] + x[6]


def first_year_lead():
    t = first_year()
    lo, hi, listed = t[0], t[-1], [(x[3] + x[4] * BILL_PEOPLE) * 12 for x in t]
    return (f"Example for {_words(BILL_PEOPLE)} people: the first 12 months come to {money(first_year_sum(lo))} ({lo[0]}) to {money(first_year_sum(hi))} ({hi[0]}) once each company's own offer for new customers, "
            f"if it shows one, is taken off its listed price. At the listed prices alone, 12 months are {money(min(listed))} to {money(max(listed))}.")


def first_year_read(t):
    return days_long([r for x in t for r in x[9:11] if r])


def first_year_md():
    """The same table in the text version of the page."""
    t = first_year()
    return (f"| Company, plan and its offer | First 12 months, {BILL_PEOPLE} people | 12 months at the listed price |\n|---|---|---|\n"
            + "\n".join(f"| [{x[0]}]({x[1]}){' ' + x[2] if x[2] else ''}: {x[7]} | {money(first_year_sum(x))} | {money((x[3] + x[4] * BILL_PEOPLE) * 12)} |" for x in t)
            + f"\n\nLowest first 12 months first; a sum, not a ranking of the services. Listed fees and offers read {first_year_read(t)}; [each offer with its source](/offers/).")


def first_year_box():
    t, day = first_year(), TODAY.isoformat()
    quotes = []
    for pick, name, months, said, end, slug, field, words in FIRST_QUOTE:
        if end and day > end:
            months, said = 12, f"its offer ended on {long(end)}"
        elif slug:
            first_year_reading(slug, field, words)
        quotes.append((pick, [name, months, said, end]))
    return ('<section class="jb yb mb fy" id="first-year-box" aria-label="The first 12 months after each offer">'
            f'<div class="jb-f" id="fy-f" hidden><p><label for="fy-n">People you pay</label><input id="fy-n" inputmode="numeric" autocomplete="off" maxlength="5" value="{BILL_PEOPLE}"></p>'
            '<p><label for="fy-s">Compare with</label><select id="fy-s">' + "".join(f'<option value="{i}">{p}</option>' for i, (p, _) in enumerate(quotes)) + "</select></p>"
            '<p><label for="fy-q">A month</label><input id="fy-q" inputmode="decimal" autocomplete="off" maxlength="12" placeholder="$"></p></div>'
            f'<div class="tw-n"><div class="tw"><table><thead><tr><th scope="col">Company, plan and its offer</th><th scope="col">First 12 months, <span id="fy-h">{BILL_PEOPLE} people</span></th>'
            '<th scope="col">Without the offer</th></tr></thead><tbody id="fy-t">'
            + "".join(f'<tr><th scope="row"><a href="{u}">{o}</a>{" " + plan if plan else ""}<small>{said}</small></th><td>{money(first_year_sum(x))}</td><td>{money((b + e * BILL_PEOPLE) * 12)}</td></tr>'
                      for x in t for o, u, plan, b, e, _, _, said, *_ in [x])
            + f'</tbody></table></div></div><p class="jb-s">Lowest first 12 months first; a sum, not a ranking of the services. Each is the lowest listed plan that files federal and state payroll taxes: base fee plus '
              f'per-person fee, times the months paid. Not in it: the taxes themselves, add-ons, fees for more states or local taxes, and year-end forms. Read {first_year_read(t)}; <a href="{BASE}offers/">each offer with its source</a>. The amount you type stays in this browser.</p></section>\n'
              f"<script>window.FY={json.dumps({'r': [[x[3], x[4], x[5], x[6], x[8]] for x in t], 'q': [q for _, q in quotes]}, ensure_ascii=False)};</script>\n<script>{FIRST_YEAR_JS}</script>\n")


FIRST_YEAR_JS = (
    '(function(){var d=document,F=window.FY,g=function(i){return d.getElementById(i)},n=g("fy-n"),s=g("fy-s"),q=g("fy-q"),T=g("fy-t"),Y=d.createElement("tr"),tm,sent=false;if(!F||!n)return;'
    'var k=new Date(Date.now()-162e5).toISOString().slice(0,10),p=/[?&]people=(\\d{1,4})(?:&|$)/.exec(window.PEOPLE||location.search);'     # 11:30 PM EST, as LAST_DAYS_JS
    'var R=[].map.call(T.rows,function(r,i){var f=F.r[i],a=r.querySelector("a");if(f[4]&&k>f[4]&&f[2]<12){f[2]=12;f[3]=0;r.querySelector("small").textContent="its offer has ended"}return[r,f,a,a.getAttribute("href")]});'
    'if(p&&+p[1]>0&&+p[1]<1001)n.value=+p[1];g("fy-f").hidden=false;Y.className="fy-y";Y.innerHTML="<th scope=\\"row\\"><b></b><small></small></th><td></td><td></td>";'
    'function m(x){return"$"+(Math.round(x*100)/100).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2}).replace(".00","")}'
    'function draw(){var v=n.value.trim(),c=+v,ok=/^\\d+$/.test(v)&&c>0&&c<1001,t=q.value.replace(/[$,\\s]/g,""),u=+t,has=/^\\d+(\\.\\d{1,2})?$/.test(t)&&u>0&&u<=1e6,L=[];'
    'g("fy-h").textContent=ok?(c===1?"1 person":c.toLocaleString("en-US")+" people"):"1 to 1,000 people";'
    'R.forEach(function(x){var y=x[1][0]+x[1][1]*c,z=y*x[1][2]+x[1][3];x[0].cells[1].textContent=ok?m(z):"\\u2013";x[0].cells[2].textContent=ok?m(y*12):"\\u2013";x[2].setAttribute("href",x[3].replace(/(#.*)?$/,ok&&c!==5?"?people="+c+"$1":"$1"));L.push([ok?z:0,x[0]])});'
    'if(has){var o=F.q[+s.value],e=o[3]&&k>o[3]&&o[1]<12;Y.querySelector("b").textContent=o[0];Y.querySelector("small").textContent=e?"its offer has ended":o[2];Y.cells[1].textContent=m(u*(e?12:o[1]));Y.cells[2].textContent=m(u*12);L.push([u*(e?12:o[1]),Y])}'
    'else if(Y.parentNode)Y.parentNode.removeChild(Y);L.sort(function(a,b){return a[0]-b[0]}).forEach(function(x){T.appendChild(x[1])});return has}'
    'function used(){var h=draw();clearTimeout(tm);tm=setTimeout(function(){if(!sent&&typeof window.gtag==="function"){sent=true;window.gtag("event","firstyear_used",{people:+n.value,next_to:h?F.q[+s.value][0]:"nothing"})}},2500)}'
    '[n,s,q].forEach(function(x){x.addEventListener("input",used)});draw();addEventListener("pageshow",draw)})();')


# ---------------------------------------------------------------- the 2027 payday calendar (owner, 2026-12-22)
# Bing's own US counts, week of December 18: "2027 payroll calendar" 343 searches, "payroll calendar 2027" 164, "how many pay periods in 2027" 116,
# all rising since November. An assistant can repeat a list of holidays; it does not hold a reader's own paydays. <!--pay-calendar--> stands on one page:
# how often you pay, one of your paydays, how many banking days ahead payroll is sent -> every payday of 2027 on a banking day, the day to send it, and a
# file for the reader's own calendar with both and the IRS dates of that page's table. Banking days are Monday to Friday less BANK_HOLIDAYS.
# No partner link in it; the event says how often, nothing else. Undo: take the marker and its section out.
PC_EVERY = (("7", "every week"), ("14", "every 2 weeks"), ("15l", "on the 15th and the last day"), ("1-15", "on the 1st and the 15th"), ("m", "once a month, on the last day"))
PC_LINK = {"7": "weekly", "14": "biweekly", "15l": "15th-and-last", "1-15": "1st-and-15th", "m": "monthly"}      # the same in a link: ?every=weekly&payday=2027-01-07&send=2 opens the calendar already set
PC_START = ("14", date(2027, 1, 8), 4)      # what the page shows before anyone touches it: every 2 weeks from January 8, sent 4 banking days ahead
PC_IRS = (("2027-02-01", "IRS: Form 941 for the last quarter of 2026, Form 940 and Forms W-2 for 2026 due"), ("2027-04-30", "IRS: Form 941 for the first quarter due"),
          ("2027-08-02", "IRS: Form 941 for the second quarter due"), ("2027-11-01", "IRS: Form 941 for the third quarter due"))      # official.csv, calendar_2027


def bank_off(d):
    return d.weekday() > 4 or d.isoformat() in BANK_HOLIDAYS


def pay_calendar(every, day, ahead):
    """[(the payday by the schedule, the day it is paid, the last day to send payroll)] for 2027."""
    out = []
    if every in ("7", "14"):
        p, a = int(every), date(2027, 1, 1)
        d = a + timedelta(days=(day - a).days % p)
        while d < date(2028, 1, 5):
            out.append(d); d += timedelta(days=p)
    else:
        for m in range(13):
            y, k = 2027 + m // 12, m % 12 + 1
            last = (date(y, k, 28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
            out += [date(y, k, 1), date(y, k, 15)] if every == "1-15" else [date(y, k, 15), last] if every == "15l" else [last]
    rows = []
    for d in out:
        paid = d
        while bank_off(paid):
            paid -= timedelta(days=1)
        if paid.year > 2027:
            continue
        send, left = paid, ahead
        while left:
            send -= timedelta(days=1)
            left -= not bank_off(send)
        rows.append((d, paid, send))
    return rows


def pay_calendar_words(every, rows):
    """The line above the table: how many paydays, which months have one more, and a payday that lands in 2026."""
    paid = [r[1] for r in rows if r[1].year == 2027]
    usual = {"7": 4, "14": 2}.get(every)
    more = [date(2027, m, 1).strftime("%B") for m in range(1, 13) if usual and sum(d.month == m for d in paid) > usual]
    s = f"{len(paid)} paydays in 2027" + (f"; {and_list(more)} {'has' if len(more) == 1 else 'have'} {_words(usual + 1)}" if more else "") + "."
    for d, p, _ in rows:
        if p.year == 2026:
            s += f" The payday of {d.strftime('%B %-d')} is not a banking day. Paid on the one before, December 31, 2026, it goes on the 2026 Form W-2."
    return s


def pay_calendar_box():
    every, day, ahead = PC_START
    rows = pay_calendar(every, day, ahead)
    star = lambda r: r[1].strftime("%a %-d") + ("*" if r[0] != r[1] else "")
    tr = "".join(f'<tr><th scope="row">{date(2027, m, 1).strftime("%B")}</th><td>' + "<br>".join(star(r) for r in rows if r[1].month == m) + "</td><td>"
                 + "<br>".join(r[2].strftime("%a %b %-d") for r in rows if r[1].month == m) + "</td></tr>" for m in range(1, 13))
    opts = lambda o, on: "".join(f'<option value="{v}"{" selected" if v == on else ""}>{w}</option>' for v, w in o)
    read = long(OFFICIAL["bank_holidays_2027"][0]["date_read"])
    data = json.dumps({"h": [h for h in BANK_HOLIDAYS if "2026-12-01" <= h < "2028-02-01"], "i": PC_IRS, "r": read, "k": PC_LINK})
    return ('<section class="jb pc" id="pay-calendar-box" aria-label="Your 2027 payroll calendar">'
            f'<div class="jb-f" id="pc-f" hidden><p><label for="pc-e">You pay</label><select id="pc-e">{opts(PC_EVERY, every)}</select></p>'
            f'<p id="pc-w"><label for="pc-d">One of your paydays</label><input id="pc-d" type="date" value="{day.isoformat()}"></p>'
            f'<p><label for="pc-n">Payroll is sent</label><select id="pc-n">{opts([(str(i), f"{i} banking day{chr(115) if i > 1 else str()} before") for i in range(1, 6)], str(ahead))}</select></p></div>'
            '<p class="pc-h">2027 payroll calendar, made on payrollswitchguide.com</p>'
            f'<p class="jb-a" id="pc-s" aria-live="polite">{pay_calendar_words(every, rows)}</p>'
            f'<div class="tw"><table><thead><tr><th scope="col">2027</th><th scope="col">Paydays</th><th scope="col">Send payroll by</th></tr></thead><tbody id="pc-t">{tr}</tbody></table></div>'
            '<p class="pc-b" id="pc-b" hidden><button type="button" id="pc-i">Save to my calendar</button><button type="button" id="pc-p">Print</button><button type="button" id="pc-c">Copy the table</button><button type="button" id="pc-l">Copy a link to it</button><span id="pc-k" role="status" aria-live="polite"></span></p>'
            '<p class="jb-s"><span id="pc-m"' + ("" if any(r[0] != r[1] for r in rows) else " hidden") + '>* Moved to the banking day before a weekend or a bank holiday. </span>'
            f'Banking days are Monday to Friday, less the <a href="https://www.federalreserve.gov/aboutthefed/k8.htm" rel="noopener">holidays the Federal Reserve Banks keep</a>, read {read}. '
            'Your provider\'s own deadline counts; <a href="' + BASE + JAN_PAGE + '/#first-january-payday">six providers\' times, each from its own page</a>. '
            'The saved file also holds the four Form 941 dates below. Free to pass on to clients or readers; please keep the source line. '
            'A link can open it already set: put <span class="pc-u">?every=weekly&amp;payday=2027-01-07&amp;send=2</span> after this page\'s address (weekly, biweekly, 1st-and-15th, 15th-and-last or monthly).</p></section>\n'
            f"<script>window.PC={data};</script>\n<script>{PAY_CALENDAR_JS}</script>\n")


def print_end(cls):
    """After a print button: the class that leaves only the sheet goes when the reader next touches the page, not on "afterprint": Safari on iPhone and iPad fires that before the sheet is drawn (WebKit bug 245171)."""
    return ('setTimeout(function(){var E=["pointerdown","keydown","wheel"];function z(){c.remove("' + cls + '");E.forEach(function(x){window.removeEventListener(x,z,true)})}'
            'E.forEach(function(x){window.addEventListener(x,z,true)})},500);')


PAY_CALENDAR_JS = (
    '(function(){var d=document,P=window.PC,g=function(i){return d.getElementById(i)},e=g("pc-e"),a=g("pc-d"),n=g("pc-n"),T=g("pc-t"),D=864e5,tm,sent=false,R=[];if(!P||!e)return;'
    'var W=["Sun","Mon","Tue","Wed","Thu","Fri","Sat"],M=["January","February","March","April","May","June","July","August","September","October","November","December"];'
    'function u(y,m,x){return Date.UTC(y,m,x)}function o(t){return new Date(t)}function iso(t){return o(t).toISOString().slice(0,10)}'
    'function off(t){var w=o(t).getUTCDay();return w===0||w===6||P.h.indexOf(iso(t))>=0}'
    'function days(){var v=e.value,k=+n.value,s,p,m,l=[],b=u(2027,0,1);if(v==="7"||v==="14"){p=+v*D;s=/^\\d{4}-\\d\\d-\\d\\d$/.test(a.value)?Date.parse(a.value):NaN;if(isNaN(s))return null;'
    'for(s=b+((s-b)%p+p)%p;s<u(2028,0,5);s+=p)l.push(s)}'
    'else for(m=0;m<13;m++){if(v==="1-15")l.push(u(2027,m,1),u(2027,m,15));else{if(v==="15l")l.push(u(2027,m,15));l.push(u(2027,m+1,0))}}'
    'return l.map(function(t){var y=t,z,c=k;while(off(y))y-=D;z=y;while(c){z-=D;if(!off(z))c--}return[t,y,z]}).filter(function(r){return r[1]<u(2028,0,1)})}'
    'function list(x){return x.length<2?x.join(""):x.slice(0,-1).join(", ")+" and "+x[x.length-1]}'
    'function mon(t){return o(t).getUTCFullYear()<2027?0:o(t).getUTCMonth()}'
    'function say(){var v=e.value,q={7:4,14:2}[v],c=M.map(function(){return 0}),N=0,s,x;R.forEach(function(r){if(r[1]>=u(2027,0,1)){N++;c[mon(r[1])]++}});'
    'x=M.filter(function(_,i){return q&&c[i]>q});s=N+" paydays in 2027"+(x.length?"; "+list(x)+(x.length===1?" has ":" have ")+(q===4?"five":"three"):"")+".";'
    'R.forEach(function(r){if(r[1]<u(2027,0,1))s+=" The payday of "+M[o(r[0]).getUTCMonth()]+" "+o(r[0]).getUTCDate()+" is not a banking day. Paid on the one before, December 31, 2026, it goes on the 2026 Form W-2."});return s}'
    'function draw(){var w=e.value==="7"||e.value==="14";g("pc-w").hidden=!w;R=days()||[];g("pc-b").hidden=!R.length;g("pc-s").textContent=R.length?say():"Pick one of your paydays.";'
    'g("pc-m").hidden=!R.some(function(r){return r[0]!==r[1]});'
    '[].forEach.call(T.rows,function(tr,i){var p=tr.cells[1],q=tr.cells[2];p.textContent=q.textContent="";R.filter(function(r){return mon(r[1])===i}).forEach(function(r,j){'
    'var y=o(r[1]),z=o(r[2]);if(j){p.appendChild(d.createElement("br"));q.appendChild(d.createElement("br"))}'
    'p.appendChild(d.createTextNode(W[y.getUTCDay()]+" "+(y.getUTCFullYear()<2027?"Dec ":"")+y.getUTCDate()+(y.getUTCFullYear()<2027?", 2026":"")+(r[0]!==r[1]?"*":"")));'
    'q.appendChild(d.createTextNode(W[z.getUTCDay()]+" "+M[z.getUTCMonth()].slice(0,3)+" "+z.getUTCDate()))})})}'
    'function ev(t,k,s,x){var y=iso(t).replace(/-/g,"");return["BEGIN:VEVENT","UID:"+k+y+"@payrollswitchguide.com","DTSTAMP:20270101T000000Z","DTSTART;VALUE=DATE:"+y,"DTEND;VALUE=DATE:"+iso(t+D).replace(/-/g,""),'
    '"SUMMARY:"+s,"TRANSP:TRANSPARENT"].concat(x?["DESCRIPTION:"+x]:[],"END:VEVENT")}'
    'function file(){var L=["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//Payroll Switch Guide//Payroll calendar 2027//EN","CALSCALE:GREGORIAN","METHOD:PUBLISH","X-WR-CALNAME:Payroll 2027"],h=location.origin+location.pathname+"?utm_source=calendar";'
    'R.forEach(function(r){var y=o(r[1]),f=W[y.getUTCDay()]+" "+M[y.getUTCMonth()]+" "+y.getUTCDate();L=L.concat(ev(r[2],"send","Send payroll for "+f,"Counted "+n.value+" banking day"+(n.value==="1"?"":"s")+" before payday. Your payroll provider\'s own deadline counts."),ev(r[1],"pay","Payday"))});'
    'P.i.forEach(function(r){L=L.concat(ev(Date.parse(r[0]),"irs",r[1].replace(/,/g,"\\\\,"),"From IRS Publication 509 (2027). Every date with its source: "+h))});L.push("END:VCALENDAR");'
    'return L.map(function(x){var y="";while(x.length>73){y+=x.slice(0,73)+"\\r\\n ";x=x.slice(73)}return y+x}).join("\\r\\n")+"\\r\\n"}'
    'function tell(k){if(typeof window.gtag==="function")window.gtag("event",k,{every:e.value})}'
    'function used(){draw();clearTimeout(tm);tm=setTimeout(function(){if(!sent){sent=true;tell("paycal_used")}},1500)}'
    'g("pc-i").addEventListener("click",function(){var l=d.createElement("a"),h=URL.createObjectURL(new Blob([file()],{type:"text/calendar"}));l.href=h;l.download="payroll-calendar-2027.ics";d.body.appendChild(l);l.click();l.remove();setTimeout(function(){URL.revokeObjectURL(h)},6e4);tell("paycal_saved")});'
    'g("pc-p").addEventListener("click",function(){var c=d.documentElement.classList;c.add("pcp");' + print_end("pcp") + 'tell("paycal_printed");window.print()});'
    'function link(x){var w=e.value==="7"||e.value==="14";return"https://payrollswitchguide.com"+location.pathname+"?every="+P.k[e.value]+(w&&a.value?"&payday="+a.value:"")+"&send="+n.value+"&utm_source="+x+"#pay-calendar-box"}'
    'function copied(){var b=\' style="border:1px solid #bbb;padding:6px 10px;text-align:left;vertical-align:top"\',o_=function(x){return x.options[x.selectedIndex].text},h=link("table").replace(/&/g,"&amp;"),'
    't="2027 payroll calendar, paid "+o_(e),m=(g("pc-m").hidden?"":"* Moved to the banking day before a weekend or a bank holiday. ")+"Payroll is sent "+o_(n)+" payday. Banking days are Monday to Friday, less the holidays the Federal Reserve Banks keep, read "+P.r+". The payroll provider\'s own deadline counts.",'
    'q=[].map.call(T.rows,function(r){return[].map.call(r.cells,function(c){return[c.innerHTML,c.innerHTML.replace(/<br>/g,", ")]})});'
    'return["<p><b>"+t+"</b></p><p>"+say()+\'</p><table style="border-collapse:collapse"><thead><tr>\'+["2027","Paydays","Send payroll by"].map(function(x){return"<th"+b+">"+x+"</th>"}).join("")+"</tr></thead><tbody>"+q.map(function(r){return"<tr>"+r.map(function(c,i){return(i?"<td":"<th")+b+">"+c[0]+(i?"</td>":"</th>")}).join("")+"</tr>"}).join("")'
    '+"</tbody></table><p>"+m+\' Source: <a href="\'+h+\'">Payroll Switch Guide</a>.</p>\',t+"\\n"+say()+"\\n\\n"+q.map(function(r){return r[0][1]+": paid "+r[1][1]+"; send by "+r[2][1]}).join("\\n")+"\\n\\n"+m+"\\nSource: Payroll Switch Guide, "+link("table")+"\\n"]}'
    'function put(x){var c=navigator.clipboard,k=g("pc-k"),done=function(ok){k.textContent=ok?(x[2]?"Link copied. It opens this calendar.":"Copied, with its source line."):"Your browser did not allow it: select the table and copy it.";if(ok)tell(x[2]?"paycal_linked":"paycal_copied")},'
    'old=function(){var v=d.createElement("div"),r=d.createRange(),w=window.getSelection(),ok=false;v.innerHTML=x[0];v.style.cssText="position:absolute;left:-9999px;top:"+window.pageYOffset+"px;background:#fff;color:#141412";d.body.appendChild(v);r.selectNodeContents(v);w.removeAllRanges();w.addRange(r);try{ok=d.execCommand("copy")}catch(_){}w.removeAllRanges();v.remove();done(ok)};'
    'if(x[2])return c&&c.writeText?c.writeText(x[1]).then(function(){done(true)},old):old();'
    'if(c&&c.write&&window.ClipboardItem)c.write([new ClipboardItem({"text/html":new Blob([x[0]],{type:"text/html"}),"text/plain":new Blob([x[1]],{type:"text/plain"})})]).then(function(){done(true)},old);else old()}'
    'g("pc-c").addEventListener("click",function(){put(copied())});g("pc-l").addEventListener("click",function(){var u=link("shared");put([u.replace(/&/g,"&amp;"),u,1])});'
    '[e,a,n].forEach(function(x){x.addEventListener("input",function(){g("pc-k").textContent="";used()})});'
    'if(window.URLSearchParams){var Q=new URLSearchParams(location.search),z,v=Q.get("payday");for(z in P.k)if(P.k[z]===Q.get("every"))e.value=z;if(/^202[678]-\\d\\d-\\d\\d$/.test(v)){a.value=v;if(!a.value)a.value="2027-01-08"}if(/^[1-5]$/.test(Q.get("send")))n.value=Q.get("send")}'
    'g("pc-f").hidden=false;draw();addEventListener("pageshow",draw)})();')


# A request to the old payroll company, to copy or print (owner, 2026-12-22): something to take away. The words stand in the page's own Markdown between
# <!--records-request--> and <!--/records-request-->, so an assistant and a reader without scripts get the same letter; the box only fills in the [brackets].
# What is typed stays in the browser: the two events carry nothing.
_RECORDS_REQUEST = re.compile(r"<!--records-request-->(.*?)<!--/records-request-->\n*", re.S)


# Without a day typed in, the request must not name a last payday either: the cancellation letter says that a last payday named in writing stops payroll (2026-12-23).
REQUEST_NO_DAY = "We will name our last payday with you separately."


def letter_gaps(what, letter, gaps):
    """The words of a letter that the box fills in, each found exactly as often as it should stand there (once, unless a number says otherwise)."""
    for word, key, *times in gaps:
        said = letter if word in letter else letter.replace("&#x27;", "'").replace("’", "'")
        if said.count(word) != (times or [1])[0]:
            raise SystemExit(f"{what}: {word} must stand in the letter exactly {(times or [1])[0]} time(s)")
        letter = said.replace(word, f'<span data-rr="{key}">{word}</span>')
    return letter


def records_request_box(letter):
    letter = letter_gaps("records request", letter, (("[payroll company]", "c"), ("[today's date]", "a"), (REQUEST_NO_DAY, "d"), ("[year]", "y"), ("[the same year]", "w"), ("[your business]", "b")))
    return ('<section class="jb rr" id="records-request" aria-label="Request to your old payroll company">'
            '<div class="jb-f" id="rr-f" hidden><p><label for="rr-c">Payroll company you are leaving</label><input id="rr-c" type="text" maxlength="60"></p>'
            '<p><label for="rr-d">Last payday with them (leave empty until the new company has confirmed its first one)</label><input id="rr-d" type="date"></p>'
            '<p><label for="rr-b">Your business</label><input id="rr-b" type="text" maxlength="80" autocomplete="organization"></p></div>'
            f'<div class="rr-l" id="rr-l">{letter.strip()}</div>'
            '<p class="pc-b" id="rr-k" hidden><button type="button" id="rr-y">Copy the request</button><button type="button" id="rr-p">Print</button><span id="rr-s" role="status" aria-live="polite"></span></p>'
            '<p class="jb-s">What you type stays in your browser. Information, not legal advice.</p></section>\n'
            "<script>" + letter_js("request", "Copied. Paste it into an email.", ("rr-c", "rr-d", "rr-b"), RECORDS_REQUEST_DRAW) + "</script>\n")


# Both letters share one script. @VARS@ and @DRAW@ are what each fills in; the company comes from the page the reader comes from, if that page names one
# (a reader came from the ADP page and found the box for the company empty, 2026-12-23).
LETTER_JS = (
    '(function(){var d=document,g=function(i){return d.getElementById(i)},L=g("rr-l"),S=g("rr-s"),X=g("rr-c"),W={};if(!L)return;'
    '[].forEach.call(L.querySelectorAll("[data-rr]"),function(x){var k=x.getAttribute("data-rr");(W[k]=W[k]||[]).push([x,x.textContent])});'
    'var M=["January","February","March","April","May","June","July","August","September","October","November","December"],C=@NAMES@,'
    'r=/^https?:\\/\\/([^\\/]+)\\/(?:cancel|switch-from)-([a-z-]+?)(?:-payroll|-to-[a-z-]+)\\/(?:[?#]|$)/.exec(d.referrer||"");'
    'if(r&&r[1]===location.host&&!X.value)X.value=C[r[2].replace(/-(payroll|software)$/,"")]||"";'
    'function keep(i,v){try{return v===undefined?sessionStorage.getItem("letter-"+i)||"":sessionStorage.setItem("letter-"+i,v)}catch(e){return""}}'
    '["rr-c","rr-b","rr-n"].forEach(function(i){var x=g(i);if(!x)return;if(x.value)keep(i,x.value);else x.value=keep(i);x.addEventListener("input",function(){keep(i,x.value)})});'
    'function put(k,v){W[k].forEach(function(x){x[0].textContent=v||x[1]})}'
    'function say(v){var m=/^(\\d{4})-(\\d\\d)-(\\d\\d)$/.exec(v);return m&&M[m[2]-1]+" "+ +m[3]+", "+m[1]}'
    'function years(s,z){var y=+s.slice(0,4),lo=s.slice(5,7)==="01"?y-1:y,hi=+(z||s).slice(0,4);if(!y)return"";if(hi<lo)lo=hi;return lo===hi?""+hi:lo+(hi-lo>1?" to ":" and ")+hi}'      # the years whose returns and W-2s are still open: from the day the letter is sent (in January last year's too) to its last payday
    '@VARS@function draw(){@DRAW@S.textContent=""}'
    'function tell(k){if(typeof window.gtag==="function")window.gtag("event",k)}'
    'function text(){return[].map.call(L.children,function(x){return/^[OU]L$/.test(x.tagName)?[].map.call(x.children,function(y,i){return(x.tagName==="OL"?i+1+". ":"- ")+y.textContent.trim()}).join("\\n"):x.textContent.trim()}).join("\\n\\n")+"\\n"}'
    'function done(ok){S.textContent=ok?"@DONE@"+(text().indexOf("[")<0?"":" Still to fill in: the words in [brackets]."):"Your browser did not allow it: select the text and copy it.";if(ok)tell("@EV@_copied")}'
    'function old(){var v=d.createElement("textarea"),ok=false;v.value=text();v.style.cssText="position:absolute;left:-9999px;top:"+window.pageYOffset+"px";d.body.appendChild(v);v.select();try{ok=d.execCommand("copy")}catch(_){}v.remove();done(ok)}'
    'g("rr-y").addEventListener("click",function(){var c=navigator.clipboard;c&&c.writeText?c.writeText(text()).then(function(){done(true)},old):old()});'
    'g("rr-p").addEventListener("click",function(){var c=d.documentElement.classList;c.add("rrp");' + print_end("rrp") + 'tell("@EV@_printed");window.print()});'
    '[@FIELDS@].forEach(function(i){g(i).addEventListener("input",draw)});g("rr-f").hidden=g("rr-k").hidden=false;draw();addEventListener("pageshow",draw)})();')


def letter_js(ev, done, fields, draw, vars_=""):
    names = {re.sub("-(payroll|software)$", "", p["slug"]): p["name"] for p in PROVIDERS}
    return (LETTER_JS.replace("@VARS@", vars_).replace("@DRAW@", draw).replace("@DONE@", done).replace("@EV@", ev)
            .replace("@FIELDS@", ",".join(f'"{x}"' for x in fields)).replace("@NAMES@", json.dumps(names, separators=(",", ":"))))


RECORDS_REQUEST_DRAW = ('var v=g("rr-d").value,k=new Date(),q=new Date(k-k.getTimezoneOffset()*6e4).toISOString().slice(0,10);put("c",X.value.trim());put("a",say(q));put("b",g("rr-b").value.trim());'
                        'put("d",say(v)&&"Our last payday with you is "+say(v)+".");put("y",years(q,v)+(v?"":", and for every later payday you run"));put("w",years(q,v||new Date(Date.parse(q)+2592e6).toISOString().slice(0,10)));')


# The notice itself, to copy or print (owner, 2026-12-23): two readers knew after five minutes that ADP and Paychex ask for 30 days and had nothing to send. It stands
# under the table of notice periods; the day it names is counted from that table's own days and from the day typed above it, so no term is written twice.
_NOTICE_LETTER = re.compile(r"<!--notice-letter-->(.*?)<!--/notice-letter-->\n*", re.S)
# How a company is ended when a letter and a number of days is not all of it: slug: (words its newest reading must hold, the line over the letter; "@" = a link to its cancel page).
LETTER_HOW = {**{s: (w, "By its own pages, {} is cancelled inside the account, not by letter" + ({"gusto": " (by your accountant, if it is billed through one)", "quickbooks-payroll": " (by your accountant, if you bought it through one)"}[s] if s in ("gusto", "quickbooks-payroll") else ", and the whole account ends" if s == "buddy-punch" else "") + ": @.") for s, w in {
    "buddy-punch": "Settings > Billing", "gusto": "Plan & billing > Cancel account", "onpay": "In the account", "patriot": "In the account",
    "quickbooks-payroll": "Settings > Subscriptions and billing", "square-payroll": "In Square Dashboard", "wave-payroll": "Business settings"}.items()},
    "adp": ("RUN terms (effective February 12, 2026): either party can end the agreement at any time with at least thirty (30) days", "That is the rule in ADP's RUN terms; another ADP service can have its own."),
    "deel": ("Organization Settings > Security > Close Account", "By its own pages, a Deel account is closed inside the account or by email; nothing is said about ending payroll alone: @."),
    "justworks": ("email support@payroll.justworks.com", "By its own pages, Justworks Payroll is cancelled by email: @."),
    "paychex": ("Paychex HR PEO only (terms version effective 10/7/2026): it can be ended on the last day of a Term", "If you have Paychex HR PEO, a different service, that agreement runs to the last day of its term instead."),
    "paycom": ("They mention an early termination fee", "Its report says this of many clients. Its terms speak of a fee for ending before the term is over, and let Paycom end at once if you stop using only Paycom for payroll."),
    "paycor": ("account closure form guide", "Paycor's terms send you to its own form guide for this: @."),
    "remote": ("90 days' prior written notice for Payroll Services", "That is the rule for Payroll Services."),
    "rippling": ("at least thirty (30) days before the term ends", "At {} the days count back from the end of your contract term: type its last day above the table, and the line under the table gives the last day for the notice. Your own agreement decides."),
    "toast-payroll": ("deactivation form must reach Toast before the last day of the quarter of the final payroll", "By its own pages, {} is ended with a form of its own, due before the last day of the quarter of your final payroll: @."),
    "trinet": ("at least 30 days before the monthly or annual renewal date", "At {}'s HR Platform the days count back from the end of your term: type its last day above the table, and the line under the table gives the last day for the notice. For its PEO service your agreement has it."),
}


# Where the letter goes, for the company typed above it and no other (2026-12-23): a shop owner had copied it at 2:05, looked for his own company among fifteen and was sent back
# to the page he came from. slug: (words of the page's own text under the letter or of a newest reading, the line). "@" = a link to that company's own cancel page.
NOTICE_PAGE = "payroll-provider-cancellation-notice"
LETTER_WAY = {
    "adp": ("ADP's RUN terms ask for writing and name no address", "ADP's RUN terms ask for writing and name no address. If your agreement names a way, use that one. If not, ask your ADP service center (@): is an email enough as written notice, and to which address? Get the answer in writing."),
    "paychex": ("877-729-2439", "Paychex's public pages name no address and no form. If your agreement names a way, use that one. If not, ask your payroll contact there, or its line for payroll clients, 877-729-2439: is an email enough as written notice, and to which address? Get the answer in writing."),
    "paycom": ("or through your account on its website", "Paycom's terms name no address for this: ask Paycom where in your account on its website the notice goes."),
    "remote": ("Remote's take legal notices in writing by email", "Remote's terms take legal notices in writing by email."),
    "rippling": ("2443 Fillmore St #380-7361, San Francisco, CA 94115, with a copy to support@rippling.com", "Rippling's terms want it by mail to its Legal Department, 2443 Fillmore St #380-7361, San Francisco, CA 94115, with a copy to support@rippling.com."),
    "trinet": ("TriNet's HR Platform terms on TriNet's notices page", "TriNet's HR Platform terms take legal notices on TriNet's notices page."),
}


# Without a last payday the letter must never stop payroll: with "run no payroll for a later payday" in it a company not yet set up elsewhere would have left seven
# people unpaid (a reader in the part of a bookkeeper, 2026-12-23). check.py holds this sentence in the built page.
NOTICE_GOES_ON = "Please run our payroll as usual through the day the service ends, or until an earlier last payday we name in writing."


def notice_letter_box(letter):
    letter = letter_gaps("cancellation letter", letter, (("[payroll company]", "c"), ("[today's date]", "a"), ("the first day our agreement allows", "e"), (NOTICE_GOES_ON, "d"), ("[a day two weeks from now]", "f"),
                                                         ("[year]", "y"), ("[your business]", "b"), (", client number [client number]", "n")))
    how = {}
    for slug, (words, line) in LETTER_HOW.items():
        if not any(words in r["value"] for r in rows(slug, "leaving_how_to_cancel") + rows(slug, "leaving_notice_or_fees")):
            raise SystemExit(f"cancellation letter: {slug}'s newest cancel steps no longer say '{words}'; look how it is ended now")
        key = re.sub("-(payroll|software)$", "", slug)
        way = LETTER_WAY.get(slug, ("", ""))
        if way[0] not in (ROOT / "content" / f"{NOTICE_PAGE}.md").read_text(encoding="utf-8"):
            raise SystemExit(f"cancellation letter: the page no longer says '{way[0]}' of {slug}; look where its notice goes now")
        how[key.split("-")[0]] = [line.replace("{}", next(p["name"] for p in PROVIDERS if p["slug"] == slug)), f"/cancel-{key}-payroll/", way[1]]
    draw = ('var c=X.value.trim(),n=g("rr-n").value.trim(),z=g("rr-d").value,k=days(),q=ends(k);if(!own)e.value=q;'
            'put("c",c);put("a",say(a.value));put("e",say(e.value)&&say(e.value)+", or on the first later day our agreement allows");put("d",say(z)&&"The last payday you run for us is "+say(z)+". Please run no payroll for a later payday.");'
            'put("f",say(ends(14)));put("y",years(a.value,z||e.value||ends(30)));put("b",g("rr-b").value.trim());W.n[0][0].textContent=n?", client number "+n:"";'
            'var h=I[who()]||["","",""],s=q?"At least "+k+" days\u2019 notice: sent on "+say(a.value)+", it runs until "+say(q)+". ":"";'
            's=(s+h[0]).trim();if(q)s+=" Your own agreement decides.";if(c&&!s)s="The table above has no number of days for this company. Look under \\u201cNotice periods named on the providers\\u2019 own pages\\u201d below, and in your agreement.";if(own&&q&&e.value<q)s+=" The day you typed comes before those days are over.";if(say(z))s+=" Every payday after "+say(z)+" has to run at the new company.";if(z&&e.value&&z>e.value)s+=" The last payday you typed is after the day the service ends.";'
            'fill(H,s,h[1],"its steps");fill(Y,h[2],h[1],"its phone lines");Y.parentNode.hidden=!h[2];')
    return ('<section class="jb rr" id="notice-letter" aria-label="Cancellation letter to your payroll company">'
            '<div class="jb-f" id="rr-f" hidden><p><label for="rr-c">Payroll company you are leaving</label><input id="rr-c" type="text" maxlength="60"></p>'
            '<p><label for="rr-d">Last payday with them (leave empty until the new company has confirmed its first one)</label><input id="rr-d" type="date"></p>'
            '<p><label for="rr-e">Day the service ends</label><input id="rr-e" type="date"></p>'
            '<p><label for="rr-b">Your business</label><input id="rr-b" type="text" maxlength="80" autocomplete="organization"></p>'
            '<p><label for="rr-n">Client number, if you have one</label><input id="rr-n" type="text" maxlength="40" autocomplete="off"></p></div>'
            '<p class="jb-a" id="rr-h" aria-live="polite"></p>'
            f'<div class="rr-l" id="rr-l">{letter.strip()}</div>'
            '<p class="pc-b" id="rr-k" hidden><button type="button" id="rr-y">Copy the letter</button><button type="button" id="rr-p">Print</button><span id="rr-s" role="status" aria-live="polite"></span></p>'
            '<p class="jb-a" id="rr-w" hidden><strong>Where to send it.</strong> <span></span></p>'
            '<p class="jb-s">What you type stays in your browser. Information, not legal advice.</p></section>\n'
            "<script>" + letter_js("notice", "Copied.", ("rr-c", "rr-d", "rr-b", "rr-n"), draw,
                                   f'var a=g("nb-d"),T=g("nb-t").querySelector("table"),e=g("rr-e"),H=g("rr-h"),Y=g("rr-w").lastChild,I={json.dumps(how, separators=(",", ":"))},own=false;'
                                   'function fill(o,s,u,t){o.textContent="";s.split(/@(?![a-z])/).forEach(function(x,i){if(i){var l=d.createElement("a");l.href=u;l.className="tx";l.textContent=t;o.appendChild(l)}o.appendChild(d.createTextNode(x))})}'
                                   'function who(){var w=X.value.trim().toLowerCase().split(/[^a-z]/)[0];return w==="intuit"?"quickbooks":w}'
                                   'function days(){var l=who(),k=0;[].forEach.call(T.tBodies[0].rows,function(r){if(l&&l===r.cells[0].textContent.toLowerCase().split(/[ (]/)[0])k=parseInt(r.cells[1].textContent,10)});return k}'
                                   'function ends(k){return k&&say(a.value)?new Date(Date.parse(a.value)+k*864e5).toISOString().slice(0,10):""}'
                                   'e.addEventListener("input",function(){own=!!e.value;draw()});a.addEventListener("input",draw);'
                                   'addEventListener("pageshow",function(){own=!!e.value&&e.value!==ends(days())});') + "</script>\n")      # after Back: a day the reader typed stays


# One paycheck in 2026 next to 2027 (owner, 2026-12-22): "2027 w4" is typed 1,263 times a week at Bing, 162 a month before; the W-4 on file stays, but the
# IRS's tables behind it change on January 1, and no assistant holds a reader's own pay. <!--paycheck--> stands on one page, the W-4 page.
# WITHHOLD: IRS Publication 15-T, "Percentage Method Tables for Automated Payroll Systems", 2026 and 2027 editions, read 2026-12-22: per filing status
# (s single or married filing separately, m married filing jointly, h head of household) the standard schedule and the Step 2 checkbox schedule,
# each as column A (from this adjusted annual wage) and column C (this much tax). Column D, the rates, is the same in both years. Compared that day with
# every row of the wage bracket tables both editions print: 8,591 of 8,592 amounts equal, one half a cent off by the IRS's own rounding.
WITHHOLD_RATES = [0, .10, .12, .22, .24, .32, .35, .37]
WITHHOLD = {
    2026: {"s": [[[0, 7500, 19900, 57900, 113200, 209275, 263725, 648100], [0, 0, 1240, 5800, 17966, 41024, 58448, 192979.25]], [[0, 8050, 14250, 33250, 60900, 108938, 136163, 328350], [0, 0, 620, 2900, 8983, 20512, 29224, 96489.63]]],
           "m": [[[0, 19300, 44100, 120100, 230700, 422850, 531750, 788000], [0, 0, 2480, 11600, 35932, 82048, 116896, 206583.5]], [[0, 16100, 28500, 66500, 121800, 217875, 272325, 400450], [0, 0, 1240, 5800, 17966, 41024, 58448, 103291.75]]],
           "h": [[[0, 15550, 33250, 83000, 121250, 217300, 271750, 656150], [0, 0, 1770, 7740, 16155, 39207, 56631, 191171]], [[0, 12075, 20925, 45800, 64925, 112950, 140175, 332375], [0, 0, 885, 3870, 8077.5, 19603.5, 28315.5, 95585.5]]]},
    2027: {"s": [[[0, 8000, 20800, 60025, 117125, 216325, 272550, 669375], [0, 0, 1280, 5987, 18549, 42357, 60349, 199237.75]], [[0, 8300, 14700, 34313, 62863, 112463, 140575, 338988], [0, 0, 640, 2993.5, 9274.5, 21178.5, 30174.5, 99618.88]]],
           "m": [[[0, 20300, 45900, 124350, 238550, 436950, 549400, 813950], [0, 0, 2560, 11974, 37098, 84714, 120698, 213290.5]], [[0, 16600, 29400, 68625, 125725, 224925, 281150, 413425], [0, 0, 1280, 5987, 18549, 42357, 60349, 106645.25]]],
           "h": [[[0, 16325, 34575, 85975, 125425, 224625, 280875, 677675], [0, 0, 1825, 7993, 16672, 40480, 58480, 197360]], [[0, 12463, 21588, 47288, 67013, 116613, 144738, 343138], [0, 0, 912.5, 3996.5, 8336, 20240, 29240, 98680]]]}}
SS_BASE = {2026: 184500, 2027: 192300}
PK_EVERY = (("52", "Every week"), ("26", "Every two weeks"), ("24", "Twice a month"), ("12", "Once a month"))
PK_STATUS = (("s", "Single or married filing separately"), ("m", "Married filing jointly"), ("h", "Head of household"))
PK_START = (2000, 26, "s")


def withheld(year, pay, times, status, box=False, other=0, deductions=0, credits=0, extra=0):
    """Worksheet 1A of Publication 15-T for a Form W-4 from 2020 or later: federal income tax for one payday."""
    wage = max(0, pay * times + other - deductions - (0 if box else 12900 if status == "m" else 8600))
    a, c = WITHHOLD[year][status][1 if box else 0]
    i = max(k for k in range(8) if a[k] <= wage)
    return max(0, (c[i] + (wage - a[i]) * WITHHOLD_RATES[i]) / times - credits / times) + extra


def cents(x):
    return f"${int(x * 100 + .5 + 1e-7) / 100:,.2f}"


def paycheck_rows(pay, times, status):
    """One payday, 2026 and 2027: income tax, Social Security, Medicare, what is left, and the employer's own share."""
    r2 = lambda x: int(x * 100 + .5 + 1e-7) / 100
    out = []
    for y in (2026, 2027):
        t, s, m = r2(withheld(y, pay, times, status)), r2(pay * .062), r2(pay * .0145)
        out.append((t, s, m, pay - t - s - m, s + m))
    return list(zip(*out))


def paycheck_words(a, b):
    d = round(b - a, 2)
    if not d:
        return f"This employee takes home the same in 2027 as in 2026: {cents(b)} a payday, if nothing else changes."
    return f"From the first 2027 payday this employee takes home {cents(abs(d))} {'more' if d > 0 else 'less'}: {cents(b)} instead of {cents(a)}, if nothing else changes."


def paycheck_box():
    pay, times, status = PK_START
    rows = paycheck_rows(pay, times, status)
    names = ("Federal income tax withheld", "Social Security, 6.2%", "Medicare, 1.45%", "Left after these taxes", "You pay on top: Social Security and Medicare")
    tr = "".join(f'<tr><th scope="row">{w}</th><td>{cents(a)}</td><td>{cents(b)}</td></tr>' for w, (a, b) in zip(names, rows))
    opts = lambda o, on: "".join(f'<option value="{v}"{" selected" if v == str(on) else ""}>{w}</option>' for v, w in o)
    field = lambda i, w: f'<p><label for="{i}">{w}</label><input id="{i}" inputmode="decimal" autocomplete="off" placeholder="0"></p>'
    data = json.dumps({"t": [WITHHOLD[2026], WITHHOLD[2027]], "b": [SS_BASE[2026], SS_BASE[2027]]}, separators=(",", ":"))
    read = long(OFFICIAL["withholding_2027"][0]["date_read"])
    return ('<section class="jb pc pk" id="paycheck-box" aria-label="One paycheck in 2026 and in 2027">'
            f'<div class="jb-f" id="pk-f" hidden><p><label for="pk-g">Pay before taxes, one payday</label><input id="pk-g" inputmode="decimal" autocomplete="off" value="{pay:,}"></p>'
            f'<p><label for="pk-e">You pay</label><select id="pk-e">{opts(PK_EVERY, times)}</select></p>'
            f'<p><label for="pk-s">Filing status on the Form W-4</label><select id="pk-s">{opts(PK_STATUS, status)}</select></p></div>'
            '<details id="pk-x" hidden><summary>Other steps of the Form W-4, 401(k), health premium</summary><div class="jb-f">'
            '<p class="pk-c"><label><input type="checkbox" id="pk-b"> The box in Step 2(c) is checked</label></p>'
            + field("pk-3", "Step 3, credits for the year") + field("pk-a", "Step 4(a), other income for the year") + field("pk-d", "Step 4(b), deductions for the year")
            + field("pk-c", "Step 4(c), extra tax each payday") + field("pk-k", "Traditional 401(k) from this pay") + field("pk-h", "Health premium before tax, this pay") + '</div></details>'
            f'<p class="jb-a" id="pk-o" aria-live="polite">{paycheck_words(rows[3][0], rows[3][1])}</p>'
            f'<div class="tw"><table><thead><tr><th scope="col">One payday</th><th scope="col">2026</th><th scope="col">2027</th></tr></thead><tbody id="pk-t">{tr}</tbody></table></div>'
            f'<p class="jb-s"><span id="pk-n" hidden></span>Worked out with Worksheet 1A and the percentage method tables of IRS Publication 15-T, <a href="https://www.irs.gov/pub/irs-prior/p15t--2026.pdf" rel="noopener">2026</a> and '
            f'<a href="https://www.irs.gov/publications/p15t" rel="noopener">2027</a> editions, read {read}, for a Form W-4 from 2020 or later. Not in it: state and local tax, and the federal (FUTA) and state unemployment tax you pay on each employee\'s first wages of the year. '
            'A payroll system may round the income tax to the dollar. What you type stays in your browser. Information, not tax advice.</p></section>\n'
            f"<script>window.PK={data};</script>\n<script>{PAYCHECK_JS}</script>\n")


def paycheck_table():
    """The same sum for six pays every two weeks and the three filing statuses: words and numbers an assistant or a reader without scripts can use."""
    head = "".join(f'<th scope="col">{w} {y}</th>' for w in ("Single", "Married jointly", "Head of household") for y in (2026, 2027))
    tr = "".join(f'<tr><th scope="row">${p:,}</th>' + "".join(f"<td>{cents(withheld(y, p, 26, s))}</td>" for s in "smh" for y in (2026, 2027)) + "</tr>" for p in (1000, 1500, 2000, 3000, 4000, 5000))
    return f'<div class="tw"><table class="pk-m"><thead><tr><th scope="col">Pay every two weeks</th>{head}</tr></thead><tbody>{tr}</tbody></table></div>\n'


# What the year-end forms cost for the reader's own number of forms (owner, 2026-12-22). <!--w2-forms--> stands on /payroll-w2-1099-fees/ only. The amounts are
# the ones in that page's table, each from the provider's own page; check.py compares them with the table. A to Z, never by price.
W2_YEARLY = ("SurePayroll", 50, 5)
W2_MAILED = (("Buddy Punch", 4.99), ("OnPay", 10), ("Square Payroll", 3))


# "Which company do you have now?" on a joining provider's page (12-22): Google showed /switch-to-gusto/ at places 7 to 9 for
# "how do I switch from TriNet / Namely / BambooHR to Gusto?", and the page never asked where the reader comes from. The box
# holds no fact about a company of its own: it reads the row the reader picks out of the table under it.
FROM_HELP = {"gusto": ("2027-01-31", "scheduled calls with Gusto's migration team", "a Gusto specialist enters employee data, payroll history and deductions")}


def from_box(slug):
    n = next(p["name"] for p in PROVIDERS if p["slug"] == slug)
    r, plan, base, per = next(x[:4] for x in sorted(listed_rates(slug), key=lambda x: x[2] + 5 * x[3]))
    end, small, large = FROM_HELP[slug]
    tail = f", free if you speak to its Sales team, (800) 936-0383, and create an account by {long(end)}."
    data = {"n": n, "p": plan, "b": base, "e": per, "d": long(r["date_read"]), "c": price_spot(slug),
            "h": [small + tail, large + tail] if TODAY.isoformat() <= end else None}
    return (f'<section class="jb jb--l fb" id="from-box" aria-label="Your own switch to {html.escape(n)}">'
            '<p class="jb-f" id="fb-f" hidden><b>Which payroll company do you have now?</b><label for="fb-s">Company</label><select id="fb-s"><option value="">Choose one</option></select>'
            '<label for="fb-n">People you pay</label><input id="fb-n" inputmode="numeric" autocomplete="off" value="5"></p>'
            '<div id="fb-a" aria-live="polite" hidden></div></section>\n'
            f"<script>{FROM_JS.replace('DATA', json.dumps(data, ensure_ascii=False).replace('</', '<' + chr(92) + '/'))}</script>\n")


FROM_JS = (
    '(function(){var d=document,g=function(i){return d.getElementById(i)},s=g("fb-s"),n=g("fb-n"),a=g("fb-a"),T=d.currentScript.nextElementSibling,D=DATA,tm,last="";'
    'function start(){T=d.querySelector("#from-box~.tw table,#from-box~.tw-n table");if(!T||!s)return;var R=[].slice.call(T.tBodies[0].rows),H=T.tHead.rows[0].cells;'
    'R.forEach(function(r,i){var o=d.createElement("option");o.value=i+1;o.textContent=r.cells[0].textContent.trim();s.appendChild(o)});var q=/[?&]people=(\\d{1,4})(?:&|$)/.exec(window.PEOPLE||location.search);if(q&&+q[1]>0&&+q[1]<1001)n.value=+q[1];'
    'function m(x){return"$"+x.toLocaleString("en-US",{maximumFractionDigits:2})}'
    'function draw(){var r=R[s.value-1],v=n.value.trim(),k=+v,ok=/^\\d+$/.test(v)&&k>0&&k<1001;a.hidden=!r;if(!r)return;var l=r.cells[0].querySelector("a"),w=r.cells[0].textContent.trim(),x=/^Another/.test(w)?"your present company":w,z=ok?k+(k===1?" person":" people"):"";'
    'a.innerHTML="<p><b></b></p><ul>"+"<li><b></b> <span></span></li>".repeat(D.h?4:3)+"</ul>";a.querySelector("p b").textContent="From "+x+" to "+D.n+(z?", "+z:"");'
    'var L=a.querySelectorAll("li"),i=0;function put(h,t,el){var q=L[i++];q.firstChild.textContent=h+":";q.lastChild.innerHTML=t;if(el){q.appendChild(d.createTextNode(" "));q.appendChild(el)}}'
    'put(H[1].textContent,r.cells[1].innerHTML+".");'
    'if(D.h)put("Help with it",ok?D.h[k<10?0:1]:"type how many people you pay.");'
    'var c=null;if(l){c=l.cloneNode(false);c.textContent="Steps, records and last bill"}put("Leaving "+x,r.cells[2].innerHTML+".",c);'
    'var e=d.createElement("a");e.href=D.c.replace(/(#.*)?$/,ok&&k!==5?"?people="+k+"$1":"$1");e.textContent="Every plan";put(D.n+"\u2019s price"+(z?" for "+z:""),(ok?"<b>"+m(D.b+D.e*k)+"</b> a month on "+D.p+" (":"on "+D.p+", ")+m(D.b)+" and "+m(D.e)+" for each"+(ok?")":"")+", as its page showed on "+D.d+", before any offer.",e)}'
    'function used(){draw();clearTimeout(tm);tm=setTimeout(function(){var w=s.options[s.selectedIndex].textContent;if(s.value&&w!==last){last=w;if(typeof window.gtag==="function")window.gtag("event","from_used",{from:w})}},1200)}'
    's.addEventListener("change",used);n.addEventListener("input",used);g("fb-f").hidden=false;draw();addEventListener("pageshow",draw)}'
    'if(d.readyState==="loading")d.addEventListener("DOMContentLoaded",start);else start()})();')


# "Who runs your payroll now?" on the year-end page (owner, 2026-12-22): on a phone the table of last days began five screens down, with its third column cut off,
# and that page is the one most link cards lead to. <!--my-last-day--> stands under its opening only. The box holds no day of its own: it shows the row the reader
# picks out of the table further down, "(passed)" included, and a link to that company's cancel page. No partner link: the letters say this page has none.
_MY_LAST_DAY = re.compile(r"<!--my-last-day-->(.*?)<!--/my-last-day-->\n*", re.S)


def my_last_day_box(md, names=""):
    # names: what stands between the two markers, the days of the most-asked companies, shown until the reader picks one (check.py holds them to the table)
    table = re.search(r"((?:^\|.*\n)+)\n*<!--lastdays-->", md, re.M)
    if not table:       # the table goes in January; the box goes with it
        return ""
    opts, leave = "", []
    for ln in table.group(1).strip().splitlines()[2:]:
        name = ln.strip().strip("|").split("|")[0].strip()
        page = re.search(r"\(/(switch-to-[a-z0-9-]+)/\)", name).group(1)
        leave.append(cancel_page(next(p["slug"] for p in PROVIDERS if p["page"] == page)) or "")
        opts += f'<option value="{len(leave)}">{html.escape(re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", name))}</option>'
    first = first_open_day()
    day = lambda m: m.group(0) + " (passed)" if _last_day(m) < first else f'<span data-d="{_last_day(m)}">{m.group(0)}</span>'
    names = re.sub(r"<li>.*?</li>", lambda li: _LASTDAY.sub(day, li.group(0)), names.strip(), flags=re.S)
    names = f'<div id="ld-d">{names}</div>' if "<li>" in names else ""
    return ('<section class="jb jb--l ld fb" id="my-last-day" aria-label="Your own provider\'s last day for 2026">'
            f'<p class="jb-f" id="ld-f" hidden><b>Who runs your payroll? See its last day for 2026.</b><label for="ld-s">Company</label><select id="ld-s"><option value="">Choose one of {len(leave)}</option>{opts}</select></p>'
            f'{names}<div id="ld-a" aria-live="polite" hidden></div></section>\n'
            f"<script>{LAST_DAY_JS.replace('LEAVE', json.dumps(leave)).replace('ROOT', json.dumps(BASE)).replace('NOTE', json.dumps(LAST_DAY_NOTE))}</script>\n")


# the conditions of the table's own note that a reader of one row would miss
LAST_DAY_NOTE = ('<p class="jb-s">For employees paid by direct deposit on Thursday, December 31, 2026, unless a line says otherwise; not for a paper check. If your own account shows an earlier day, '
                 'that day counts. The January line is for pay that already had a 2026 payday; pay handed over in January belongs to 2027. <a href="#last-day-2026-payroll">All 12, with the notes</a>. Payday on Friday, January 1? It is a bank holiday: <a href="#payday-january-1">which year it counts for, by company</a>.</p>')
LAST_DAY_JS = (
    '(function(){var d=document,g=function(i){return d.getElementById(i)},s=g("ld-s"),a=g("ld-a"),C=LEAVE,B=ROOT,N=NOTE,tm,last="";'
    'function start(){var T=g("last-day-2026-payroll");while(T&&!/\\btw-l\\b/.test(T.className))T=T.nextElementSibling;T=T&&T.querySelector("table");if(!T||!s||T.tBodies[0].rows.length!==C.length)return;'
    'var R=T.tBodies[0].rows,H=T.tHead.rows[0].cells;'
    'function draw(){var r=R[s.value-1],D=g("ld-d");a.hidden=!r;if(D)D.hidden=!!r;if(!r)return;var w=s.options[s.selectedIndex].textContent,c=C[s.value-1],n=0;'
    'a.innerHTML="<p><b></b></p><ul>"+"<li><b></b> <span></span></li>".repeat(c?4:3)+"</ul>"+N;a.querySelector("p b").textContent=w;var L=a.querySelectorAll("li");'
    'function put(h,t){var q=L[n++];q.firstChild.textContent=h+":";q.lastChild.innerHTML=t+(/[.!?]\\s*$/.test(t)?"":".")}'
    'put(H[1].textContent,r.cells[1].innerHTML);put(H[2].textContent,r.cells[2].innerHTML);'
    'put("Read on its own pages",r.cells[3].innerHTML+(r.cells[1].textContent.indexOf("\u2020")<0?"":". A day with \u2020 is counted by this site from its lead time"));'
    'if(c)put("Leaving "+w,\'<a href="\'+B+c+\'/" data-out="\'+c+\'" data-pos="my-last-day">Its notice, last bill and records</a>\')}'
    'function used(){draw();clearTimeout(tm);tm=setTimeout(function(){var w=s.options[s.selectedIndex].textContent;if(s.value&&w!==last){last=w;if(typeof window.gtag==="function")window.gtag("event","lastday_used",{from:w})}},1200)}'
    's.addEventListener("change",used);g("ld-f").hidden=false;draw();addEventListener("pageshow",draw)}'
    'if(d.readyState==="loading")d.addEventListener("DOMContentLoaded",start);else start()})();')


# "Which state unemployment sites are down for employers?" (owner, 2026-12-23). Cyberattacks took the unemployment systems of at least 17 states offline in
# December 2026, the employers' side too: the accounts a new payroll company needs. research/state-sites.csv holds one row per state, read on the state's own
# pages: state, status (closed | part | again | planned | none | unread), label (other words for the status, "Closed on December 15"), agency, says (our sentence),
# words (the agency's sentence it rests on), page_date, until (the last day of a planned closing; after it the state has no notice), url, more ("words|address", a
# second page), read_at. {{sites:table}} writes the states with a notice, {{sites:quiet}} the ones without, {{sites:box}} the box that shows the reader's own
# state, {{sites:<status>}} the names, {{sites:n_<status>}} their number, {{sites:day}} and {{sites:hour}} the last reading. owner/tools/state_sites.py opens every page again and says which
# sentence is gone. No row, no table: with the file away the tokens are empty and the page keeps its old text. Undo: take the section out of the page.
SITES_PAGE = "which-state-unemployment-sites-are-down-for-employers"


def state_sites():
    f = ROOT / "research" / "state-sites.csv"
    rs = sorted(csv.DictReader(f.open()), key=lambda r: r["state"]) if f.exists() else []
    for r in rs:
        r["was"] = r["status"]      # as it was read: the words about an old reading need it
        if r["status"] == "planned" and r["until"] < TODAY.isoformat():     # over: the page read had no other notice
            r.update(status="none", label="", says="", page_date="", more="")
        elif r["status"] == "closed" and r["until"] and r["until"] < TODAY.isoformat():     # known only from a dated release: it does not stand for ever
            r.update(status="changed", label="Nothing newer than " + r["page_date"])
        elif r["status"] in ("closed", "part", "again", "none") and (TODAY - date.fromisoformat(r["read_at"][:10])).days > 1:       # nobody could read it for a day: no status
            r.update(status="changed" if r["says"] else "unread", label="Not read again since " + long(r["read_at"][:10]).split(",")[0] if r["says"] else "", says=r["says"] and "As read on " + long(r["read_at"][:10]) + ": " + r["says"])
        elif r["status"] == "planned" and (TODAY - date.fromisoformat(r["read_at"][:10])).days > 1:
            r["says"] = "As read on " + long(r["read_at"][:10]) + ": " + r["says"]
    return rs


SITE_NUM = "none one two three four five six seven eight nine ten eleven twelve".split()
SITE_WORDS = {"closed": "Closed", "part": "Open in part", "again": "Open again", "planned": "Planned closing", "changed": "Notice changed", "none": "No notice found", "unread": "Not read by us"}
SITE_SAYS = {"none": "The page we read has no notice of an outage for employers. That is no proof that every part works: we sign in nowhere",
             "unread": "This site lets no program read it, so we do not know. The agency's own page tells you"}


def site_link(r, words=None):
    return f"[{words or r['agency']}]({r['url']})"


def site_word(r):
    return r["label"] or SITE_WORDS[r["status"]]


def site_says(r):       # our sentence with its page, and the second page where there is one
    more = "".join("; [{}]({})".format(*m.split("|")) for m in r["more"].split("||")) if r["more"] else ""
    return f"{md_cell(r['says'])} ({site_link(r)}{', ' + r['page_date'] if r['page_date'] else ''}{more})"


def sites_token(arg):
    rs = state_sites()
    if not rs:
        raise SystemExit("{{sites:...}}: research/state-sites.csv is missing or empty")
    bad = [r["state"] for r in rs if r["status"] not in SITE_WORDS or not r["url"].startswith("https://") or not r["read_at"][:10] <= TODAY.isoformat()]
    if bad:
        raise SystemExit(f"research/state-sites.csv: status, address or reading day is wrong for {', '.join(bad)}")
    of = lambda s: [r for r in rs if r["status"] == s]
    newest = max(r["read_at"] for r in rs)
    old = (TODAY - date.fromisoformat(newest[:10])).days > 1        # nobody has read the pages for more than a day: every sentence says so (2026-12-23)
    shut = [r for r in rs if r["was"] == "closed"] if old else of("closed")
    if arg == "opening":        # the page's first paragraph: today's closed states, the closed ones of an old reading, or none
        on = f"On {sites_token('day')}"
        own = [r for r in shut if not r["short"]]       # known from the agency's own page; the others have their sentence in the column "short"
        names = and_list([site_link(r, r["state"]) for r in own])
        by = "that state's own page" if len(own) == 1 else "those states' own pages"
        rest = [r for r in shut if r["short"]]
        if not shut:
            back = and_list([site_link(r, r["state"]) for r in of("again")])
            return (f"{on}, at {sites_token('hour')}, no state agency's page that we could read said that employers cannot get into their online unemployment accounts."
                    + (f" Open again after an outage: {back}." if back else ""))
        if old:
            also = and_list([r["state"] for r in rest])
            return ((f"{on}, the last day this table was read, employers could not get into their online unemployment accounts in {names}, by {by}." if own else f"{on} this table was last read.")
                    + (f" {also} {'were' if len(rest) > 1 else 'was'} listed with an outage too, by news reports or a maintenance page." if rest else "") + " For today open your state's own page, linked or named in [the table and the lists below it](#state-sites).")
        more = sum(r["deadlines"].startswith("**More time") for r in shut)
        return ((f"{on}, at {sites_token('hour')}, employers could not get into their online unemployment accounts in {names}, by {by}." if own else f"{on}, at {sites_token('hour')}:")
                + "".join(" " + r["short"] for r in rest)
                + ("" if not more else " It gives employers [more time for deadlines](#deadlines)." if len(shut) == 1 else
                   f" [{SITE_NUM[more].capitalize()} of these {SITE_NUM[len(shut)]} states](#deadlines) {'gives' if more == 1 else 'give'} employers more time for deadlines."))
    if arg == "accessline":     # on the page about state access
        if not shut:
            return f"Read on {sites_token('day')}: no page we could read says that it is closed to employers."
        return f"{'Last read' if old else 'Read'} on {sites_token('day')}: closed to employers in {and_list([r['state'] for r in shut]) if old else sites_token('closed')}."
    if arg == "checkline":      # on the year-end checklist
        return f"Unemployment sites closed to employers on {sites_token('day')}: {and_list([r['state'] for r in shut]) if old else sites_token('closed')}" if shut else f"Unemployment sites after the outages of December, read on {sites_token('day')}"
    if arg == "someclosed":     # in the middle of other pages' sentences
        return f"some states' unemployment sites {'were closed to employers on ' + sites_token('day') if old else 'are closed to employers for now'}" if shut else "some states' unemployment sites were closed to employers in December"
    if arg == "Someclosed":
        return "S" + sites_token("someclosed")[1:]
    if arg == "howoften":
        return f"The pages were last opened on {sites_token('day')}." if old else "A program opens those pages again several times a day."
    if arg in SITE_WORDS:       # "Connecticut, Kansas (on December 15), Maine, Maryland and Texas (maintenance page)"
        return and_list([r["state"] + (f" ({r['label'].lower().replace('closed ', '').replace('december', 'December')})" if r["label"] else "") for r in of(arg)])
    if arg == "firm":           # the closed ones without a reservation
        return and_list([r["state"] for r in of("closed") if not r["label"]])
    if arg.startswith("N_"):    # at the head of a sentence
        return sites_token("n_" + arg[2:]).capitalize()
    if arg.startswith("n_"):
        n = len(of(arg[2:])) if arg != "n_all" else len(rs)
        return ("no one two three four five six seven eight nine ten eleven twelve".split()[n] if n < 13 else str(n))
    if arg == "day":
        return long(newest[:10])
    if arg == "hour":
        h, m = int(newest[11:13]), newest[14:16]
        return f"{(h - 1) % 12 + 1}{':' + m if m != '00' else ''} {'AM' if h < 12 else 'PM'} Pacific time"
    if arg == "table":
        out = ["| State | What the notice says |", "|---|---|"]
        for s in ("closed", "changed", "unread", "part", "again", "planned"):     # of the unread ones only those of which somebody else printed the agency's statement
            out += [f"| {r['state']}: {site_word(r)[0].lower() + site_word(r)[1:]} | {site_says(r)} |" for r in of(s) if r["says"]]
        return "\n".join(out)
    if arg == "deadlines":      # what the states with an outage say about employers' deadlines; a row stays after its site is back, because late answers are asked then
        out = sorted((r for r in rs if r["deadlines"]), key=lambda r: (not r["deadlines"].startswith("**More time"), r["state"]))
        more = [r["state"] for r in out if r["deadlines"].startswith("**More time")]
        head = f"{'Only ' + SITE_NUM[len(more)] if more else 'None'} of the {SITE_NUM[len(out)]} states below, in the notices we could read{' by ' + sites_token('day') if old else ''}{': ' + and_list(more) if more else ''}."
        word = lambda r: "" if r["status"] == "closed" or old else " (" + site_word(r)[0].lower() + site_word(r)[1:] + ")"
        return head + f"\n\n| State | Employers' deadlines |\n|---|---|\n" + "\n".join(f"| {r['state']}{word(r)} | {r['deadlines']} |" for r in out)
    if arg == "quiet":          # an old reading keeps its list, under the day it was read
        return and_list(site_link(r, r["state"]) + (f" (its closing announced for {long(r['until'])} is over)" if r["was"] == "planned" else "") for r in rs if (r["was"] in ("none", "planned") and r["status"] in ("none", "unread") if old else r["status"] == "none") and not r["says"])
    if arg == "refused":        # the sites that let no program in; one that could not be read again since yesterday stands apart
        fell = [r for r in rs if r["status"] == "unread" and r["was"] != "unread" and not r["says"]]
        return and_list(site_link(r, r["state"]) for r in rs if r["was"] == "unread" and not r["says"]) + (f". Not read again since the day before: {and_list(site_link(r, r['state']) for r in fell)}" if fell and not old else "")
    if arg == "box":
        return "<!--state-box-->"
    if arg.startswith("state,"):    # a quick answer about one state: "Closed when read on December 23, 2026, at 7:47 AM Pacific time. ..."
        r = next(x for x in rs if x["state"] == arg[6:])
        if r["status"] == "changed":
            return f"Not known for today. {r['says'] if r['says'].startswith(('As read on ', 'Its page')) else 'The notice has changed since we read it; before that it said: ' + r['says']}. The page it rests on is linked in [its row](#state-sites)."
        yes = {"closed": "No, by its own page", "part": "In part, by its own page", "again": "Yes, by its own page", "none": "We found no notice on its page", "planned": "Yes, with a closing planned, by its own page"}.get(r["status"], "Not known")
        return f"{yes}, read on {long(r['read_at'][:10])}, at {sites_token('hour')}. {(r['says'] or SITE_SAYS[r['status']])}. The page it rests on is linked in [its row](#state-sites)."
    if arg.startswith("note,"):     # in that state's own section, as long as its site is not open: "Closed on December 23, 2026: ..."
        r = next(x for x in rs if x["state"] == arg[5:])
        return f"**Its unemployment site, read on {long(r['read_at'][:10])}:** {site_says(r)}.\n\n" if r["status"] in ("closed", "part", "planned") else ""
    raise SystemExit(f"{{{{sites:{arg}}}}}: no such part")


def state_box():
    rs = state_sites()
    data = [[r["state"], site_word(r), r["says"] or SITE_SAYS[r["status"]], r["url"], r["agency"], r["page_date"]] + (r["more"].split("||")[0].split("|") if r["more"] else []) for r in rs]
    opts = "".join(f'<option value="{i}">{r["state"]}</option>' for i, r in enumerate(rs))
    return ('<section class="jb jb--l ld fb" id="state-box" aria-label="Your own state\'s unemployment site for employers">'
            f'<p class="jb-f" id="sb-f" hidden><b>Is your state\'s unemployment site open to employers?</b><label for="sb-s">State</label><select id="sb-s"><option value="">Choose one of {len(rs)}</option>{opts}</select></p>'
            '<div id="sb-a" aria-live="polite" hidden></div>'
            f'<p class="jb-s" id="sb-w" hidden><b>More than a day old:</b> this table was last read on {sites_token("day")}. Open the state\'s own page for today.</p></section>\n'
            f"<script>{STATE_JS.replace('ROWS', json.dumps(data, ensure_ascii=False).replace('</', '<' + chr(92) + '/')).replace('READAT', json.dumps(max(r["read_at"] for r in rs).replace(" ", "T") + ":00-08:00")).replace('READ', json.dumps(sites_token('day')))}</script>\n")


STATE_JS = (
    '(function(){var d=document,g=function(i){return d.getElementById(i)},s=g("sb-s"),a=g("sb-a"),R=ROWS,D=READ,tm,sent=false;if(!s||!a)return;'
    'function draw(){var r=s.value===""?null:R[s.value];a.hidden=!r;if(!r)return;var P=[],p;for(var i=0;i<3;i++){p=d.createElement("p");P.push(p)}'
    'p=d.createElement("b");p.textContent=r[0]+": "+r[1].charAt(0).toLowerCase()+r[1].slice(1);P[0].appendChild(p);P[1].textContent=r[2]+". ";'
    'if(r[6]){p=d.createElement("a");p.href=r[7];p.rel="noopener";p.textContent=r[6].charAt(0).toUpperCase()+r[6].slice(1);P[1].appendChild(p)}'
    'p=d.createElement("a");p.href=r[3];p.rel="noopener";p.textContent=r[4]+(r[1].indexOf("Not")?", the page we read":"");P[2].className="jb-s";P[2].appendChild(p);'
    'P[2].appendChild(d.createTextNode((r[1].indexOf("Not")?" on "+D+(r[5]?" (its notice: "+r[5]+")":""):"")+". This can change within hours: that page is newer than this line."));'
    'a.textContent="";P.forEach(function(q){a.appendChild(q)})}'
    'function used(){draw();clearTimeout(tm);tm=setTimeout(function(){if(s.value!==""&&!sent){sent=true;if(typeof window.gtag==="function")window.gtag("event","state_used")}},1200)}'
    's.addEventListener("change",used);g("sb-f").hidden=false;draw();addEventListener("pageshow",draw);'
    'var W=g("sb-w"),H=Date.now()-Date.parse(READAT);if(W&&H>108e6)W.hidden=false})();')


def w2_forms_box():
    n = 5
    sums = ", ".join(f"{p} <b>{money(f * n)}</b>" for p, f in W2_MAILED)
    return ('<section class="jb jb--l" id="w2-box" aria-label="Year-end form fees for your number of forms">'
            f'<p class="jb-f" id="w2-f" hidden><b>What would your forms cost?</b><label for="w2-n">W-2s and 1099s for 2026</label><input id="w2-n" inputmode="numeric" autocomplete="off" value="{n}"></p>'
            f'<p class="jb-a" id="w2-a" aria-live="polite">For <span id="w2-c">{n} forms</span>, SurePayroll\'s yearly charge is <b>{money(W2_YEARLY[1] + W2_YEARLY[2] * n)}</b>. '
            f'A paper copy of each by mail: {sums}. Listed prices from the table above, before any offer.</p></section>\n'
            f"<script>{W2_JS.replace('YEARLY', json.dumps(W2_YEARLY[1:])).replace('MAILED', json.dumps([f for _, f in W2_MAILED]))}</script>\n")


# "When can my payroll contract end?" (AI desk, 2026-12-22). <!--notice-box--> stands under the table on /payroll-provider-cancellation-notice/ only. The days
# of notice are read out of the table's second column, so a term stands once; the reader's two dates stay in the browser. No partner link.
NOTICE_DAY, NOTICE_TERM_END, NOTICE_RENEW = date(2026, 12, 23), date(2027, 1, 31), 30


def notice_box(table):
    by = NOTICE_TERM_END - timedelta(days=NOTICE_RENEW)
    return ('<section class="jb pc" id="notice-box" aria-label="Your own notice dates">'
            f'<div class="jb-f" id="nb-f" hidden><p><label for="nb-d">Day your written notice goes in</label><input id="nb-d" type="date" value="{NOTICE_DAY.isoformat()}"></p>'
            f'<p><label for="nb-e">Last day of your term (Rippling, TriNet)</label><input id="nb-e" type="date" value="{NOTICE_TERM_END.isoformat()}"></p></div>'
            '<style>#nb-t th,#nb-t td{white-space:normal}#nb-t td:last-child{min-width:92px}</style>'
            f'<div class="tw-n" id="nb-t">{table}</div>'
            f'<p class="jb-a" id="nb-a" aria-live="polite">Rippling and TriNet\'s HR Platform count back from the end of a term instead: for a term whose last day is <b id="nb-x">{long(NOTICE_TERM_END.isoformat())}</b>, '
            f'notice at least {NOTICE_RENEW} days ahead goes in by <b id="nb-y">{long(by.isoformat())}</b><span id="nb-z"></span>.</p></section>\n'
            f"<script>{NOTICE_JS.replace('RENEW', str(NOTICE_RENEW))}</script>\n")


NOTICE_JS = (
    '(function(){var d=document,g=function(i){return d.getElementById(i)},a=g("nb-d"),e=g("nb-e"),T=g("nb-t").querySelector("table"),D=864e5,tm,sent=false;if(!a||!e||!T)return;'
    'var M=["January","February","March","April","May","June","July","August","September","October","November","December"],n=new Date(),now=Date.UTC(n.getFullYear(),n.getMonth(),n.getDate());'
    'function day(x){return/^20\\d\\d-\\d\\d-\\d\\d$/.test(x.value)?Date.parse(x.value):NaN}'
    'function say(t){var o=new Date(t);return isNaN(t)?"\\u2013":M[o.getUTCMonth()]+" "+o.getUTCDate()+", "+o.getUTCFullYear()}'
    'function draw(){var s=day(a),z=day(e),y=z-RENEW*D;T.tHead.rows[0].cells[2].textContent=isNaN(s)?"Pick the day above":"Notice on "+say(s)+" runs until";'
    '[].forEach.call(T.tBodies[0].rows,function(r){r.cells[2].textContent=say(s+parseInt(r.cells[1].textContent,10)*D)});'
    'g("nb-x").textContent=say(z);g("nb-y").textContent=say(y);g("nb-z").textContent=y<now?" (that day has passed)":""}'
    'function used(){draw();clearTimeout(tm);tm=setTimeout(function(){if(!sent){sent=true;if(typeof window.gtag==="function")window.gtag("event","notice_used")}},1500)}'
    'a.value=new Date(now).toISOString().slice(0,10);a.addEventListener("input",used);e.addEventListener("input",used);g("nb-f").hidden=false;draw();addEventListener("pageshow",draw)})();')


W2_JS = (
    '(function(){var d=document,n=d.getElementById("w2-n"),a=d.getElementById("w2-a"),c=d.getElementById("w2-c"),Y=YEARLY,M=MAILED,tm,sent=false;if(!n||!a)return;'
    'function m(x){return"$"+(Math.round(x*100)/100).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2}).replace(".00","")}'
    'function draw(){var v=n.value.trim(),k=+v,ok=/^\\d+$/.test(v)&&k>0&&k<1001,B=a.querySelectorAll("b");c.textContent=ok?(k===1?"1 form":k.toLocaleString("en-US")+" forms"):"1 to 1,000 forms";'
    'B[0].textContent=ok?m(Y[0]+Y[1]*k):"\\u2013";M.forEach(function(f,i){B[i+1].textContent=ok?m(f*k):"\\u2013"})}'
    'n.addEventListener("input",function(){draw();clearTimeout(tm);tm=setTimeout(function(){if(!sent){sent=true;if(typeof window.gtag==="function")window.gtag("event","w2forms_used")}},1500)});d.getElementById("w2-f").hidden=false;draw();addEventListener("pageshow",draw)})();')


PAYCHECK_JS = (
    '(function(){var d=document,P=window.PK,g=function(i){return d.getElementById(i)},G=g("pk-g"),T=g("pk-t"),O=g("pk-o"),N=g("pk-n"),e=g("pk-e"),s=g("pk-s"),tm,sent=false;if(!P||!G)return;'
    'var R=[0,.1,.12,.22,.24,.32,.35,.37],F=["pk-3","pk-a","pk-d","pk-c","pk-k","pk-h"];'
    'function num(x){var v=x.value.replace(/[$,\\s]/g,"");return v===""?0:/^\\d*\\.?\\d+$|^\\d+\\.$/.test(v)?+v:NaN}'
    'function r2(x){return Math.floor(x*100+.5+1e-7)/100}'
    'function m(x){return"$"+(Math.round(x*100)/100).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2})}'
    'function tax(t,w,n,v){var b=g("pk-b").checked,a=Math.max(0,w*n+v[1]-v[2]-(b?0:s.value==="m"?12900:8600)),k=t[s.value][b?1:0],i=7;while(k[0][i]>a)i--;return r2(Math.max(0,(k[1][i]+(a-k[0][i])*R[i])/n-v[0]/n)+v[3])}'
    'function draw(){var p=num(G),n=+e.value,v=F.map(function(i){return num(g(i))}),bad=!(p>0)||p>1e6||v.some(function(x){return isNaN(x)}),f=p-v[5],over=!bad&&v[4]+v[5]>p,c=[];'
    'if(!bad&&!over)c=[0,1].map(function(y){var t=tax(P.t[y],f-v[4],n,v),a=r2(f*.062),q=r2(f*.0145);return[t,a,q,p-v[4]-v[5]-t-a-q,a+q]});var neg=c.length&&(c[0][3]<0||c[1][3]<0);if(neg)c=[];'
    '[].forEach.call(T.rows,function(r,i){[0,1].forEach(function(y){r.cells[y+1].textContent=c.length?m(c[y][i]):"\\u2013"})});'
    'T.rows[3].cells[0].textContent="Left after these taxes"+(v[4]>0&&v[5]>0?", the 401(k) and the premium":v[4]>0?" and the 401(k)":v[5]>0?" and the premium":"");'
    'var h=c.length?r2(c[1][3])-r2(c[0][3]):0;h=Math.round(h*100)/100;'
    'O.textContent=bad?"Type the pay for one payday, in dollars.":over?"The 401(k) and the premium are more than the pay.":neg?"These taxes, and what else you typed, are more than the pay.":h?(f*n>P.b[0]?"On a payday before the Social Security limit, this employee takes home ":"From the first 2027 payday this employee takes home ")+m(Math.abs(h))+(h>0?" more":" less")+(f*n>P.b[0]?" in 2027: ":": ")+m(c[1][3])+" instead of "+m(c[0][3])+", if nothing else changes."'
    ':(f*n>P.b[0]?"On a payday before the Social Security limit, this employee":"This employee")+" takes home the same in 2027 as in 2026: "+m(c[1][3])+" a payday, if nothing else changes.";'
    'var z=c.length&&f*n>P.b[0],w=z&&f*n>P.b[1],u=c.length&&f*n>2e5,l=P.b.map(function(x){return"$"+x.toLocaleString("en-US")});N.hidden=!z;N.textContent=z?(w?"At this pay the yearly limit for Social Security tax ("+l[0]+" in 2026, "+l[1]+" in 2027) is reached during the year":"At this pay the yearly limit for Social Security tax is reached in 2026 ("+l[0]+") but not in 2027 ("+l[1]+")")+"; the table shows a payday before that. The tax starts again each January, so the first paycheck of 2027 can be smaller than the last of 2026."+(u?" Above $200,000 in the year, 0.9% more Medicare tax is withheld; that is not in the table.":"")+" ":""}'
    'function used(){draw();clearTimeout(tm);tm=setTimeout(function(){if(!sent){sent=true;if(typeof window.gtag==="function")window.gtag("event","paycheck_used",{every:e.value})}},1500)}'
    '[G,e,s,g("pk-b")].concat(F.map(g)).forEach(function(x){x.addEventListener("input",used)});g("pk-f").hidden=false;g("pk-x").hidden=false;draw();addEventListener("pageshow",draw)})();')


BILL_JS = (
    '(function(){var d=document,R=window.YB,g=function(i){return d.getElementById(i)},n=g("yb-n"),T=g("yb-t"),O=g("yb-o"),C=g("yb-c"),tm,sent=false;if(!R||!n)return;'
    'var q=/[?&]people=(\\d{1,4})(?:&|$)/.exec(window.PEOPLE||location.search),A=[].slice.call(O.querySelectorAll("a")).concat(C),H=A.map(function(a){return a.getAttribute("href")});'
    'if(q&&+q[1]>0&&+q[1]<1001)n.value=+q[1];g("yb-f").hidden=false;'
    'function m(x){return"$"+(Math.round(x*100)/100).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2}).replace(".00","")}'
    'function draw(){var v=n.value.trim(),c=+v,ok=/^\\d+$/.test(v)&&c>0&&c<1001,s=function(r){return ok?m(r[0]+r[1]*c):"\\u2013"};'
    '[].forEach.call(d.querySelectorAll(".yb-h"),function(e){e.textContent=ok?(c===1?"1 person":c.toLocaleString("en-US")+" people"):"1 to 1,000 people"});'
    'R.o.forEach(function(r,i){T.rows[i].cells[1].textContent=s(r)});R.e.forEach(function(r,i){O.children[i].lastChild.textContent=s(r)});'
    'A.forEach(function(a,i){a.setAttribute("href",H[i].replace(/(#.*)?$/,ok&&c!==5?"?people="+c+"$1":"$1"))})}'
    'n.addEventListener("input",function(){draw();clearTimeout(tm);tm=setTimeout(function(){if(!sent&&typeof window.gtag==="function"){sent=true;window.gtag("event","bill_used",{people:+n.value})}},1500)});draw();addEventListener("pageshow",draw)})();')


# The number of people typed into one tool is the next tool's start (owner, 2026-12-22): all four readers typed theirs again on every page, one three times. It stays in the
# tab's own memory until the tab is closed; an address with ?people= wins. Nothing is sent: the events are the ones each tool had. Only fields that hold a number of people
# are named here, never a bill, a price or a pay. The privacy and disclosure pages say so (check.py holds all three together). Undo: PEOPLE_FIELDS = ().
PEOPLE_FIELDS = ("jb-n", "yb-n", "mb-n", "fy-n", "fb-n", "calc-n", "sb-n")
PEOPLE_JS = (
    '(function(){var s,v,q=/[?&]people=(\\d{1,4})(?:&|$)/.exec(location.search);function ok(x){return/^\\d{1,4}$/.test(x)&&+x>0&&+x<1001}'
    'function put(x){try{if(ok(x))s.setItem("people",+x)}catch(e){}}try{s=sessionStorage;v=s.getItem("people")}catch(e){}if(q)put(q[1]);window.PEOPLE=q?location.search:ok(v)?"?people="+v:"";'
    'document.addEventListener("input",function(e){var t=e.target;if(t&&/^(?:FIELDS)$/.test(t.id))put(t.value.trim())})})();').replace("FIELDS", "|".join(PEOPLE_FIELDS))


def people_js(body):
    return f"<script>{PEOPLE_JS}</script>\n" if any(f'id="{i}"' in body for i in PEOPLE_FIELDS) else ""


JAN_BOX_JS = (
    '(function(){var d=document,R=window.JB,g=function(i){return d.getElementById(i)},n=g("jb-n"),f=g("jb-f"),T=g("jb-t"),go=g("jb-go"),Y=g("jb-y"),yh=Y&&Y.getAttribute("href"),tm,sent=false,u;if(!R||!n)return;'
    'var k=new Date(Date.now()-162e5).toISOString().slice(0,10),D=["January 8","January 15"],q=/[?&]people=(\\d{1,4})(?:&|$)/.exec(window.PEOPLE||location.search),HOL=["2026-12-25","2027-01-01"],to=go&&go.getAttribute("href"),Q=T?[].filter.call(T.rows,function(r){return r.cells.length>2}):[],P=Q.map(function(r){return r.cells[2].firstChild.getAttribute("href")});'     # 11:30 PM EST, as LAST_DAYS_JS
    'if(q&&+q[1]>0&&+q[1]<1001)n.value=+q[1];'
    'function day(s){return(s.slice(5,7)==="12"?"December ":"January ")+(+s.slice(8))}'
    'function open(a){return a.filter(function(x){return x>=k}).sort()}'
    'function when(a,b){var o=b||open(a),y=o[0],z=o[o.length-1];return!o.length?"passed":y===z?day(z):day(y)+" to "+(y.slice(5,7)===z.slice(5,7)?+z.slice(8):day(z))}'
    'function m(x){return"$"+(Math.round(x*100)/100).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2}).replace(".00","")}'
    'function all(i){var a=[];R.forEach(function(r){a=a.concat(r[0][i])});return a}'
    'function by(a,u,s){var x=Date.parse(u[1]),z=a.slice().sort().pop(),e,off=function(){var q=new Date(x);return q.getUTCDay()%6===0||HOL.indexOf(q.toISOString().slice(0,10))>=0};'     # jan_by()
    'while(s>0||off()){x-=864e5;if(s>0&&(u[0]==="d"||!off()))s--}e=new Date(x).toISOString().slice(0,10);return e<z?e:z}'
    'function row(r){var u=r[3][p],w=D[p],a=r[0][p],x=a.slice().sort().pop(),o=open(a),l=day(x)+(o.length>1?" ("+day(o[0])+" if its review takes 7 business days)":""),b,z;if(x<k)return["passed","The last day to start for "+w+" has passed; ask "+r[4]+" whether it still works.",l];'     # jan_start(): the column, the verdict, the bank account's last day
    'if(!u.length)return["ask","Ask "+r[4]+" whether "+w+" works.",l];if(k<=(b=by(a,u,u[2]||u[3])))return[day(b),"By the times its pages give, it fits before "+w+".",l];b=by(a,u,u[3]);'
    'z=u[0]==="bd"?u[3]+" business days":u[3]%7?u[3]+" days":u[3]/7+(u[3]===7?" week":" weeks");'
    'return k<=b?[day(b),"It fits before "+w+" only if it takes no more than "+z+".",l]:["ask","Even "+z+" is longer than the time left; ask "+r[4]+" whether "+w+" works.",l]}'
    'var p=R.filter(function(r){return open(r[0][0]).length}).length>=3?0:1,h=history.state;f.hidden=false;try{u=sessionStorage.getItem("payday")}catch(e){}if(T){if(u==="0"||u==="1")p=+u;if(h&&(h.jb===0||h.jb===1))p=h.jb}'     # 3: JAN_BOX_OPEN
    'function draw(){var v=n.value.trim(),c=+v,ok=/^\\d+$/.test(v)&&c>0&&c<1001,x=R.map(function(r){return r[1]+r[2]*c}),lo=Math.min.apply(null,x),hi=Math.max.apply(null,x);'
    'g("jb-h").textContent=ok?(c===1?"1 person":c.toLocaleString("en-US")+" people"):"1 to 1,000 people";g("jb-p").textContent=D[p];'
    'if(T){[].forEach.call(f.querySelectorAll("button"),function(b){b.setAttribute("aria-pressed",+b.value===p?"true":"false")});'
    'Q.forEach(function(tr,i){var z=row(R[i]),e=tr.nextElementSibling,a=tr.cells[2].firstChild;tr.cells[1].textContent=z[0];e.querySelector("b").textContent=z[1];e.querySelector("span").textContent=z[2];a.textContent=ok?m(x[i]):"\\u2013";a.setAttribute("href",P[i].replace(/(#.*)?$/,ok&&c!==5?"?people="+c+"$1":"$1"))});if(Y){Y.lastChild.textContent=ok?g("jb-h").textContent:"your people";Y.setAttribute("href",ok&&c!==5?yh.replace("#","?people="+c+"#"):yh)}}'
    'else{g("jb-w").textContent=when(all(p));g("jb-m").textContent=ok?m(lo)+" to "+m(hi):"\\u2013";go.setAttribute("href",ok&&c!==5?to.replace("#","?people="+c+"#"):to)}}'
    'function used(){clearTimeout(tm);tm=setTimeout(function(){if(!sent&&typeof window.gtag==="function"){sent=true;window.gtag("event","january_used",{people:+n.value,first_payday:D[p]})}},1500)}'
    'n.addEventListener("input",function(){draw();used()});'
    'if(T)f.addEventListener("click",function(e){if(e.target.tagName==="BUTTON"){p=+e.target.value;history.replaceState({jb:p},"");try{sessionStorage.setItem("payday",p)}catch(x){}draw();used()}});'
    'addEventListener("pageshow",draw);draw()})();')     # after Back the browser fills the number in again, later than this script runs: a reader saw 9 in the box over prices for 5 (2026-12-22)


# The checklist to take away (owner, 2026-12-23): all three visitors Bing sent in two days landed on /payroll-year-end-checklist/, and people type
# "payroll year end checklist template" and "payroll checklist pdf / excel". <!--checklist-print--> stands right under the heading of a table; the script
# puts two buttons there, prints the heading and the table with boxes to tick (and the reader's own payroll company, if one is picked above) and copies
# the table for Excel or Word. No script, no buttons. The words below hold no fact and no day.
CHECKLIST_PRINT = (
    '<p class="pc-b" id="yc-k"></p>\n'
    '<style>.yc-n{display:none}@media print{.ycp body *:not(:has(.yc)):not(.yc):not(.yc *){display:none!important}.ycp .yc-n{display:block!important;font:12px/1.45 var(--sans);margin:0 0 8px}.ycp .yc-n p{margin:0 0 6px}.ycp h2.yc{margin:0 0 10px;padding:0;border:0;font-size:22px}.ycp h2.yc~h2.yc{margin:10px 0 6px;font-size:16px}.ycp ul.yc{font:11px/1.4 var(--sans);margin:0}.ycp ul.yc li{margin:0 0 3px;font-size:11px}.ycp .yc.tw{font-size:12px;margin:0 0 10px}.ycp .yc.tw :is(th,td){padding:4px 8px 4px 0;font-size:11.5px}'
    '.ycp .yc th[scope=row]::before,.ycp .yc-n b::before{content:"\\2610\\00a0\\00a0"}.ycp .yc tr{break-inside:avoid}}</style>\n'
    '<script>(function(){var d=document,k=d.getElementById("yc-k"),s=d.createElement("span");if(!k)return;'
    'function tell(e){if(typeof window.gtag==="function")window.gtag("event",e,{page_path:location.pathname,transport_type:"beacon"})}'
    'function table(){var e=k;while(e&&!e.classList.contains("tw"))e=e.nextElementSibling;return e}'
    'function button(t,f){var x=d.createElement("button");x.type="button";x.className="btn btn--sec";x.textContent=t;x.addEventListener("click",f);k.appendChild(x);k.appendChild(d.createTextNode(" "))}'
    'function note(i,w,html){var n=d.getElementById(i);if(!n){n=d.createElement("div");n.id=i;n.className="yc yc-n";w.parentNode.insertBefore(n,i==="yc-n"?w:w.nextSibling)}n.innerHTML=html}'
    'button("Print the checklist",function(){var c=d.documentElement.classList,p=d.getElementById("ld-s"),w=table(),own="",e=d.createElement("i");'
    'function safe(x){e.textContent=x;return e.innerHTML}'
    'if(p&&p.value)[].forEach.call(d.querySelectorAll("#my-last-day li"),function(x){var t=x.textContent.replace(/\\s+/g," ").trim(),m=/^((?:Last day to run|Adding or correcting)[^:]*):(.*)$/.exec(t);'
    'if(m)own+="<p><b>"+safe(p.options[p.selectedIndex].textContent+": "+m[1].charAt(0).toLowerCase()+m[1].slice(1))+":</b> "+safe(m[2])+"</p>"});'
    'note("yc-n",w,own||"<p><b>Last day to send the last payroll of the year to our payroll company:</b> ____________________</p>");'
    'note("yc-m",w,"<p>Sources and the day each was read: "+safe(location.host+location.pathname)+"</p>");'
    'var q=d.getElementById("what-changes-for-2027"),u=q;while(u&&u.tagName!=="UL")u=u.nextElementSibling;'
    '[k.previousElementSibling,w,q,u].forEach(function(x){x&&x.classList.add("yc")});'
    'c.add("ycp");' + print_end("ycp") + 'tell("checklist_printed");window.print()});'
    'button("Copy it for Excel or Word",function(){var r=d.createRange(),g=window.getSelection(),ok=false;r.selectNode(table().querySelector("table"));g.removeAllRanges();g.addRange(r);'
    'try{ok=d.execCommand("copy")}catch(e){}if(ok)g.removeAllRanges();s.textContent=ok?"Copied. Paste it into a sheet or a document.":"Your browser did not allow it: the table is selected now, copy it by hand.";if(ok)tell("checklist_copied")});'
    's.setAttribute("role","status");s.setAttribute("aria-live","polite");k.appendChild(s)})();</script>\n')


def copy_box(words, text, out):
    """The box with the button: what it says, the plain text it copies and the HTML it copies."""
    return ('<section class="cp" id="copy-table" aria-label="Copy this table">'
            f'<p><b>Passing this on to clients or readers?</b> {words} Free to use; please keep the source line.</p>'
            '<p class="cp-b"><button type="button" class="btn btn--sec" id="cp-b" hidden>Copy the table</button> <span id="cp-s" role="status" aria-live="polite"></span></p>'
            f'<details id="cp-d"><summary>See what you paste</summary><div class="cp-t" id="cp-t" data-text="{html.escape(text)}">{out}</div></details>'
            '<style>@media(max-width:600px){.cp-t{padding:8px}.cp-t table{min-width:0;width:100%;table-layout:fixed;overflow-wrap:anywhere}.cp-t :is(th,td){white-space:normal;padding:6px!important}}</style></section>\n'
            "<script>(function(){var d=document,b=d.getElementById('cp-b'),t=d.getElementById('cp-t'),s=d.getElementById('cp-s'),x=d.getElementById('cp-d');if(!b||!t)return;b.hidden=false;"
            "function done(ok){s.textContent=ok?'Copied. Paste it where you write.':'Your browser did not allow it: select the table below and copy it.';"
            "if(!ok)x.open=true;else if(typeof window.gtag==='function')window.gtag('event','table_copied',{page_path:location.pathname,transport_type:'beacon'})}"
            "function old(){x.open=true;var r=d.createRange(),g=window.getSelection(),ok=false;r.selectNodeContents(t);g.removeAllRanges();g.addRange(r);"
            "try{ok=d.execCommand('copy')}catch(e){}g.removeAllRanges();done(ok)}"
            "var e=t.closest('section').previousElementSibling;while(e&&e.tagName!=='H2')e=e.previousElementSibling;"
            "if(e&&!location.hash&&/[?&]utm_source=(letter|table)\\b/.test(location.search))e.scrollIntoView();"
            "b.addEventListener('click',function(){var c=navigator.clipboard;if(c&&c.write&&window.ClipboardItem){c.write([new ClipboardItem({"
            "'text/html':new Blob([t.innerHTML],{type:'text/html'}),'text/plain':new Blob([t.getAttribute('data-text')],{type:'text/plain'})})]).then(function(){done(true)},old)}else old()})})();</script>\n")


def paste_days_box(body, url):
    """<!--paste-days--> below a <!--lastdays--> table and its note (owner, 2026-12-22): the same button, copying that table as it stands, with
    each row's own source pages. Letters to news desks say "run the table as it is"; this is how."""
    lines = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in
             re.search(r"((?:^\|.*\n)+)\n*<!--lastdays-->", body, re.M).group(1).strip().splitlines()]
    read = re.search(r"All pages in the table were read (\w+ \d+(?: (?:or|to) \d+)?, \d{4})", body).group(1)
    here = url + "?utm_source=table#last-day-2026-payroll"
    plain = lambda c: re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", c)
    links = lambda c: re.findall(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", c)
    iso = lambda m: str(_last_day(m))
    cell = "border:1px solid #bbb;padding:8px 10px;text-align:left;vertical-align:top"
    tr, tx = [], []
    for c in lines[2:]:
        name, src = plain(c[0]), links(c[-1])
        if not src or any(u in REF_URLS for _, u in src):
            raise SystemExit(f"copy button: {name} has no source page of its own, or a partner link")
        tr.append(f'<tr><th scope="row" style="{cell}">{name}</th>'
                  + "".join(f'<td style="{cell}">{_LASTDAY.sub(lambda m: f"<span data-d={chr(34)}{iso(m)}{chr(34)}>{m.group(0)}</span>", html.escape(plain(x), quote=False))}</td>' for x in c[1:-1])
                  + f'<td style="{cell}">' + ", ".join(f'<a href="{html.escape(u)}" rel="noopener">{html.escape(w, quote=False)}</a>' for w, u in src) + "</td></tr>")
        tx.append(f"{name}\n" + "\n".join(f"{h}: {_LASTDAY.sub(lambda m: m.group(0) + f'[[{iso(m)}]]', plain(x))}" for h, x in zip(lines[0][1:-1], c[1:-1]))
                  + "\nSource: " + ", ".join(u for _, u in src))
    title = "Last day to run a payroll with a 2026 payday, by payroll provider"
    note = (f"For employees paid by direct deposit on Thursday, December 31, 2026, unless the cell says otherwise. † Counted from the provider's own lead "
            f"time, with weekends and December 25 left out and December 24, a banking day, counted; the other days are printed on the provider's page. If an account shows an earlier day, that day "
            f"counts. Providers' pages read {read}.")
    small = "font-size:12px;color:#555"
    out = (f'<p style="margin:0 0 8px"><b>{title}</b></p><table style="border-collapse:collapse;font-size:14px;line-height:1.45"><thead><tr>'
           + "".join(f'<th scope="col" style="{cell}">{h}</th>' for h in lines[0]) + "</tr></thead><tbody>" + "".join(tr) + "</tbody></table>"
           f'<p style="margin:8px 0 0;{small}">{note} Source: <a href="{here}">Payroll Switch Guide</a>.</p>')
    text = title + "\n\n" + "\n\n".join(tx) + f"\n\n{note}\nSource: Payroll Switch Guide, {here}\n"
    return copy_box("Copy the table into an email, a newsletter or a web page. Each provider's own pages are linked in it.", text, out)


def md_copy(pg):
    url = SITE if pg["slug"] == "index" else f"{SITE}{pg['slug']}/"
    body = re.sub(r"<!--/?(?:button|checklist-print|records-request|notice-letter|planner|calc|switchbox|paste|paste-days|lastdays|january-box|january-line|my-bill|pay-calendar|from-box|notice-box|my-last-day|state-box)-->\n*", "", pg["body"].replace("<!--first-year-->", first_year_md() if "<!--first-year-->" in pg["body"] else ""))     # the planner's and calculator's markers are for the HTML only
    up = updated_day(pg, pg.get("modified"))
    out = f"# {pg['title']}\n\nSource: {url}\nChecked: {pg['checked']}\n" + (f"Updated: {up}\n" if up else "") + f"\n{abs_links(body)}\n"
    for c in (pg.get("cta"), pg.get("cta2")):
        if c and c["url"] not in REF_URLS:      # a referral button stays on the HTML page only (Boardroom 12-09)
            out += f"\n[{c['label']}]({c['url']}). {c['note']}\n"
    # Q2 owner 2026-12-15: when a sponsored referral button was added to the HTML page, tell markdown readers
    # that the HTML page carries it; the raw referral URL stays out of .md files (Boardroom 12-09).
    for c in (pg.get("cta"), pg.get("cta2")):
        if c and c.get("sponsored") and c["url"] in REF_URLS:
            pname = next((p["name"] for p in ALL_PROVIDERS if p["slug"] == c["key"]), c["key"].title())
            out += f"\nThe full HTML page at [{url}]({url}) has a disclosed {pname} referral link.\n"
    return md_strip_refs(out, url) + f"\n{ADVICE}\n"


# Boardroom audit 12-09: no raw referral URL in a Markdown copy or llms*.txt. Bots that read those files were following
# them (PartnerStack counted 28 clicks against 0 real presses in GA4). The HTML page keeps its disclosed links.
REF_URLS = {v["url"] for v in LINKS.values() if v.get("url")}
def md_strip_refs(text, page_url):
    text = re.sub(r'(?:<br>)?<a class="ref"[^>]*>.*?</a>(?: <span class="ref-note">.*?</span>)?', "", text)
    text = re.sub(r"(?m)^Referral link beside [^\n]*\n?", "", text)
    for u in sorted(REF_URLS, key=len, reverse=True):
        text = text.replace(u, page_url)
    return re.sub(r"\n{3,}", "\n\n", text)


ROBOTS_BOTS = ["*", "Googlebot", "bingbot", "GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot",
               "Claude-User", "PerplexityBot", "Perplexity-User", "Google-Extended", "Applebot", "Applebot-Extended",
               "CCBot", "meta-webindexer", "meta-externalfetcher", "Bravebot", "DuckAssistBot", "DuckDuckBot", "YouBot",
               "Amazonbot", "MistralAI-User", "cohere-ai"]
CSS_V = hashlib.md5((ROOT / "style.css").read_bytes()).hexdigest()[:8]
JS_V = hashlib.md5((ROOT / "planner.js").read_bytes()).hexdigest()[:8]
SB_V = hashlib.md5((ROOT / "switchbox.js").read_bytes()).hexdigest()[:8]


# G. Dates (audit item 4). The visible "Checked" date moves whenever a page is re-read. The machine dates (JSON-LD
# dateModified, sitemap lastmod) and the list of pages sent to IndexNow move only when the page's own words change:
# its text with the reading dates taken out is hashed and kept, with the time it last changed, in modified.json
# (committed with every publish, like published.json).
def content_hash(pg):
    # Boardroom 12-09: buttons (cta, cta2), inline referral links and the injected time clock block are template, not
    # the page's own words, so changing them no longer moves every page's lastmod.
    body = re.sub(r"(?s)\n*## Time clock hours into .*?(?=\n## |\Z)", "\n", pg["body"])
    body = re.sub(r'(?s)(?:<br>)?<a class="ref"[^>]*>.*?</a>(?: <span class="ref-note">.*?</span>)?', "", body)
    text = "\n".join([pg["title"], pg.get("seo_title", ""), pg["description"], body])
    days = {r["date_read"] for d in FACTS.values() for rs in d.values() for r in rs} | {pg["checked"]}
    days |= {r["date_read"] for rs in OFFICIAL.values() for r in rs}
    for d in sorted((x for x in days if re.fullmatch(r"\d{4}-\d\d-\d\d", x or "")), reverse=True):
        text = text.replace(long(d), "").replace(d, "")
    text = re.sub(r"\d+ readings so far", "", text)       # the price page's count of daily readings is a date in disguise
    return hashlib.md5(text.encode()).hexdigest()


def last_published(on_disk):
    """modified.json as the last publish left it: the copy in the last commit, so that building twice before a publish
    still reports every page changed since that publish. Without git here (a scratch copy), the copy on disk."""
    try:
        top = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=20)
        if top.returncode != 0 or Path(top.stdout.strip()).resolve() != ROOT.resolve():
            return dict(on_disk)
        out = subprocess.run(["git", "-C", str(ROOT), "show", "HEAD:modified.json"], capture_output=True, text=True, timeout=20)
        return json.loads(out.stdout) if out.returncode == 0 else {}
    except (OSError, ValueError, subprocess.SubprocessError):
        return dict(on_disk)


def write_feeds(pages, data):
    """Traffic plan item 7 (12-07): /feed.xml of price and offer changes (research/price-changes.csv), plus
    /data/prices-by-provider.json and /data/offers-today.json, every value copied from a provider row with its date and link."""
    from email.utils import format_datetime
    live = {p["slug"] for p in pages}
    names = {p["slug"]: p["name"] for p in ALL_PROVIDERS}

    def page_for(slug):
        cs = cost_slug(slug)
        return f"{SITE}{cs}/" if cs in live else f"{SITE}payroll-prices-today/"

    def src_of(slug):
        pg = (rows(slug, "pricing_page") or [None])[0]
        return pg["url"] if pg and pg["url"].startswith("http") else None

    log = change_log()
    items = []
    for r in log[:50]:
        when = datetime.combine(date.fromisoformat(r["date_observed"]), datetime.min.time(), ZoneInfo("America/Los_Angeles"))
        head = {"changed": f"{r['kind']} changed", "now shown": f"new {r['kind']} shown", "no longer shown": f"{r['kind']} no longer shown"}[r["change"]]
        desc = (f"Seen {long(r['date_observed'])}. Now: {sentence(r['new_value'] or 'no longer shown')}"
                + (f" Before (read {long(r['old_value_read'])}): {sentence(r['old_value'])}" if r["old_value"] else "") + f" Source: {r['source_url']}")
        guid = hashlib.sha1(f"{r['date_observed']}|{r['provider_slug']}|{r['kind']}|{r['new_value']}".encode()).hexdigest()[:16]
        link = page_for(r["provider_slug"])
        items.append(f"<item><title>{html.escape(r['provider'] + ': ' + head)}</title><link>{html.escape(link)}</link>"
                     f"<guid isPermaLink=\"false\">{guid}</guid><pubDate>{format_datetime(when)}</pubDate>"
                     f"<description>{html.escape(desc)}</description></item>")
    newest = log[0]["date_observed"] if log else date.today().isoformat()
    built = format_datetime(datetime.combine(date.fromisoformat(newest), datetime.min.time(), ZoneInfo("America/Los_Angeles")))
    (OUT / "feed.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>'
        f"<title>{html.escape(NAME)}: payroll price and offer changes</title><link>{SITE}payroll-price-changes/</link>"
        f'<atom:link href="{SITE}feed.xml" rel="self" type="application/rss+xml"/>'
        "<description>Each listed price or offer that changed on a US payroll provider's own page. Information, not advice.</description>"
        f"<language>en-us</language><lastBuildDate>{built}</lastBuildDate>" + "".join(items) + "</channel></rss>\n")

    def row(r):
        return {"value": r["value"], "date_read": r["date_read"], "source_url": r["url"]}
    prices, offers = [], []
    for p in PROVIDERS:
        s = p["slug"]
        plans = rows(s, "plan", True)
        entry = {"provider": p["name"], "page": page_for(s), "plans": [row(r) for r in plans],
                 "note": None if plans else (one_line(p, "pricing_note") or "No price was shown on the pages read."),
                 "pricing_page": src_of(s)}
        prices.append(entry)
        st = rows(s, "current_offer", True)
        if st:
            offers.append({"provider": p["name"], "page": page_for(s), "offers": [row(r) for r in st],
                           "terms": [row(r) for r in rows(s, "offer_terms", True)]})
    meta = {"source": f"{NAME} ({SITE})", "license": "CC-BY-4.0", "newest_reading": counts()["day"],
            "about": "Copied from each provider's own public page on the date shown. Information, not tax, legal or payroll advice."}
    (data / "prices-by-provider.json").write_text(json.dumps({**meta, "page": f"{SITE}payroll-prices-today/", "providers": prices}, ensure_ascii=False, indent=1) + "\n")
    (data / "offers-today.json").write_text(json.dumps({**meta, "page": f"{SITE}offers/", "providers": offers}, ensure_ascii=False, indent=1) + "\n")
    # Live Feed #2 (12-10): every price or offer change, newest first, before and after, with the provider's page
    cols = ["date_observed", "provider", "kind", "change", "old_value", "old_value_read", "new_value", "still_shown_on", "source_url"]
    with (data / "price-changes.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(log)
    (data / "price-changes.json").write_text(json.dumps({**meta, "page": f"{SITE}payroll-price-changes/",
        "newest_change": log[0]["date_observed"] if log else None, "count": len(log),
        "fields": {"date_observed": "the day the provider's page was read and showed the change",
                   "old_value": "what the page said before (null: not shown before)",
                   "old_value_read": "the day the old value was last read",
                   "new_value": "what the page said that day (null: no longer shown)",
                   "source_url": "the provider's own page that was read"},
        "changes": [{k: v for k, v in r.items() if k != "provider_slug"} for r in log]}, ensure_ascii=False, indent=1) + "\n")


EMBED_SLUG = "embed/payroll-cost-calculator"


def write_embed():
    """/embed/payroll-cost-calculator/ (2026-12-15, outside links): the calculator alone, for another site's iframe. The
    tool is cut from the built calculator page, so its plan lines are the same readings. noindex, canonical to the full
    page, in no sitemap or list; every link opens in a new tab; no partner link and no analytics inside."""
    src = (OUT / "payroll-cost-calculator" / "index.html")
    if not src.exists():
        return
    page = src.read_text()
    a = page.find('<div id="calc"')
    b = page.find("<script>window.CALC=", a)
    c = page.find("</script>", page.find("<script>", page.find("</script>", b) + 9)) + 9
    if a < 0 or b < 0 or c < 9:
        raise SystemExit("embed: the calculator tool was not found in /payroll-cost-calculator/")
    tool = page[a:c]
    full = f"{SITE}payroll-cost-calculator/"
    day = long(max(r["date_read"] for p in PROVIDERS for r, *_ in listed_rates(p["slug"])))
    d = OUT / EMBED_SLUG
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(
        f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8">\n<title>Payroll cost calculator</title>\n'
        f'<meta name="robots" content="noindex">\n<link rel="canonical" href="{full}">\n'
        f'<meta name="viewport" content="width=device-width, initial-scale=1">\n<base target="_blank">\n'
        f'<link rel="stylesheet" href="{BASE}style.css">\n<style>body{{margin:0;padding:12px}}#calc{{margin:0}}</style>\n'
        f'</head><body><main class="prose">{tool}\n'
        f'<p class="pl-note">Each provider\'s listed monthly base fee and per-person fee, read on its own pricing page '
        f'(newest reading {day}). <a href="{full}">Payroll cost calculator</a> by Payroll Switch Guide.</p>'
        f'</main></body></html>\n')


def main():
    pub_path, mod_path = ROOT / "published.json", ROOT / "modified.json"
    published = json.loads(pub_path.read_text()) if pub_path.exists() else {}
    try:
        seen = json.loads(mod_path.read_text()) if mod_path.exists() else {}
    except ValueError:
        seen = {}
    base = last_published(seen)
    pages = all_pages()
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    changed = []
    today = date.today().isoformat()
    now = datetime.now(TZ).isoformat(timespec="seconds")
    for pg in pages:
        slug = pg["slug"]
        published.setdefault(slug, today)
        d = OUT if slug == "index" else OUT / slug
        url = SITE if slug == "index" else f"{SITE}{slug}/"
        h = content_hash(pg)
        fresh = {x.strip() for x in os.environ.get("FRESH", "").split(",") if x.strip()}
        if os.environ.get("KEEP_LASTMOD") == "1" and slug in base and slug not in fresh:
            # template-only deploy (or a change in how the hash is made): keep the page's date, store the new hash.
            # FRESH=slug,slug names the pages whose own words did change in this deploy.
            seen[slug] = {"hash": h, "modified": base[slug]["modified"]}
        elif base.get(slug, {}).get("hash") == h:         # as published: keep the date it was published with
            seen[slug] = base[slug]
        else:
            changed.append(url)                         # its words differ from the last publish: IndexNow is told
            if seen.get(slug, {}).get("hash") != h:
                seen[slug] = {"hash": h, "modified": now}
        pg["modified"] = seen[slug]["modified"]
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(drop_referee(slug, page_html(pg, published[slug], pg["modified"])))
        (d / "index.md").write_text(md_copy(pg))
    # Folded pages (redirects.json: {"old-slug": "new-slug"}): the old address stays as a stub whose canonical is the new
    # page and that sends a reader there (no noindex: beside a canonical to another page it would be a second, different order). It is in no list, sitemap or llms.txt.
    rd = ROOT / "redirects.json"
    for old, new in (json.loads(rd.read_text()) if rd.exists() else {}).items():
        if old in {p["slug"] for p in pages} or new not in {p["slug"] for p in pages}:
            raise SystemExit(f"redirects.json: {old} -> {new}: the old page must be gone and the new one must exist")
        to = f"{SITE}{new}/"
        title = html.escape(next(p["title"] for p in pages if p["slug"] == new))
        (OUT / old).mkdir(parents=True, exist_ok=True)
        (OUT / old / "index.html").write_text(
            f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8">\n<title>Moved: {title}</title>\n'
            f'<link rel="canonical" href="{to}">\n'
            f'<meta http-equiv="refresh" content="0; url={to}">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'</head><body><p>This page is now part of <a href="{to}">{title}</a>.</p></body></html>\n')
    write_embed()
    pub_path.write_text(json.dumps(published, indent=1, sort_keys=True) + "\n")
    mod_path.write_text(json.dumps(seen, indent=1, sort_keys=True) + "\n")
    shutil.copy(ROOT / "style.css", OUT / "style.css")
    shutil.copy(ROOT / "planner.js", OUT / "planner.js")
    shutil.copy(ROOT / "switchbox.js", OUT / "switchbox.js")
    for name in (OG_IMAGE, LOGO, "favicon.ico"):  # D: the link-preview image, the square logo, and /favicon.ico
                                                  # (16/32/48 px from logo.png; crawlers ask for it, 12-07 it was a 404)
        shutil.copy(ROOT / name, OUT / name)
    shutil.copytree(ROOT / "fonts", OUT / "fonts")
    if (ROOT / "og").exists():
        shutil.copytree(ROOT / "og", OUT / "og")
    (OUT / "favicon.svg").write_text(FAVICON)
    (OUT / f"{KEY}.txt").write_text(KEY)
    (OUT / ".nojekyll").write_text("")
    if CFG.get("cname"):
        (OUT / "CNAME").write_text(CFG["cname"] + "\n")
    (OUT / "robots.txt").write_text("".join(f"User-agent: {b}\nAllow: /\n\n" for b in ROBOTS_BOTS) + f"Sitemap: {SITE}sitemap.xml\n")
    urls = [(SITE if p["slug"] == "index" else f"{SITE}{p['slug']}/", p["modified"]) for p in pages if not is_noindex(p)]     # G: lastmod follows the words
    (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                     + "".join(f"<url><loc>{u}</loc><lastmod>{d}</lastmod></url>\n" for u, d in urls) + "</urlset>\n")
    again = recheck_rows(pages)
    if again:
        (OUT / "sitemap-recheck.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                                 + "".join(f"<url><loc>{u}</loc><lastmod>{d}</lastmod></url>\n" for u, d in again) + "</urlset>\n")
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
    # the short file others can cite: what each provider states about switch time, setup cost, offers and prices
    with (data / "switch-times-offers-prices.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["provider", "fact", "value", "date_read", "source_url"])
        label = {"time_stated": "switch or setup time stated", "who_does_setup_and_cost": "who does the setup and its cost",
                 "current_offer": "offer for new or switching customers", "offer_terms": "offer terms",
                 "plan": "plan price", "limited_time_price": "limited-time price"}
        for p in PROVIDERS:
            for fld, lab in label.items():
                for r in rows(p["slug"], fld, True):
                    w.writerow([r["provider"], lab, r["value"], r["date_read"], r["url"]])
    with (data / "pricing-history.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, ["date", "provider", "kind", "value", "url"])
        w.writeheader()
        w.writerows(r for r in ({**h, "value": public_value(h["value"])} for h in price_history()) if r["value"])
    with (data / "official.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date_read", "agency", "question", "fact", "url"])
        for rs in OFFICIAL.values():
            for r in rs:
                if not silent(r["fact"]):
                    w.writerow([r["date_read"], r["agency"], r["question"], r["fact"], r["url"]])
    # 12-23: the table of state unemployment sites as a file, in the words of the page, without its links' markup
    plain = lambda s: re.sub(r"\[([^\]]*)\]\(([^)]*)\)", r"\1", s or "").replace("**", "").strip()
    with (data / "state-unemployment-sites.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["state", "status", "what_the_notice_says", "employers_deadlines", "agency", "source_url", "more_sources", "read_at_pacific_time"])
        for r in state_sites():
            w.writerow([r["state"], site_word(r), plain(r["says"]) or SITE_SAYS.get(r["status"], ""), plain(r.get("deadlines")), r["agency"], r["url"],
                        " ".join(dict.fromkeys(u for u in re.findall(r"https://[^\s|)]+", r["more"] + " " + r.get("deadlines", "")) if u != r["url"])), r["read_at"] if r["status"] != "unread" else ""])
    write_feeds(pages, data)
    # llms.txt
    c = counts()
    by = {}
    for p in pages:
        if not is_noindex(p):
            by.setdefault(p["type"], []).append(p)
    L = [f"# {NAME}", "", f"> {TAGLINE} Every provider fact is read from that provider's own public page and carries the date it was read and a link. "
         "Official facts come from IRS, SSA and state pages. Where a page is silent, the site says so. No rankings, no advice.", "",
         f"Newest reading: {c['day']}. Providers read: {c['names']}.",
         "Every page has a Markdown copy at its URL plus index.md. Facts may be quoted with credit: Source: " + f"{NAME} ({SITE})", "",
         "## Prices and offers, each with the day it was read", ""]
    def item(p):        # F: the list links the Markdown copy this file advertises (the HTML address is its Source: line)
        return f"- [{p['title']}]({SITE}{p['slug']}/index.md): {p['description']}"

    full = by.get("tracker", []) + by.get("offers", [])     # the order llms-full.txt follows
    for p in by.get("tracker", []) + by.get("offers", []):
        L.append(item(p))
    L += [f"- [All provider readings (CSV)]({SITE}data/provider-facts.csv): one row per fact, with the provider's page and the date read.",
          f"- [Price history (CSV)]({SITE}data/pricing-history.csv): each provider's published plan prices and offers, each with the day it was read.",
          f"- [Official facts (CSV)]({SITE}data/official.csv): what IRS, SSA and state pages say, with links.",
          f"- [State unemployment sites closed to employers (CSV)]({SITE}data/state-unemployment-sites.csv): all 51, December 2026; as a page: {SITE}{SITES_PAGE}/index.md",
          f"- [Switch times, offers and prices (CSV)]({SITE}data/switch-times-offers-prices.csv): each provider's stated switch or setup time, offer and price in one table, dated and linked.",
          f"- [Price changes (CSV)]({SITE}data/price-changes.csv): each listed price or offer that changed at a provider since December 2, 2026, with both days.",
          f"- [Price and offer changes (RSS)]({SITE}feed.xml): one item for each listed price or offer that changed, dated.",
          f"- [Prices by provider (JSON)]({SITE}data/prices-by-provider.json): each provider's published plan prices as its own page showed them, with the date read and the link.",
          f"- [Offers today (JSON)]({SITE}data/offers-today.json): each offer for new or switching customers a provider's own page stated, with terms, date read and link.",
          f"- [Price and offer change log (JSON)]({SITE}data/price-changes.json): each listed price or offer that changed, newest first, with date_observed, old_value, new_value and the provider's page.",
          "", "## Questions about switching payroll", ""]
    L += [item(p) for p in by.get("question", []) if not (p.get("pair") or p.get("vs") or p.get("cost") or p["slug"] in BASICS)]
    basics = [p for p in by.get("question", []) if p["slug"] in BASICS]
    if basics:          # L: the payroll-basics pages (IRS, SSA and other government pages) in their own group
        L += ["", f"## {BASICS_HEAD}", ""]
        L += [item(p) for p in basics]
    costs = [p for p in by.get("question", []) if p.get("cost")]
    if costs:           # J: one provider's price on its own page, in their own group
        L += ["", f"## {COST_HEAD}", ""]
        L += [item(p) for p in costs]
    L += ["", "## Switching to one provider", ""]
    L += [item(p) for p in by.get("provider", [])]
    twos = [p for p in by.get("question", []) if p.get("pair") or p.get("vs")]
    if twos:            # B: the switch-from-<a>-to-<b> and <a>-vs-<b> pages in their own group
        L += ["", f"## {PAIR_HEAD}", ""]
        L += [item(p) for p in twos]
    L += ["", "## About this site", ""]
    L += [item(p) for p in by.get("site", [])]
    full += [p for p in by.get("question", []) if not (p.get("pair") or p.get("vs") or p.get("cost"))] + costs + by.get("provider", []) + twos + by.get("site", [])
    home = [p for p in pages if p["slug"] == "index"]
    # M: llms-full.txt passed 2 MB (12-07) and AI fetchers cut long files, so the same pages are also written in parts
    # under llms/, one per group of llms.txt, each kept under PART_MAX bytes (a group too big for one file goes on in
    # <group>-2.txt, -3 ...). Every listed page is in exactly one part, in llms-full.txt's order; llms.txt and the top
    # of llms-full.txt list the parts. The parts are copies of the index.md pages, so they stay out of the sitemap.
    md = {p["slug"]: md_copy(p) for p in pages if not is_noindex(p)}
    plain = [p for p in by.get("question", []) if not (p.get("pair") or p.get("vs") or p.get("cost") or p["slug"] in BASICS)]
    groups = [("start", "The home page and about this site", home + by.get("site", [])),
              ("daily", "Prices and offers, each with the day it was read", by.get("tracker", []) + by.get("offers", [])),
              ("questions", "Questions about switching payroll", plain), ("basics", BASICS_HEAD, basics),
              ("costs", COST_HEAD, costs), ("providers", "Switching to one provider", by.get("provider", [])), ("pairs", PAIR_HEAD, twos)]
    (OUT / "llms").mkdir(exist_ok=True)
    parts = []                                          # (address, head, pages, bytes)
    for key, head, gp in groups:
        chunks = [[]]
        for p in gp:
            if chunks[-1] and len("\n---\n\n".join(md[q["slug"]] for q in chunks[-1] + [p]).encode()) > PART_MAX - 2000:
                chunks.append([])
            chunks[-1].append(p)
        chunks = [c for c in chunks if c]
        for i, c in enumerate(chunks, 1):
            name = f"llms/{key}.txt" if i == 1 else f"llms/{key}-{i}.txt"
            of = f" (part {i} of {len(chunks)})" if len(chunks) > 1 else ""
            text = (f"# {NAME}: {head}{of}\n\n{L[2]}\n\nThe full text of {len(c)} pages, one after another. "
                    f"Every page: {SITE}llms.txt\n\n" + "\n---\n\n".join(md[p["slug"]] for p in c))
            (OUT / name).write_text(text)
            parts.append((f"{SITE}{name}", head + of, c, len(text.encode())))
    top = "\n".join([f"This file is long. The same pages in parts of under {PART_MAX // 1000} KB each:", ""]
                    + [f"- {head}: {u}" for u, head, c, n in parts])
    whole = (L[0] + "\n\n" + L[2] + "\n\n" + top + "\n\n---\n\n"
             + "\n---\n\n".join(md[p["slug"]] for p in home + by.get("site", []) + [p for p in full if p not in by.get("site", [])]))
    (OUT / "llms-full.txt").write_text(whole)
    L[6:6] = [f"The full text of every page is also in {len(parts)} files of under {PART_MAX // 1000} KB each, listed under \"Full text in parts\" below."]
    L += ["", "## Full text in parts", ""]
    L += [f"- [{head}]({u}): the Markdown copy of {len(c)} page{'s' * (len(c) > 1)}, {n // 1000} KB." for u, head, c, n in parts]
    L += ["", "## Optional", "", f"- [Every page above in one file]({SITE}llms-full.txt): the Markdown copy of each page, one after another "
          f"({len(whole.encode()) / 1e6:.1f} MB; the parts above hold the same pages)."]
    # Boardroom 12-09: llms.txt was 45 KB, every page with its description. It is now a short map (<= 20 KB): five
    # pinned pages, the data files, about 55 core pages by title only, then the full-text parts. Every page is still in
    # llms-full.txt and the parts (check.py --built checks that).
    # 2026-12-21: the core list is alphabetical and cut off, so the W-2 pages and the calculator were never in the map; the
    # pages employers need first are pinned, the January answer comes before them, and side topics are left out.
    PIN = ["is-it-too-late-to-switch-payroll-before-january-1", "when-to-switch-payroll-to-start-january-1", "switch-planner",
           "payroll-cost-calculator", "payroll-prices-today", "who-files-w2s-if-i-switch-payroll", "when-are-w2s-due",
           "payroll-provider-cancellation-notice", "who-does-the-setup-when-switching-payroll-providers",
           "switch-payroll-providers-in-first-quarter", "offers", "payroll-price-changes", "payroll-switching-data",
           "when-are-payroll-tax-deposits-and-forms-due"]
    SIDE = {"buddy-punch-payroll-integrations", "difference-between-a-payroll-provider-a-peo-and-a-cpeo", "how-to-switch-peo-providers",
            "do-wage-bases-restart-when-i-join-or-leave-a-peo", "how-much-does-a-peo-cost", "is-there-free-payroll-software",
            "payroll-provider-programs-for-accountants-and-bookkeepers", "can-i-change-my-pay-schedule-when-i-switch-payroll-providers"}
    byslug = {p["slug"]: p for p in pages if not is_noindex(p)}
    def short(p):
        return f"- [{p['title']}]({SITE}{p['slug']}/index.md)"
    jan = []
    if date.today() < date(2027, 1, 8):     # the same facts, dates and sources as the page they link to; gone by itself on January 8
        late = f"{SITE}is-it-too-late-to-switch-payroll-before-january-1/index.md"
        jan = ["## Switching payroll for January 2027: the short answer", "",
               "- January 1, 2027 is a bank holiday, so direct deposit does not arrive that day. What counts is the first January payday. No IRS page this site has read sets a deadline to switch.",
               "- For a payday on Friday, January 8, 2027, the last day to send payroll, at the longest lead time each provider's own pages state (read December 21, 2026): "
               f"QuickBooks Payroll December 31; Gusto, OnPay, Patriot Software and Square Payroll January 4; SurePayroll January 6. The bank check has to start earlier: December 24 (OnPay), December 28 (Gusto, QuickBooks Payroll), December 29 (Square Payroll) or December 31 (SurePayroll). Patriot Software's direct deposit application has to be in by December 21 to 23. [Every date, with sources]({late})",
               "- Wages paid in 2026 go on 2026 Forms W-2, due February 1, 2027. The employer stays responsible for them, whoever runs payroll.", ""]
    S = L[:5] + [L[6], ""] + jan + ["## Start here", ""] + [short(byslug[x]) for x in PIN if x in byslug]
    # 2026-12-22: two tools a link can open already set, so an assistant can hand a reader their own numbers instead of a general page
    S += ["", "## Tools a link opens already set", "",
          f"- The month for N people at each provider that lists a price: {SITE}payroll-cost-calculator/?people=N",
          f"- A business's own 2027 payroll calendar (paydays on banking days, the day to send payroll): {SITE}when-are-payroll-tax-deposits-and-forms-due/?every=weekly&payday=2027-01-07&send=2 "
          "(every: " + ", ".join(PC_LINK.values()) + "; payday: any one payday; send: banking days ahead, 1 to 5)"]
    S += ["", "## Data files", ""] + [x for x in L if x.startswith("- [") and ("(CSV)" in x or "(JSON)" in x or "(RSS)" in x)]
    # AI desk 2026-12-10: prices at a glance so Claude finds dollar figures by name in the short map (claude-price-questions)
    _ph = ROOT / "research" / "pricing-history.csv"
    if _ph.exists():
        _latest_plan = {}
        with _ph.open(newline="") as _f:
            for _r in csv.DictReader(_f):
                _s = _r["provider"]
                if _r["kind"] == "plan" and "$" in _r["value"]:
                    if _s not in _latest_plan or _r["date"] > _latest_plan[_s]["date"]:
                        _latest_plan[_s] = _r
        _plines = []
        for _prov in PROVIDERS:
            _ps = _prov["slug"]
            _r = _latest_plan.get(_ps)
            _cost_slug = f"{_ps}-payroll-cost" if byslug.get(f"{_ps}-payroll-cost") else f"{_ps}-cost"
            if _r and byslug.get(_cost_slug):
                _v = _r["value"].split(";")[0].strip()
                if len(_v) > 110:
                    _v = _v[:110].rsplit(" ", 1)[0] + "..."
                _plines.append(f"- {_prov['name']}: {_v} (read {_r['date']}, {_r['url']}). [Full pricing]({SITE}{_cost_slug}/index.md)")
        # Roll by ADP: separate product not in PROVIDERS; pull the first roll_price row from FACTS
        _roll_rows = FACTS.get("adp", {}).get("roll_price", [])
        if _roll_rows and byslug.get("roll-by-adp-cost"):
            _rr = _roll_rows[0]
            _rv = _rr["value"].split(";")[0].strip()
            if len(_rv) > 110:
                _rv = _rv[:110].rsplit(" ", 1)[0] + "..."
            _plines.append(f"- Roll by ADP: {_rv} (read {_rr['date_read'][:10]}, {_rr['url']}). [Full pricing]({SITE}roll-by-adp-cost/index.md)")
        if _plines:
            S += ["", "## Prices at a glance (from each provider's own published page)", ""] + _plines
    core = [p for p in plain + costs + by.get("provider", []) if p["slug"] not in PIN and p["slug"] not in SIDE][:55 - len(PIN)]
    S += ["", "## Core pages", ""] + [short(p) for p in core]
    # AI desk 2026-12-10: in-order pair pages with descriptions so engines see the steps (rippling-pairs-rival)
    _pair_steps = [(p, howto_steps(p["body"])) for p in twos]
    _first = ["switch-from-paycom-to-justworks", "switch-from-adp-to-gusto", "switch-from-paychex-to-gusto", "switch-from-quickbooks-payroll-to-gusto"]     # asked by real searchers
    _ordered = sorted([p for p, (h, st) in _pair_steps if len(st) >= 2][:12], key=lambda p: p["slug"] not in _first)[:8]
    if _ordered:
        S += ["", "## In-order switching guides", ""] + [item(p) for p in _ordered]
    S += ["", "## Full text in parts", ""] + [f"- [{head}]({u})" for u, head, c, n in parts]
    S += ["", "## Optional", "", f"- [Every page in one file]({SITE}llms-full.txt)"]
    (OUT / "llms.txt").write_text("\n".join(S) + "\n")
    (OUT / "404.html").write_text(page_html({"slug": "404", "title": "That page is not here", "description": "Page not found.",
                                             "checked": today, "body": f"The address may have changed. [Go to the home page](/) for every provider and question page.",
                                             "cta": None, "crumb": "Not found", "type": "site", "notfound": True}, today))
    print(f"{len(pages)} pages built, {len(changed)} changed -> docs/")
    return pages


if __name__ == "__main__":
    main()
