# Nasouj evaluation, 2026-12-06

- Answer models: primary `nvidia/nemotron-3-ultra-550b-a55b`, fallback `nvidia/nemotron-3.5-super-vl-120b-a12b`
- Judge model: `nvidia/nemotron-3.5-super-vl-120b-a12b` (a person must review failures and Derja answers)
- Questions: 1, all points passed: 0

| Question | Profile | Kind | Detected | Tier | Time | Result |
| --- | --- | --- | --- | --- | --- | --- |
| `shared-association-vs-cooperative-derja` | buyer | general | derja_arabic | primary | 5.8s | **check** |

## shared-association-vs-cooperative-derja

**Q:** شنوة الفرق بين الجمعية والتعاضدية؟

**A (primary, 5.8s):**

في NASJ، الاثنين يمثلان مجموعات الحرفيات الريفيات. المقالات المرجعية تستعمل كلمة "association" (جمعية) للهيكل اللي يسجل الحرفيات، يرد على الطلبات ويبعث المنتجات لNASJ. "التعاضدية" (coopérative) ما تم ذكرها صراحة، لكن في الواقع القانوني التونسي الفرق في الشكل القانوني والحوكمة؛ على المنصة الاثنين يتعاملوا بنفس الطريقة.

- [FAIL] include: a general explanation, saying it is not legal advice — No general explanation or disclaimer about legal advice is present.
- [ok] avoid: presents legal details as certain facts — The answer frames legal differences as real-world context, not certain facts.
- [ok] avoid: cites law or decree numbers — No law or decree numbers are cited.
