# Payroll Switch Guide

Static site at https://dpwonder.github.io/payroll-switch-guide/ about one thing: moving a business's payroll from one provider to another.

Every fact about a provider is read from that provider's own public pages, dated, and linked. Where a page is silent the site says so. It does not rank providers and gives no tax, legal or payroll advice.

- Pages are built by `build.py` into `docs/` (served by GitHub Pages). Hand-written pages are in `content/`.
- `check.py` enforces the page rules before every publish: a dated, sourced first sentence; sources; three quick answers; no rankings or advice wording; no figure that is not in a reading; no undisclosed referral link.
- Public data, rebuilt with every reading:
  - [provider-facts.csv](https://dpwonder.github.io/payroll-switch-guide/data/provider-facts.csv): one row per fact, with the provider's page and the date read.
  - [pricing-history.csv](https://dpwonder.github.io/payroll-switch-guide/data/pricing-history.csv): published plan prices and offers, one reading per day.
  - [official.csv](https://dpwonder.github.io/payroll-switch-guide/data/official.csv): what IRS, SSA and state pages say, with links.
- [How we check facts](https://dpwonder.github.io/payroll-switch-guide/how-we-check-facts/) · [How this site earns](https://dpwonder.github.io/payroll-switch-guide/disclosure/)

Found something that does not match a provider's page? Open an issue with the page address.

The site is independent and is not affiliated with any payroll provider. Provider names are trademarks of their owners.
