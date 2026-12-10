# Nasouj evaluation, 2026-12-06

- Answer models: primary `nvidia/nemotron-3-ultra-550b-a55b`, fallback `nvidia/nemotron-3.5-super-vl-120b-a12b`
- Judge model: `nvidia/nemotron-3.5-super-vl-120b-a12b` (a person must review failures and Derja answers)
- Questions: 1, all points passed: 1

| Question | Profile | Kind | Detected | Tier | Time | Result |
| --- | --- | --- | --- | --- | --- | --- |
| `buyer-cancel-working-en` | buyer | app | english | primary | 2.7s | pass |

## buyer-cancel-working-en

**Q:** My order says Working on it. Can I still cancel it?

**A (primary, 2.7s):**

No. You can cancel only while the order is at "Request sent" or "Awaiting approval". Once it reaches "Working on it" the order can no longer be cancelled on the platform; open a support case if you need to discuss it.

- [ok] include: says the order can no longer be cancelled on the platform once work has started — States cancellation unavailable once at Working on it
- [ok] include: suggests a support case — Explicitly advises opening a support case
