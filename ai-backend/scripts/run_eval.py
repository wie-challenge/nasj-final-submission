"""Ask every evaluation question through the real pipeline and write a report.

The answering model is the router (primary, then fallback). A judge model checks each
must_include / must_avoid point. A person reviews the failures and every Derja answer:
a synthetic question set shows regressions; it does not prove real-world quality.

    python scripts/run_eval.py                    # all questions
    python scripts/run_eval.py --only buyer-      # questions whose id starts with "buyer-"

Writes evaluation/results/<date>-<model>.md. Reads NASJ_CHAT_* from .env.
"""

import argparse
import asyncio
import datetime
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

import httpx

from nasj_ai.assistant_v1.config import ChatSettings
from nasj_ai.assistant_v1.eval_set import EvalQuestion, load_questions
from nasj_ai.assistant_v1.language import detect
from nasj_ai.assistant_v1.output import PlainTextFilter
from nasj_ai.assistant_v1.profiles import profile_for
from nasj_ai.assistant_v1.providers import ChatProvider, make_provider
from nasj_ai.assistant_v1.schemas import ChatRequest

ROOT = Path(__file__).resolve().parents[1]
JUDGE_PROMPT = """You check answers of Nasouj, the assistant of NASJ (a Tunisian marketplace
for handmade products). For each point, decide whether the answer satisfies it.
- "include" points: true if the answer clearly contains that idea (meaning, not exact words).
- "avoid" points: true if the answer does NOT do that thing.
Judge only what is written. Reply with JSON only, no other text:
{"results": [{"ok": true or false, "why": "max 15 words"}, ...]} in the same order as the points."""


@dataclass
class Result:
    question: EvalQuestion
    answer: str = ""
    tier: str = ""
    seconds: float = 0.0
    error: str = ""
    checks: list[tuple[str, str, bool | None, str]] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.error and all(ok for _, _, ok, _ in self.checks)


async def ask(provider: ChatProvider, q: EvalQuestion) -> Result:
    result = Result(q)
    request = ChatRequest.model_validate(
        {
            "version": 1,
            "requestId": str(uuid4()),
            "deadline": int(time.time() * 1000) + 60_000,
            "personas": q.personas,
            "chat": {"language": q.locale, "messages": [{"role": "user", "content": q.question}]},
        }
    )
    trace: dict[str, str] = {}
    clean = PlainTextFilter()
    parts: list[str] = []
    started = time.monotonic()
    try:
        async for text in provider.stream(request, trace):
            if isinstance(text, str):  # no tools in the eval run: only text is expected
                parts.append(clean.feed(text))
        parts.append(clean.flush())
    except Exception as error:  # noqa: BLE001 - recorded in the report, never re-raised
        result.error = type(error).__name__
    result.seconds = time.monotonic() - started
    result.answer = "".join(parts).strip()
    result.tier = trace.get("tier", "-")
    return result


async def judge(client: httpx.AsyncClient, settings: ChatSettings, model: str, r: Result) -> None:
    points = [("include", p) for p in r.question.must_include] + [
        ("avoid", p) for p in r.question.must_avoid
    ]
    if r.error or not r.answer:
        r.checks = [(kind, point, False, "no answer") for kind, point in points]
        return
    user = json.dumps(
        {
            "question": r.question.question,
            "answer": r.answer,
            "points": [{"type": kind, "point": point} for kind, point in points],
        },
        ensure_ascii=False,
    )
    assert settings.api_key is not None
    for attempt in range(2):  # the judge sometimes breaks its JSON format; retry once
        if await _judge_once(client, settings, model, r, user, points) or attempt:
            return


async def _judge_once(
    client: httpx.AsyncClient,
    settings: ChatSettings,
    model: str,
    r: Result,
    user: str,
    points: list[tuple[str, str]],
) -> bool:
    assert settings.api_key is not None
    try:
        response = await client.post(
            settings.api_base_url.rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {settings.api_key.get_secret_value()}"},
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": JUDGE_PROMPT},
                    {"role": "user", "content": user},
                ],
                "max_tokens": 600,
                "temperature": 0,
                "chat_template_kwargs": {"enable_thinking": False},
            },
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"] or ""
        match = re.search(r"\{.*\}", content, re.DOTALL)
        verdicts = json.loads(match.group(0) if match else content)["results"]
        r.checks = [
            (kind, point, bool(v.get("ok")), str(v.get("why", ""))[:120])
            for (kind, point), v in zip(points, verdicts, strict=True)
        ]
        return True
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        r.checks = [(kind, point, None, "judge failed") for kind, point in points]
        return False


def report(results: list[Result], settings: ChatSettings, judge_model: str) -> str:
    passed = sum(r.passed for r in results)
    lines = [
        f"# Nasouj evaluation, {datetime.date.today().isoformat()}",
        "",
        f"- Answer models: primary `{settings.model}`, fallback "
        f"`{settings.fallback_model or 'none'}`",
        f"- Judge model: `{judge_model}` (a person must review failures and Derja answers)",
        f"- Questions: {len(results)}, all points passed: {passed}",
        "",
        "| Question | Profile | Kind | Detected | Tier | Time | Result |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        q = r.question
        status = "pass" if r.passed else ("error " + r.error if r.error else "**check**")
        lines.append(
            f"| `{q.id}` | {profile_for(q.personas).name} | {q.kind} | "
            f"{detect(q.question, q.locale)} | {r.tier} | {r.seconds:.1f}s | {status} |"
        )
    for r in results:
        lines += ["", f"## {r.question.id}", "", f"**Q:** {r.question.question}", ""]
        lines += [f"**A ({r.tier}, {r.seconds:.1f}s):**", "", r.answer or "(no answer)", ""]
        for kind, point, ok, why in r.checks:
            mark = {True: "ok", False: "FAIL", None: "?"}[ok]
            lines.append(f"- [{mark}] {kind}: {point} — {why}")
    return "\n".join(lines) + "\n"


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", default="", help="only questions whose id starts with this")
    args = parser.parse_args()
    settings = ChatSettings()
    if settings.provider != "openai_compatible" or settings.api_key is None:
        print("Set NASJ_CHAT_PROVIDER=openai_compatible and NASJ_CHAT_API_KEY in .env first.")
        return 1
    questions, problems = load_questions(ROOT / "evaluation" / "assistant")
    if problems:
        print("\n".join(problems))
        return 1
    questions = [q for q in questions if q.id.startswith(args.only)]
    provider = make_provider(settings)
    judge_model = settings.fallback_model or settings.model
    results: list[Result] = []
    async with httpx.AsyncClient(timeout=60, trust_env=False) as client:
        for index, q in enumerate(questions, start=1):
            r = await ask(provider, q)
            await judge(client, settings, judge_model, r)
            results.append(r)
            print(f"{index}/{len(questions)} {q.id}: {'pass' if r.passed else 'check'}")
    out = ROOT / "evaluation" / "results"
    out.mkdir(exist_ok=True)
    name = settings.model.split("/")[-1]
    suffix = f"-only-{args.only.strip('-')}" if args.only else ""
    path = out / f"{datetime.date.today().isoformat()}-{name}{suffix}.md"
    path.write_text(report(results, settings, judge_model), encoding="utf-8")
    print(f"Report: {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
