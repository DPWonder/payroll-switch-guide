---
title: What changed in payroll prices and offers?
seo_title: What changed in payroll prices and offers in {{n:month}}?
slug: payroll-price-changes
type: tracker
feed: changes
dated: reading
checked: 2026-12-10
description: Every change in the plan prices and offers {{n:n}} US payroll providers publish, newest first: the day read, the words before and after, and the source.
---
On {{n:day}}, this site read the pricing and offer pages of {{n:n}} US payroll providers. Each time a page said something different from the reading before, the change is logged below, newest first, with the day it was read, the words before and after, and a link to the provider's page ([every daily reading, with its page]({{site}}data/pricing-history.csv)). The newest change in the log:

{{changes:1}}

A change here means the provider's public page said something different from the reading before; it does not mean the price you are quoted will match. It is information, not tax, legal or payroll advice; ask your accountant about your own case. The same log is a [JSON file]({{site}}data/price-changes.json) and a [CSV file]({{site}}data/price-changes.csv), and every daily reading is in the [price history (CSV)]({{site}}data/pricing-history.csv).

## Every price and offer change, newest first

Each line is what the provider's own page showed on the reading before ("Before") and on the date read ("After"), in the provider's own terms; the pages are read each morning. "Not shown" means the page did not show it on that reading. The provider's name opens this site's page on switching to that provider; "price page" opens its plans and prices.

{{changelog:100}}

## Offers with an end date coming up

In alphabetical order; this is a list, not a ranking. Each offer has conditions, and the terms are the provider's.

### ADP

{{pfacts:adp,current_offer}}

{{pfacts:adp,offer_terms}}

### Gusto

{{pfacts:gusto,current_offer}}

{{pfacts:gusto,offer_terms}}

### Paylocity

{{pfacts:paylocity,current_offer}}

{{pfacts:paylocity,offer_terms}}

### QuickBooks Payroll

{{pfacts:quickbooks-payroll,current_offer}}

{{pfacts:quickbooks-payroll,offer_terms}}

### SurePayroll

{{pfacts:surepayroll,current_offer}}

{{pfacts:surepayroll,offer_terms}}

## Before you act on a change

- To see how long each provider's own pages say a switch takes from a start date you pick, use the [switch planner](/switch-planner/).
- Every plan price on one page, read the same day: [What do payroll providers charge per month today?](/payroll-prices-today/)
- Every offer stated today, with its terms: [the offers page](/offers/).

## Who should not switch now

- A business partway through a quarter that has not checked who files that quarter's Form 941: an offer's end date is not a reason to split a quarter between two providers without your accountant.
- A business whose current contract has a notice period or an early-ending fee it has not read.
- A business that would qualify for an offer only by changing its plan, its payment method or its headcount band.

## Quote these figures in an article or report

Any figure here may be quoted or reused free, under Creative Commons Attribution 4.0, with a link to this page as the credit. Give the day the figure was read, since providers change their prices and offers. A line to paste:

```html
<p>Source: <a href="https://payrollswitchguide.com/payroll-price-changes/">Payroll Switch Guide, payroll price changes</a>: each change read on the provider's own page, with its date.</p>
```

## Quick answers

### Do these changes mean my price changed?

No. These lines are what each provider's public page said on the reading date. A provider's quote or your own contract can differ.

### Does an offer's end date mean I must sign by then?

Each offer states its own terms: some need an account created by the date, some a first payroll run by the date, some a talk with sales. The terms are above, in the provider's words.

### Can I download this log?

Yes. The same changes are in [price-changes.json]({{site}}data/price-changes.json), with date_observed, old_value, new_value and source_url for each, and in [price-changes.csv]({{site}}data/price-changes.csv). Both are free to reuse with credit (CC BY 4.0).

## Sources

- [QuickBooks Payroll pricing page]({{purl:quickbooks-payroll,current_offer}})
- [SurePayroll pricing page]({{purl:surepayroll,plan}})
- [ADP offer terms]({{purl:adp,offer_terms}})
- [Gusto switching offer]({{purl:gusto,offer_terms}})
- Each change's own source is linked on its line in the log above.
- [Every reading, with the provider's page linked]({{site}}data/provider-facts.csv)
