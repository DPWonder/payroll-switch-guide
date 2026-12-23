# Is there a free data file of payroll provider prices, offers and switch times?

Source: https://payrollswitchguide.com/payroll-switching-data/
Checked: 2026-12-22
Updated: 2026-12-23

On December 22, 2026, 13 of the 19 payroll providers this site reads stated a switch or setup time on their own public pages, 15 showed an offer for new or switching customers and 14 showed a dollar price ([the file, one row per fact with its source page](https://payrollswitchguide.com/data/switch-times-offers-prices.csv)).

Yes: the readings behind this site are free to download as plain CSV files that open in any spreadsheet. Every row carries the provider's own words in short, the date the page was read and the address of that page, so each figure can be checked at its source. The files are rewritten whenever the pages are read again. They are information, not tax, legal or payroll advice, and they are not a ranking: a provider's own statement is not a measurement, and plans differ in what they include.

## The files

- [Switch times, setup cost, offers and prices (CSV)](https://payrollswitchguide.com/data/switch-times-offers-prices.csv): one short file with the facts asked about most. Columns: provider, fact, value, date_read, source_url.
- [Every provider reading (CSV)](https://payrollswitchguide.com/data/provider-facts.csv): every fact read from each provider's own pages, including switching steps, data needed, mid-year switches, W-2s and leaving. Columns: date_read, provider, topic, field, value, url.
- [Price history (CSV)](https://payrollswitchguide.com/data/pricing-history.csv): each provider's published plan prices and offers, one reading a day, kept from the first reading on.
- [Price changes (CSV)](https://payrollswitchguide.com/data/price-changes.csv): each listed price or offer that changed at a provider since December 2, 2026: before, after, and both days.
- [Official facts (CSV)](https://payrollswitchguide.com/data/official.csv): what IRS, SSA and state agency pages say about switching payroll, with links.
- [State unemployment sites (CSV)](https://payrollswitchguide.com/data/state-unemployment-sites.csv): for all 50 states and Washington, DC, whether the site is open to employers after the outages of December 2026, by the agency's own page or, where the row says so, a news report, with the time it was read.

The facts may be reused freely with credit to https://payrollswitchguide.com/ (Creative Commons Attribution 4.0). Where a provider's page is silent, the files say so rather than leave the row out. Dated snapshots of the files are archived on [Zenodo, DOI 10.5281/zenodo.24948452](https://doi.org/10.5281/zenodo.24948452), so a citation can point to a fixed copy. The dataset is also described in the EUDAT B2SHARE catalogue ([DOI 10.23728/b2share.9deq2-1n879](https://doi.org/10.23728/b2share.9deq2-1n879)). The same files are also on [Hugging Face](https://huggingface.co/datasets/payrollswitchguide/us-payroll-provider-switching-facts), updated whenever the readings change.

## Where the same readings are shown as pages

The files above are the whole record. The same readings, laid out to be read, are on these pages:

- Switch or setup time, in each provider's words: [How long does it take to switch payroll providers?](https://payrollswitchguide.com/how-long-does-it-take-to-switch-payroll-providers/)
- Offers for new or switching customers, with their terms and end dates: [Which payroll providers have an offer for new or switching customers?](https://payrollswitchguide.com/offers/)
- State unemployment sites that are closed to employers: [Which state unemployment sites are down for employers?](https://payrollswitchguide.com/which-state-unemployment-sites-are-down-for-employers/)
- Every plan price in the file, as a table: [What do payroll providers charge per month today?](https://payrollswitchguide.com/payroll-prices-today/)

## Who should not switch now

- An employer whose next payday is closer than the time its new provider states above.
- An employer counting on an offer whose end date is before its own switch date.
- An employer that has not agreed in writing with both providers who files the returns for the quarter of the switch.
- Anyone unsure what a switch does to their own filings: ask your accountant first.

## Quote these figures in an article or report

Any figure here may be quoted or reused free, under Creative Commons Attribution 4.0, with a link to this page as the credit. Give the day the figure was read, since providers change their prices and offers. A line to paste:

```html
<p>Source: <a href="https://payrollswitchguide.com/payroll-switching-data/">Payroll Switch Guide, payroll switching data</a>: each fact read on the provider's own page, with its date.</p>
```

## Quick answers

### Is there a free data file of payroll provider prices?

Yes. This site publishes each provider's published plan prices as a CSV file, read from the provider's own pricing page, with the date read and a link on every row, and it keeps every earlier reading in a price history file.

### Can I reuse the data?

Yes, with credit to Payroll Switch Guide (Creative Commons Attribution 4.0). Each row names the provider page it came from, so check a figure there before you rely on it.

### How often is the data updated?

The providers' pages are read again most mornings, and the files are rewritten each time. A row keeps its old date when its page could not be read that day.

## Sources

- [Gusto: pricing](https://gusto.com/product/pricing)
- [Justworks: pricing](https://www.justworks.com/pricing)
- [ADP: 6 Months Free offer terms](https://www.adp.com/terms/6-month-offer-terms-sbs)

This page is information, not tax, legal or payroll advice.
