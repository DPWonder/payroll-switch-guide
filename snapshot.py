#!/usr/bin/env python3
"""Appends today's reading of every provider's published plan prices and offers to research/pricing-history.csv,
once per reading day per provider, and logs what changed since the reading before in research/price-changes.csv.
A "reading" is the date_read on the provider's rows in research/providers/<slug>.csv."""
import csv
from pathlib import Path

import build

ROOT = Path(__file__).parent
HIST = ROOT / "research" / "pricing-history.csv"
CHG = ROOT / "research" / "price-changes.csv"
hist = list(csv.DictReader(HIST.open(newline=""))) if HIST.exists() else []
changes = list(csv.DictReader(CHG.open(newline=""))) if CHG.exists() else []
added = 0
for p in build.PROVIDERS:
    slug = p["slug"]
    now = [("plan", r["value"], r["url"], r["date_read"]) for r in build.rows(slug, "plan", True)]
    now += [("offer", r["value"], r["url"], r["date_read"]) for r in build.rows(slug, "current_offer", True)]
    if not now:
        continue
    day = max(d for *_, d in now)
    if any(h["provider"] == slug and h["date"] == day for h in hist):
        continue
    before_days = sorted({h["date"] for h in hist if h["provider"] == slug})
    before = {(h["kind"], h["value"]) for h in hist if h["provider"] == slug and h["date"] == before_days[-1]} if before_days else None
    today = {(k, v) for k, v, _, _ in now}
    if before is not None and before != today:
        for k, v in sorted(before - today):
            changes.append({"date": day, "provider": slug, "change": f"no longer shown ({k}): {v}"})
        for k, v in sorted(today - before):
            changes.append({"date": day, "provider": slug, "change": f"now shown ({k}): {v}"})
    for k, v, u, d in now:
        hist.append({"date": day, "provider": slug, "kind": k, "value": v, "url": u})
        added += 1
with HIST.open("w", newline="") as f:
    w = csv.DictWriter(f, ["date", "provider", "kind", "value", "url"])
    w.writeheader()
    w.writerows(hist)
with CHG.open("w", newline="") as f:
    w = csv.DictWriter(f, ["date", "provider", "change"])
    w.writeheader()
    w.writerows(changes)
print(f"price history: {added} rows added, {len(hist)} in all, {len(changes)} changes logged")
