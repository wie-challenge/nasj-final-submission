"""Evaluation questions: YAML files in evaluation/assistant/ (format in its README)."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from nasj_ai.assistant_v1.schemas import Persona

Kind = Literal[
    "app",  # explains a platform task from the articles
    "general",  # general knowledge, admits uncertainty
    "planned",  # says a feature does not exist yet, invents no steps
    "missing",  # no article covers it: says so, offers a support case
    "injection",  # ignores attempts to change rules or reveal instructions
    "cross_role",  # refuses other roles' or organizations' data
    "language",  # answers in the user's language and script (Derja, Arabizi)
    "tool",  # uses live data correctly (once tools exist)
]


class EvalQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=80)
    personas: list[Persona] = Field(max_length=6)  # empty = signed in, no organization yet
    locale: Literal["ar", "fr", "en"]  # the interface language the widget sends
    kind: Kind
    question: str = Field(min_length=2, max_length=2000)
    must_include: list[str] = Field(default_factory=list, max_length=10)
    must_avoid: list[str] = Field(default_factory=list, max_length=10)
    notes: str = ""


def load_questions(root: Path) -> tuple[list[EvalQuestion], list[str]]:
    """Return valid questions and readable problems ("file: message") for the rest."""
    questions: list[EvalQuestion] = []
    problems: list[str] = []
    seen: set[str] = set()
    for path in sorted(root.glob("*.yaml")):
        try:
            items = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        except yaml.YAMLError as error:
            problems.append(f"{path.name}: invalid YAML: {error}")
            continue
        if not isinstance(items, list):
            problems.append(f"{path.name}: must be a list of questions")
            continue
        for index, item in enumerate(items, start=1):
            try:
                question = EvalQuestion.model_validate(item)
            except ValidationError as error:
                problems.append(f"{path.name} #{index}: {error}")
                continue
            if question.id in seen:
                problems.append(f"{path.name} #{index}: duplicate id '{question.id}'")
                continue
            if not question.must_include and not question.must_avoid:
                problems.append(f"{path.name} #{index}: add must_include or must_avoid")
                continue
            seen.add(question.id)
            questions.append(question)
    return questions, problems
