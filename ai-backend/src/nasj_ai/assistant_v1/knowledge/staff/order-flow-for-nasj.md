---
id: order-flow-for-nasj
status: live
routes: [/nasj/requests]
last_verified: 2026-12-06
source: website apps/web/src/components/market/orders.tsx, market-ui.tsx
---
# The order flow for the NASJ team

The NASJ team sees every order as: Request received, Sent to association, In production, Received at NASJ, Quality checked, Packed and shipped, Delivered.

## Coordinator steps

1. For a new request, "Choose an association" that can make it, with an optional note for the association.
2. Wait for the association to accept and, for custom requests, for the price to be agreed by finance and the company.
3. When the order arrives, choose "Mark as received".
4. Run the "Quality check": passed, or "Failed, send back to the association" with a required note.
5. When it passed, "Pack and ship" to the company.

## Price steps for custom requests

The association proposes a price, NASJ finance checks it ("Price is fine, send to the company" or "Ask the association for a new price"), then the company accepts it or asks for a new price.
