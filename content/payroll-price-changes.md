---
title: What changed in payroll prices and offers?
seo_title: What changed in payroll prices and offers in {{n:month}}?
slug: payroll-price-changes
type: tracker
feed: changes
dated: reading
checked: 2026-12-21
opening: answer
description: {{changes:short}}
---
{{changes:summary}} ([every reading, with the provider's page]({{site}}data/pricing-history.csv), newest read {{n:priceday}}). Each change is below, newest first, with the words before and after, both days, and a link to the provider's page. A listed price is not a quote: what you are charged is in your own agreement. This page is information, not tax, legal or payroll advice; ask your accountant about your own case.

## Every change in a listed price or an offer, newest first

{{changelog}}

The provider's name opens this site's page on switching to that provider; "price page" opens its plans and prices. The same log is a [CSV file]({{site}}data/price-changes.csv), a [JSON file]({{site}}data/price-changes.json) and an [RSS feed]({{site}}feed.xml).

## What counts as a change here?

A change is a different amount for the same plan, or a different amount, length or end date for the same offer, on the provider's own page, seen the way a visitor sees it. A page that says the same in other words is not a change. Neither is a page that shows two sets of prices on the same day, as Gusto's pricing page has done: $49 plus $7, $99 plus $12 and $179 plus $22 per person on some loads, $49 plus $6, $80 plus $12 and $180 plus $22 on others. Both are on [the Gusto price page](/gusto-payroll-cost/). The price history starts on December 2, 2026, so nothing before that day is in the log.

**Corrected on December 21, 2026.** Until that day this page also listed lines in which only this site's own wording had changed, and prices for Paycor that stand in the code of its pricing page but are not shown to a visitor. Both have been taken out, here and in the files.

## Which offers have an end date coming up?

{{list:offer_ends}}

The terms of each are on [the offers page](/offers/).

## Before you act on a change

- To see how long each provider's own pages say a switch takes from a start date you pick, use the [switch planner](/switch-planner/).
- Every plan price on one page, each with the day it was read: [What do payroll providers charge per month today?](/payroll-prices-today/)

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

### Did payroll providers raise their prices?

{{changes:summary}}. The price history starts on December 2, 2026, so an increase before that day is not in it.

### Do these changes mean my price changed?

No. These lines are what each provider's public page showed on the day it was read. A provider's quote or your own contract can differ.

### Can I download this log?

Yes. The same changes are in [price-changes.json]({{site}}data/price-changes.json) and [price-changes.csv]({{site}}data/price-changes.csv), with date_observed, old_value, old_value_read, new_value and source_url for each. Both are free to reuse with credit (CC BY 4.0).

## Sources

- [QuickBooks Payroll pricing page]({{purl:quickbooks-payroll,current_offer}})
- [SurePayroll pricing page]({{purl:surepayroll,plan}})
- [ADP offer terms]({{purl:adp,offer_terms}})
- [Gusto switching offer]({{purl:gusto,offer_terms}})
- Each change's own source is linked on its line in the log above.
- [Every reading, with the provider's page linked]({{site}}data/provider-facts.csv)
