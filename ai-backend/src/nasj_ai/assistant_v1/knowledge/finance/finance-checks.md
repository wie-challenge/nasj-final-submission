---
id: finance-checks
status: live
routes: [/nasj/finance]
last_verified: 2026-12-06
source: website apps/web/src/components/market/nasj.tsx, association.tsx, orders.tsx
---
# Finance checks: prices, invoices and the artisanes' pay

The "Finance" page is for checking that every price is fair, that the artisanes are paid properly and that every invoice is right.

## What finance checks

- Products: each association product waits for finance before it appears in the catalog. Approve it, or request changes with a note.
- Custom request prices: when an association proposes a price, choose "Price is fine, send to the company", or "Ask the association for a new price" with a note.
- Invoices: on a delivered order, "Mark invoice as checked".
- Artisanes' pay: the association records each artisane's payment with a proof (PDF or photo). Finance then reviews it with "Check payment". Until then the artisane shows "Not paid yet".

## Good to know

- Prices are excluding tax; invoices add TVA 19% and a stamp duty of 1 TND.
- Company payments are not collected on the platform yet; Dhmad runs as a demonstration (sandbox).
