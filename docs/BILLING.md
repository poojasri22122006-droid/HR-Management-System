# Billing & subscriptions

PeopleHub is a paid, multi-tenant SaaS: each workspace (organization) is on a
plan, and the plan governs how many employees it may hold.

## Plans

Plans live in `core/billing.py` (`PLAN_CATALOG`), priced per month in INR:

| Plan | Price | Seats | For |
|---|---|---|---|
| Free | ₹0 | 10 | Tiny teams getting started |
| Growth | ₹2,499 | 50 | Growing companies that run on process |
| Enterprise | ₹5,999 | Unlimited | Scale, security and control |

Each plan carries a marketing feature list shown on the pricing page.

## Payment gateway (pluggable)

A thin gateway interface (`charge(organization, plan_code, amount)`) keeps the
billing logic independent of any provider:

- **ManualGateway** (default) records a paid invoice immediately, so the entire
  subscribe → invoice → activate flow works end-to-end **with no keys** — ideal
  for demos, local dev and tests.
- **RazorpayGateway** is selected automatically once `RAZORPAY_KEY_ID` /
  `RAZORPAY_KEY_SECRET` are configured. The live charge call is a documented
  stub, ready to be wired to Razorpay (India's dominant gateway).

## Lifecycle

`core/services_billing.py` owns the lifecycle, transactionally and audited:

- **subscribe / change plan** — charge via the gateway, write a paid `Invoice`,
  update the `Subscription` (status, period, seats) and the organization's plan.
- **cancel** — mark the subscription to not renew at period end.

## Seat enforcement

`seat_usage()` compares active employees to the plan's seat limit, and
`can_add_employee()` gates new-employee creation: over the limit, the add form is
rejected with an upgrade prompt. Enterprise (seats = 0) is unlimited.

## Access

The billing area (overview, pricing, checkout, cancel, invoices) is **owner-only**
(`policies.can_manage_billing`: the workspace owner or a superuser).

## Tested

`core/tests/test_billing.py` covers subscribe + invoicing, the free-plan no-charge
path, seat usage and limits, owner-only access, checkout, cancel, and the
seat-limit block on adding an employee.
