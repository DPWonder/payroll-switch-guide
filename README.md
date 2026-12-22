# Payroll Switch Guide

Static site at https://payrollswitchguide.com/ about one thing: moving a business's payroll from one provider to another.

Every fact about a provider is read from that provider's own public pages, dated, and linked. Where a page is silent the site says so. It does not rank providers and gives no tax, legal or payroll advice.

- Pages are built by `build.py` into `docs/` (served by GitHub Pages). Hand-written pages are in `content/`.
- `check.py` enforces the page rules before every publish: a dated, sourced first sentence; sources; three quick answers; no rankings or advice wording; no figure that is not in a reading; no undisclosed referral link.
- Public data, rebuilt with every reading:
  - [provider-facts.csv](https://payrollswitchguide.com/data/provider-facts.csv): one row per fact, with the provider's page and the date read.
  - [pricing-history.csv](https://payrollswitchguide.com/data/pricing-history.csv): published plan prices and offers, each with the day it was read.
  - [official.csv](https://payrollswitchguide.com/data/official.csv): what IRS, SSA and state pages say, with links.
  - [switch-times-offers-prices.csv](https://payrollswitchguide.com/data/switch-times-offers-prices.csv): each provider's stated switch time, offer and price in one table.
  - [price-changes.csv](https://payrollswitchguide.com/data/price-changes.csv): each listed price or offer that changed at a provider since December 2, 2026.
  - Licence: Creative Commons Attribution 4.0 (CC BY 4.0). Credit "Payroll Switch Guide (https://payrollswitchguide.com/)". Described on [the data page](https://payrollswitchguide.com/payroll-switching-data/); dated snapshots are archived on [Zenodo](https://doi.org/10.5281/zenodo.24948452) (DOI 10.5281/zenodo.24948452), the dataset is described on [EUDAT B2SHARE](https://doi.org/10.23728/b2share.9deq2-1n879) (DOI 10.23728/b2share.9deq2-1n879), and copies are on [Kaggle](https://www.kaggle.com/datasets/payrollswitchguide/us-payroll-provider-switching-facts-and-prices) and [Hugging Face](https://huggingface.co/datasets/payrollswitchguide/us-payroll-provider-switching-facts).
- Pages read most for prices and offers, each line with the day it was read:
  - [Small business payroll software pricing per month, by provider](https://payrollswitchguide.com/payroll-prices-today/): base fee and per-employee price for Gusto, ADP, Paychex, QuickBooks Payroll, OnPay and others, as each shows it.
  - [Payroll switching offers this month](https://payrollswitchguide.com/offers/): each provider's current offer for new or switching customers, with its end date.
  - Per provider: [Gusto](https://payrollswitchguide.com/gusto-payroll-cost/), [ADP](https://payrollswitchguide.com/adp-payroll-cost/), [QuickBooks Payroll](https://payrollswitchguide.com/quickbooks-payroll-cost/), [Rippling](https://payrollswitchguide.com/rippling-payroll-cost/), [Paychex](https://payrollswitchguide.com/paychex-payroll-cost/).
- [How we check facts](https://payrollswitchguide.com/how-we-check-facts/) · [How this site earns](https://payrollswitchguide.com/disclosure/)

## How much does payroll software cost per month?

Prices are read from each provider's own published page; each reading carries a date and a source link.

- **Gusto** (Simple plan, one state): $49/month base + $7/month per employee. [Full Gusto pricing](https://payrollswitchguide.com/gusto-payroll-cost/), read December 11, 2026.
- **ADP RUN** (1–49 employees): no dollar price shown on its plan cards; each has a "Get Pricing" button. Roll by ADP (ADP's separate app): $59/month + $7/employee. [Full ADP pricing](https://payrollswitchguide.com/adp-payroll-cost/), read December 9, 2026.
- **QuickBooks Payroll** (Workforce Payroll): $50/month + $7/month per employee. [Full QuickBooks Payroll pricing](https://payrollswitchguide.com/quickbooks-payroll-cost/), read December 9, 2026.
- **Rippling**: starting at $8/employee/month + $40/month base fee. [Full Rippling pricing](https://payrollswitchguide.com/rippling-payroll-cost/), read December 9, 2026.
- **Paychex**: no dollar price on plan cards; quote required. [Full Paychex pricing](https://payrollswitchguide.com/paychex-payroll-cost/), read December 9, 2026.

All 18 providers in one table: [Small business payroll software pricing per month](https://payrollswitchguide.com/payroll-prices-today/).

## Switching to Rippling from another provider

In-order steps written from both providers' own public pages:

- [Switching from ADP to Rippling](https://payrollswitchguide.com/switch-from-adp-to-rippling/): steps from ADP's RUN terms and Rippling's setup and pricing pages.
- [Switching from Gusto to Rippling](https://payrollswitchguide.com/switch-from-gusto-to-rippling/): Rippling imports historical data, configures payroll and benefits, connects integrations, and runs a parallel payroll before go-live.
- [Switching from Paychex to Rippling](https://payrollswitchguide.com/switch-from-paychex-to-rippling/): Rippling extracts and imports the old provider's data; a switch can start any day of the year.
- [Switching from QuickBooks Payroll to Rippling](https://payrollswitchguide.com/switch-from-quickbooks-payroll-to-rippling/): steps from QuickBooks' own cancellation guide and Rippling's migration and pricing pages.

Found something that does not match a provider's page? Open an issue with the page address.

The site is independent and is not affiliated with any payroll provider. Provider names are trademarks of their owners.
