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
  - [state-unemployment-sites.csv](https://payrollswitchguide.com/data/state-unemployment-sites.csv): for all 50 states and Washington, DC, whether the unemployment site is open to employers after the outages of December 2026, by the agency's own page or, where the row says so, a news report, with the time it was read.
  - [price-changes.csv](https://payrollswitchguide.com/data/price-changes.csv): each listed price or offer that changed at a provider since December 2, 2026.
  - Licence: Creative Commons Attribution 4.0 (CC BY 4.0). Credit "Payroll Switch Guide (https://payrollswitchguide.com/)". Described on [the data page](https://payrollswitchguide.com/payroll-switching-data/); dated snapshots are archived on [Zenodo](https://doi.org/10.5281/zenodo.24948452) (DOI 10.5281/zenodo.24948452), the dataset is described on [EUDAT B2SHARE](https://doi.org/10.23728/b2share.9deq2-1n879) (DOI 10.23728/b2share.9deq2-1n879), and copies are on [Kaggle](https://www.kaggle.com/datasets/payrollswitchguide/us-payroll-provider-switching-facts-and-prices) and [Hugging Face](https://huggingface.co/datasets/payrollswitchguide/us-payroll-provider-switching-facts).
- [How we check facts](https://payrollswitchguide.com/how-we-check-facts/) · [How this site earns](https://payrollswitchguide.com/disclosure/)

## Year-end 2026 and January 2027

Each page carries its dates with the provider's or the agency's own page and the day it was read. The short answers below are as of December 23, 2026.

- [Which state unemployment sites are down for employers?](https://payrollswitchguide.com/which-state-unemployment-sites-are-down-for-employers/) All 51, read on the agencies' own pages several times a day; which closed states give employers more time.
- [What is the last day to run payroll for 2026, by provider?](https://payrollswitchguide.com/payroll-year-end-checklist/#last-day-2026-payroll) Between December 22 and 31, depending on the company and the speed of its direct deposit. ADP RUN, Gusto, OnPay, Patriot, Paychex Flex, Paycor, QuickBooks Payroll, Square, SurePayroll, Toast, Wave and Justworks.
- [What if payday falls on Friday, January 1, 2027?](https://payrollswitchguide.com/payroll-year-end-checklist/#payday-january-1) Which payroll companies move it, to which side, and which year's Form W-2 the pay goes on.
- [When do I have to switch payroll to start on January 1?](https://payrollswitchguide.com/when-to-switch-payroll-to-start-january-1/) Last day to start at six providers for a January payday.
- [When are payroll taxes and forms due, and when are the 2027 paydays?](https://payrollswitchguide.com/when-are-payroll-tax-deposits-and-forms-due/) With a 2027 payroll calendar for your own pay schedule.
- [When are W-2s due for 2026 wages?](https://payrollswitchguide.com/when-are-w2s-due/)
- [Does my payroll company charge extra for a bonus payroll?](https://payrollswitchguide.com/payroll-w2-1099-fees/#bonus-payroll) Not at nine of the 13 companies, by their own pages. ADP's RUN charges a fee and does not show how much.
- [How long does direct deposit take at each payroll company, and who offers next-day or same-day?](https://payrollswitchguide.com/how-do-i-pay-employees/#direct-deposit-speed) Ten of 12 usually want payroll 2 to 5 business days before payday. The shortest is 1, at ADP (RUN), for eligible businesses.
- [How do I add holiday pay in my payroll software, and is it required?](https://payrollswitchguide.com/how-do-i-pay-employees/#holiday-pay) Federal wage law does not require it, says the U.S. Department of Labor; a state's law, a contract or your own policy can. Where to add it at ten companies.
- [Is my payroll company down today, and how do I still pay people?](https://payrollswitchguide.com/how-do-i-pay-employees/#payroll-is-down) Nine companies have a public status page. A check the employer writes does not need the software.
- [Where do I enter my new 2027 unemployment (SUTA) rate in my payroll software?](https://payrollswitchguide.com/how-to-give-a-new-payroll-provider-access-to-state-tax-accounts/#suta-rate-2027) In the software's tax settings, or by sending in the state's notice. At ten of 11 products the employer does it.
- [How do I add S corp owner health insurance to payroll and the W-2?](https://payrollswitchguide.com/s-corp-owner-health-insurance-payroll-w2/) The IRS counts it as wages in box 1. Most of 11 payroll products want it by the last payroll of 2026.
- [Does my payroll company mail the W-2s and file them with the SSA by itself?](https://payrollswitchguide.com/when-are-w2s-due/#by-itself) Filing: 11 of 13 companies say yes, on at least one plan. Paper copies: at many only on order, or left to you.
- [Which payroll company is the fastest to set up?](https://payrollswitchguide.com/is-it-too-late-to-switch-payroll-before-january-1/#fastest-setup) Seven of 11 companies name a time for their own service. Counted in days, the shortest is 2, at ADP, for "some customers".
- [When do I cancel the old payroll company if the new one starts in January?](https://payrollswitchguide.com/who-files-w2s-if-i-switch-payroll/#when-to-cancel) At most companies, let the service end only after the last 2026 payroll has been paid. At some of them the day decides who files the 2026 W-2s.
- [When is a payroll tax deposit due if the day is Christmas Day or New Year's Day?](https://payrollswitchguide.com/when-are-payroll-tax-deposits-and-forms-due/#december-deposits) By the next business day: Monday, December 28, 2026 and Monday, January 4, 2027.
- [Are there 26 or 27 pay periods in 2027?](https://payrollswitchguide.com/can-i-change-my-pay-schedule-when-i-switch-payroll-providers/#pay-periods-2027) A two-week schedule has 26, whatever the weekday, except the Friday schedule that includes January 1: that one has 27 if the New Year's payday is paid on January 4.
- [Which months have three paydays in 2027?](https://payrollswitchguide.com/when-are-payroll-tax-deposits-and-forms-due/#three-paydays-2027) One table by weekday, for both alternating weeks.
- [Can we keep our 401(k) if we leave ADP, Gusto or Paychex payroll?](https://payrollswitchguide.com/what-happens-to-401k-deductions-when-i-switch-payroll-providers/#keep-plan) Yes, by the pages of ADP, Gusto and Paychex. What changes is how the money and the data reach the plan.

## What payroll software costs

The prices stand on the site only, where each is read again and dated; a copy here would grow old.

- [Small business payroll software pricing per month, by provider](https://payrollswitchguide.com/payroll-prices-today/), and [what changed since December 2, 2026](https://payrollswitchguide.com/payroll-price-changes/)
- [Payroll switching offers this month](https://payrollswitchguide.com/offers/), each with its end date
- [Your own month at each provider](https://payrollswitchguide.com/payroll-cost-calculator/), for the number of people you pay
- Per provider: [Gusto](https://payrollswitchguide.com/gusto-payroll-cost/), [ADP](https://payrollswitchguide.com/adp-payroll-cost/), [QuickBooks Payroll](https://payrollswitchguide.com/quickbooks-payroll-cost/), [Rippling](https://payrollswitchguide.com/rippling-payroll-cost/), [Paychex](https://payrollswitchguide.com/paychex-payroll-cost/), [OnPay](https://payrollswitchguide.com/onpay-payroll-cost/), [Patriot](https://payrollswitchguide.com/patriot-payroll-cost/), [Square](https://payrollswitchguide.com/square-payroll-cost/), [SurePayroll](https://payrollswitchguide.com/surepayroll-payroll-cost/)

## Leaving a provider

- [How much notice each provider asks for](https://payrollswitchguide.com/payroll-provider-cancellation-notice/), with your own dates
- How to cancel: [ADP](https://payrollswitchguide.com/cancel-adp-payroll/), [Gusto](https://payrollswitchguide.com/cancel-gusto-payroll/), [Paychex](https://payrollswitchguide.com/cancel-paychex-payroll/), [QuickBooks Payroll](https://payrollswitchguide.com/cancel-quickbooks-payroll/), [Rippling](https://payrollswitchguide.com/cancel-rippling-payroll/)
- [Who files the W-2s if I switch payroll at year-end?](https://payrollswitchguide.com/who-files-w2s-if-i-switch-payroll/)

Found something that does not match a provider's page? Open an issue with the page address.

No payroll provider runs the site or approves what it says; a few can pay it a fee when a reader signs up through a link on it. Provider names are trademarks of their owners.
