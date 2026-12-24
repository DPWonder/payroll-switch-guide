# How we check facts

Source: https://payrollswitchguide.com/how-we-check-facts/
Checked: 2026-12-22
Updated: 2026-12-24

Every fact about a payroll provider on this site was read from that provider's own public pages, on the date shown beside it, and links to the page it came from. Nothing comes from memory, from review sites, from blogs or from what a salesperson said.

## The method

1. **One reading per provider.** For each provider the site reads its public pages about switching to it, its pricing page, any offer for new customers, and its help center articles on prior payroll history, mid-year switches and year-end forms.
2. **One row per fact.** Each fact is written to a file as one row: the date read, the provider, the fact in plain words with the provider's own figures, the part of the page it sits in, and the page's address. The rows are public: [all provider readings (CSV)](https://payrollswitchguide.com/data/provider-facts.csv).
3. **Silence is recorded as silence.** When a provider's pages do not say something (for example, a cutoff date for a January 1 start), the row says "not stated" and the page says the provider's pages did not state it. When a page will not load for a plain reader, the row says "could not be read". Neither is filled in with a guess.
4. **Figures are confirmed in the page's own text.** A price, a number of days or a date goes on the site only when it was seen in the text of the provider's page itself.
5. **Official facts come from official pages.** What the IRS, the Social Security Administration and state agencies say about deposits, Forms 941 and W-2, and who stays responsible is read from their own pages and linked: [official facts (CSV)](https://payrollswitchguide.com/data/official.csv).
6. **Read again, and dated.** Prices and offers were read again every few days until December 24, 2026, the way a visitor sees the page; the regular readings are paused since that day. Each line shows the day it was last read. Every reading is kept in the [price history (CSV)](https://payrollswitchguide.com/data/pricing-history.csv); a listed price or an offer that really changed is on [What changed in payroll prices and offers?](https://payrollswitchguide.com/payroll-price-changes/)

## Who does the reading

AI tools do most of the work on this site: they read the providers' pages, write the text, and read prices and offers again every few days until December 24, 2026, which a small publisher could not do by hand for 19 providers. They can make mistakes. That is why every fact carries the page it came from and the day it was read: you can check it yourself.

## The limits

- A provider's public page is not its contract. Your own order form, price quote and service agreement control. Ask the provider to confirm dates and fees in writing.
- A page can change an hour after it was read. Each fact shows its date; open the source before you act.
- Providers that publish no price are listed as publishing no price. This site does not estimate one.
- This site does not rank providers and does not say which one to choose.

## Mistakes

If something here does not match the provider's page, [tell us](https://github.com/DPWonder/payroll-switch-guide/issues) with the page address. It is checked against the source and corrected, and the correction is dated.

This site is information, not tax, legal or payroll advice. Ask your accountant about your own case.

This page is information, not tax, legal or payroll advice.
