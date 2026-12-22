#!/usr/bin/env python3
"""The picture a link preview shows (1200x630), one per page listed in cards.json, drawn from the stylesheet's own values.

    .venv/bin/python cards.py            draw the pictures that are missing, for today's cards
    .venv/bin/python cards.py --list     say which card each page has today, and whether its words still stand on the page

Every page used to show the same picture, with only the name of the site on it. A card is used by build.py only while
every string in its "must" list stands on the built page and today is inside its from/until days; otherwise that page
falls back to og.png and its own title. "title" is the headline of the link card (og:title); the page keeps its <title>
and h1. The file name carries the picture's own words, so a changed picture always has a new address."""
import base64, datetime, hashlib, html, json, os, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent
CARDS, DIR = ROOT / "cards.json", "og"
SHELL = os.path.expanduser("~/Library/Caches/ms-playwright/chromium_headless_shell-1234/chrome-headless-shell-mac-arm64/chrome-headless-shell")
CSS = """
@font-face{font-family:S;src:url(data:font/woff2;base64,%FONT%) format("woff2");font-weight:200 900}
*{box-sizing:border-box;margin:0}
body{width:1200px;height:630px;background:#fbf9f2;color:#141412;font-family:S,Georgia,serif;overflow:hidden;-webkit-font-smoothing:antialiased}
.band{height:62px;background:#141412;color:#fbf9f2;font:700 27px/62px "Helvetica Neue",Helvetica,Arial,sans-serif;letter-spacing:.075em;text-transform:uppercase;padding:0 60px;display:flex;justify-content:space-between}
.in{height:568px;padding:34px 60px 32px;display:flex;flex-direction:column}
h1{font-size:76px;line-height:1.02;font-weight:650;letter-spacing:-.022em;text-wrap:balance}
.rows{margin-top:auto;border-bottom:2px solid #141412}
.r{display:flex;justify-content:space-between;align-items:baseline;gap:28px;border-top:2px solid #141412;padding:11px 0 13px;white-space:nowrap}
.r b{font:700 44px/1.2 "Helvetica Neue",Helvetica,Arial,sans-serif;letter-spacing:-.01em}
.r span{font-size:54px;line-height:1.1;font-weight:600;color:#0b6b4f;letter-spacing:-.015em}
.big{margin-top:auto;font-size:142px;line-height:1;font-weight:650;letter-spacing:-.035em;color:#0b6b4f;white-space:nowrap}
.line{margin-top:20px;font:500 41px/1.25 "Helvetica Neue",Helvetica,Arial,sans-serif;color:#3b3a36;text-wrap:balance}
.foot{margin-top:20px;font:500 37px/1.2 "Helvetica Neue",Helvetica,Arial,sans-serif;color:#3b3a36;display:flex;align-items:center;gap:18px;white-space:nowrap}
.foot i{width:20px;height:20px;background:#0b6b4f;flex:none}
"""


# figures a page writes as a word ("one to three weeks"), so the check does not look for the digit
WORDS_FOR = {"switch-to-rippling-before-january-1": ("1", "3"), "offers": ("6", "9"),
             "who-files-w2s-if-i-switch-payroll": ("2",), "what-happens-to-payroll-records-when-i-leave-quickbooks-payroll": ("1",)}


def norm(s):
    """Page text and card words, made comparable: no tags, no spaces, no counting daggers."""
    return re.sub(r"[\s\u2020*]+", "", html.unescape(re.sub(r"<[^>]+>", " ", s))).replace("\u2019", "'").lower()


def cards():
    return json.loads(CARDS.read_text()) if CARDS.exists() else []


def month(day):
    return day.strftime("%B %Y")


def file_of(card, day):
    words = json.dumps([card.get(k) for k in ("slug", "head", "rows", "big", "line", "foot")] + [month(day), CSS], ensure_ascii=False)
    return f"{DIR}/{card['slug']}-{hashlib.sha256(words.encode()).hexdigest()[:8]}.png"


def alt_of(card):
    head = card["head"].replace("\u00a0", " ") + (" " if card["head"].endswith("?") else ": ")
    if card.get("rows"):
        return head + "; ".join(f"{a}, {b}" for a, b in card["rows"]) + "."
    return f"{head}{card['big']} {card.get('line', '')}".strip()


