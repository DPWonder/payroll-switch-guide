---
title: What would payroll cost each month for my number of employees?
seo_title: Payroll cost calculator: how much is payroll per employee?
slug: payroll-cost-calculator
type: tracker
dated: reading
checked: 2026-12-07
keep_description: true
description: Type how many people you pay and see each payroll provider's listed monthly price for that many: its base fee plus its per-person fee, from its own page.
---
On {{n:priceday}}, the newest price reading, {{range:listed}}; this calculator adds those listed fees up for the number of people you type ([every price reading, with the provider's page linked]({{site}}data/pricing-history.csv)).

## Work out the listed monthly price for your number of people {#work-it-out}

{{when:..2026-12-31|Starting with a new provider in January? For a first payday on January 8, the last day for the bank check falls {{jan:8}}, and the whole setup can take longer: [both days for each provider](/is-it-too-late-to-switch-payroll-before-january-1/#first-january-payday).

}}{{when:2027-01-01..2027-01-08|Starting with a new provider in January? For a first payday on January 15, the last day for the bank check falls {{jan:15}}, and the whole setup can take longer: [both days for each provider](/is-it-too-late-to-switch-payroll-before-january-1/#first-january-payday).

}}{{calc}}

For each plan that a provider lists on its own pricing page as a monthly base fee plus a fee for each person paid, the calculator shows that plan's listed monthly price for that many people: the base fee plus the per-person fee times the number of people. These are the prices the providers list on their own pages on the day each row was read, before taxes, add-ons and any quote. Rows are in alphabetical order by provider, not by price; this is a list, not a ranking. This page is information, not tax, legal or payroll advice; ask the provider for a written quote and your accountant about your own case.

## Providers that are not in this calculator

The calculator shows only plans whose own pricing page lists a monthly base fee plus a fee per person. Out of the {{n:n}} payroll providers this site reads, these are not shown, and why:

{{calc:missing}}

## How the calculator works

- **The arithmetic.** For each plan, listed monthly price = base fee + (per-person fee × people). Nothing else is added, subtracted or rounded, and no discount or offer is applied.
- **Where each figure comes from.** The base fee and the per-person fee are copied from the plan line read on the provider's own pricing page, and each row links that page with the day it was read. When a reading changes, this page changes with the next build.
- **"Person", "employee" or "worker".** Each provider's own plan line names what its per-person fee counts. Some count contractors and some do not, so the number to type is the number that provider would count. What providers charge to pay contractors only is on [What do payroll providers charge to pay only 1099 contractors?](/payroll-cost-for-contractors-only/)
- **One employee.** The listed prices for a business paying a single person, lowest first, are on [Which payroll service costs least for one employee going into 2027?](/payroll-cost-for-one-employee/)
- **Plans and features differ.** Two plans at the same listed price do not include the same service: some file and deposit payroll taxes and some leave that to the business. Each provider's plan line, in its own words, is on [What do payroll providers charge per month today?](/payroll-prices-today/)

## What these totals leave out

- **Payroll taxes.** The employer's own payroll taxes are owed to the IRS and the states whichever provider runs payroll; what they are is on [How much are payroll taxes for an employer?](/how-much-are-payroll-taxes/)
- **Fees outside the monthly price.** Year-end forms, extra states, contractor payments and other add-ons are listed apart on several pricing pages; see [What do payroll providers charge for year-end W-2s and 1099s?](/payroll-w2-1099-fees/) and [Do payroll providers charge a setup fee to switch?](/do-payroll-providers-charge-a-setup-fee-to-switch/); for an extra run, a bonus for example, [what 13 companies charge](/payroll-w2-1099-fees/#bonus-payroll).
- **Offers and limited-time prices.** A discount for new or switching customers is not applied here; offers a provider states on its own page, with their terms and end dates, are on [Which payroll providers have an offer for new or switching customers?](/offers/)
- **Your quote.** The price a business pays is the one in its own quote or agreement with the provider.

## Put this calculator on your own page

Accountants, bookkeepers and anyone writing for small employers may show this calculator on their own page, free. Paste these lines where it should appear. It updates itself when a provider's listed price changes, carries no partner link and no tracking, and the line under it says where it comes from.

```html
<iframe src="https://payrollswitchguide.com/embed/payroll-cost-calculator/" title="Payroll cost calculator" width="100%" height="720" style="border:1px solid #ccc" loading="lazy"></iframe>
<p><a href="https://payrollswitchguide.com/payroll-cost-calculator/">Payroll cost calculator</a> by Payroll Switch Guide: each provider's listed price, read on its own pricing page.</p>
```

## Quick answers

### How much does payroll cost per employee each month?

At the listed rate, a plan's monthly price is its base fee plus its per-person fee times the people paid. On {{n:priceday}}, the newest price reading, {{range:listed}}. Taxes, add-ons, state fees and offers are not included, and a quote sets the price a business pays.

### Do payroll providers charge a base fee?

Every plan in this calculator lists one: a monthly fee for the account, charged whatever the number of people, plus a fee for each person paid. The table gives both for each plan, in the provider's own figures, with the day it was read and a link to the pricing page. Plans priced another way are listed under "Providers that are not in this calculator".

### Which payroll providers do not publish a price?

On {{n:day}}, {{n:unpriced}} of the {{n:n}} payroll providers this site reads showed no dollar price on the pages read: {{n:unpriced_names}}. This site does not estimate a price for them; the provider can give a quote.

## Sources

- [Price history: every reading (CSV)]({{site}}data/pricing-history.csv)
- [Every provider reading, with the page it came from (CSV)]({{site}}data/provider-facts.csv)
- [How we check facts]({{site}}how-we-check-facts/)
- Each provider's own pricing page is linked beside its plan in the table above.
