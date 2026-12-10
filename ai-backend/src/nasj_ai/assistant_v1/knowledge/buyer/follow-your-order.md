---
id: follow-your-order
status: live
routes: ["/orders", "/orders/[id]"]
last_verified: 2026-12-06
source: website apps/web/src/components/market/market-ui.tsx, orders.tsx, apps/api/src/modules/market/market.service.ts
---
# Following, cancelling and receiving your order

All your orders are on the "Your orders" page. Open one to see its journey, its next step, its history and its invoice.

## The journey

1. "Request sent": NASJ is arranging your request.
2. "Awaiting approval": an association is answering; for a custom request, you may need to accept the price.
3. "Working on it": the order is being made by hand. An estimated ready date appears when the association sets it.
4. "Delivered to NASJ": NASJ is checking the quality.
5. "Coming to you": on the way to you.
6. "Delivered".

## Cancelling

You can choose "Cancel order" only while the order is at "Request sent" or "Awaiting approval". You will be asked why you are cancelling. Once work has started, it can no longer be cancelled on the platform; open a support case instead.

## When it arrives

- Choose "Confirm delivery" when you receive it.
- Then "Rate this order": product quality and overall experience, with an optional comment.
- The order page offers "Download pro forma (PDF)", and "Download invoice (PDF)" once the final invoice is ready.

This page always shows the full, current details of each order, including the timeline and the invoice.