def card_for(slug, body, day):
    """(file, words, headline) of the card this page shows on this day, or None: no card, not its days, words gone from the page, or not drawn."""
    text = None
    for c in cards():
        if c["slug"] != slug or not c.get("from", "") <= day.isoformat() <= c.get("until", "9999"):
            continue
        text = norm(body) if text is None else text
        gone = [m for m in c["must"] if norm(m) not in text]
        if gone:
            print(f"cards: {slug}: general picture, these words are no longer on the page: {gone[0][:90]}")
            continue
        if not (ROOT / file_of(c, day)).exists():
            print(f"cards: {slug}: general picture, {file_of(c, day)} is not drawn (run cards.py)")
            continue
        return file_of(c, day), alt_of(c), c.get("title")
    return None


def page(card, day):
    def e(s):
        return html.escape(s.replace("'", "\u2019"))
    font = base64.b64encode((ROOT / "fonts/source-serif-4-latin-wght-normal.woff2").read_bytes()).decode()
    if card.get("rows"):
        mid = '<div class="rows">' + "".join(f'<div class="r"><b>{e(a)}</b><span>{e(b)}</span></div>' for a, b in card["rows"]) + "</div>"
    else:
        mid = f'<div class="big">{e(card["big"])}</div><div class="line">{e(card.get("line", ""))}</div>'
    foot = f'<div class="foot"><i></i>{e(card["foot"])}</div>' if card.get("foot") else ""
    return (f'<!doctype html><meta charset="utf-8"><style>{CSS.replace("%FONT%", font)}</style>'
            f'<div class="band"><span>payrollswitchguide.com</span><span>{month(day)}</span></div>'
            f'<div class="in"><h1>{e(card["head"])}</h1>{mid}{foot}</div>')


FITS = """() => { const bad=[]; const w=document.querySelector('.in').getBoundingClientRect();
  for (const s of ['h1','.big','.line','.foot','.r']) for (const x of document.querySelectorAll(s)) {
    const r=x.getBoundingClientRect(); if (x.scrollWidth>x.clientWidth+1||r.right>1141||r.bottom>612) bad.push(s+' '+Math.round(r.right)+'/'+Math.round(r.bottom)+' '+x.scrollWidth+'>'+x.clientWidth) }
  const kids=[...document.querySelector('.in').children]; for (let i=1;i<kids.length;i++) { const a=kids[i-1].getBoundingClientRect(), b=kids[i].getBoundingClientRect(); if (b.top<a.bottom+8) bad.push('too close '+i) }
  return bad }"""


def main(day):
    (ROOT / DIR).mkdir(exist_ok=True)
    todo = [c for c in cards() if c.get("until", "9999") >= day.isoformat() and not (ROOT / file_of(c, day)).exists()]
    if not todo:
        print("cards: all drawn")
        return 0
    from playwright.sync_api import sync_playwright
    bad = 0
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=SHELL if os.path.exists(SHELL) else None)
        pg = b.new_page(viewport={"width": 1200, "height": 630})
        for c in todo:
            pg.set_content(page(c, day))
            pg.evaluate("() => document.fonts.ready.then(() => 1)")
            pg.evaluate("() => { const x=document.querySelector('.big'); if(x) for(let n=142;n>96&&x.scrollWidth>x.clientWidth;n-=2) x.style.fontSize=n+'px' }")
            faults = pg.evaluate(FITS)
            if faults:
                bad += 1
                print(f"cards: {c['slug']}: does not fit, not drawn: {faults}")
                continue
            pg.screenshot(path=str(ROOT / file_of(c, day)))
        b.close()
    print(f"cards: {len(todo) - bad} drawn, {bad} do not fit")
    return 1 if bad else 0


if __name__ == "__main__":
    today = datetime.date.fromisoformat(os.environ["BUILD_TODAY"]) if os.environ.get("BUILD_TODAY") else datetime.date.today()
    if "--list" in sys.argv:
        for slug in dict.fromkeys(c["slug"] for c in cards()):
            f = ROOT / "docs" / slug / "index.html"
            print(slug, "->", (card_for(slug, f.read_text(), today) or ("og.png",))[0] if f.exists() else "no such page")
        sys.exit(0)
    sys.exit(main(today))
