#!/usr/bin/env python3
"""Adds each provider's newest readings of its published plan prices and offers to research/pricing-history.csv, each on
its own reading day, and names what MAY have changed at a provider for the owner to judge. A "reading" is a row in
research/providers/<slug>.csv with its date_read.

It never publishes a change itself (2026-12-21: until then it logged every new wording of ours as a change at the provider;
174 of the 177 published were none). A real change is one line in research/price-changes.csv, written after looking at the
provider's page the way a visitor sees it (owner/tools/visible_prices.py): another amount for the same plan, or another
amount, length or end date for the same offer. build.py checks every figure in that line against the two days' readings.
What may have changed is printed and kept in owner/possible-changes.txt."""
import csv
from pathlib import Path

import build

ROOT = Path(__file__).parent
HIST = ROOT / "research" / "pricing-history.csv"
MAYBE = ROOT / "owner" / "possible-changes.txt"
hist = build.price_history()
have = {(h["date"], h["provider"], h["kind"], h["value"]) for h in hist}
added, maybe = 0, []
show = lambda ms: ", ".join(sorted(m if isinstance(m, str) else f"{m[0]}/{m[1]}" for m in ms)) or "nothing"
for p in build.PROVIDERS:
    slug = p["slug"]
    now = [("plan", r) for r in build.rows(slug, "plan", True)] + [("offer", r) for r in build.rows(slug, "current_offer", True)]
    new = [(k, r) for k, r in now if (r["date_read"], slug, k, r["value"]) not in have]
    for k, url in dict.fromkeys((k, r["url"]) for k, r in new):
        day = max(r["date_read"] for kk, r in new if (kk, r["url"]) == (k, url))
        before = [h for h in hist if (h["provider"], h["kind"], h["url"]) == (slug, k, url) and h["date"] < day]
        if before:
            last = max(h["date"] for h in before)
            was = set().union(*(build._marks(h["value"]) for h in before if h["date"] == last))
            is_ = set().union(*(build._marks(r["value"]) for kk, r in now if (kk, r["url"]) == (k, url)))
            if was != is_:
                maybe.append(f"{slug} {k}: {last} -> {day}: no longer in our words: {show(was - is_)}; new in our words: {show(is_ - was)}  {url}")
        elif hist:
            maybe.append(f"{slug} {k}: first reading of this page on {day}: {url}")
    for k, r in new:
        hist.append({"date": r["date_read"], "provider": slug, "kind": k, "value": r["value"], "url": r["url"]})
        added += 1
if added:
    with HIST.open("w", newline="") as f:
        w = csv.DictWriter(f, ["date", "provider", "kind", "value", "url"])
        w.writeheader()
        w.writerows(hist)
    MAYBE.write_text("What may have changed at a provider since the reading before (our words differ; look at the page before you call it a change):\n"
                     + ("\n".join(maybe) or "nothing") + "\n")
print(f"price history: {added} rows added, {len(hist)} in all; {len(build.change_log())} real changes in the log; "
      f"{len(maybe) if added else 0} to look at (owner/possible-changes.txt)")
