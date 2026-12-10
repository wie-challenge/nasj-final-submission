"""Knowledge articles: Markdown with YAML frontmatter, one folder per audience.

Articles ship inside the package (``assistant_v1/knowledge``) so the deployed wheel has them.
The folder decides who may see an article; each profile lists the folders it can use.
See ``knowledge/README.md`` for the writing rules.
"""

from datetime import date
from functools import cache
from importlib.resources import files
from importlib.resources.abc import Traversable
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

FOLDERS = ("shared", "onboarding", "buyer", "association", "artisane", "staff", "finance")


class Frontmatter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=80)
    status: Literal["live", "simulated", "planned"]
    routes: list[str] = Field(default_factory=list, max_length=10)
    last_verified: date
    source: str = Field(min_length=3, max_length=300)


class Article(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    folder: str
    frontmatter: Frontmatter
    title: str
    body: str


class ArticleError(ValueError):
    pass


def knowledge_root() -> Traversable:
    return files("nasj_ai.assistant_v1").joinpath("knowledge")


def parse_article(text: str, folder: str, stem: str) -> Article:
    text = text.replace("\r\n", "\n")
    head, separator, body = text.removeprefix("---\n").partition("\n---\n")
    if not text.startswith("---\n") or not separator:
        raise ArticleError("must start with a --- frontmatter block closed by ---")
    try:
        frontmatter = Frontmatter.model_validate(yaml.safe_load(head))
    except (yaml.YAMLError, ValidationError) as error:
        raise ArticleError(f"invalid frontmatter: {error}") from error
    if frontmatter.id != stem:
        raise ArticleError(f"id '{frontmatter.id}' must match the file name '{stem}'")
    for route in frontmatter.routes:
        if not route.startswith("/"):
            raise ArticleError(f"route '{route}' must start with /")
    body = body.strip()
    if not body.startswith("# "):
        raise ArticleError("body must start with a '# Title' heading")
    title = body.splitlines()[0].removeprefix("# ").strip()
    words = len(body.split())
    if not 30 <= words <= 800:
        raise ArticleError(f"body has {words} words; keep articles between 30 and 800")
    return Article(folder=folder, frontmatter=frontmatter, title=title, body=body)


def load_articles(root: Traversable) -> tuple[list[Article], list[str]]:
    """Return valid articles and readable problems ("folder/file: message") for the rest."""
    articles: list[Article] = []
    problems: list[str] = []
    seen: dict[str, str] = {}
    for entry in sorted(root.iterdir(), key=lambda e: e.name):
        if entry.is_file():
            if entry.name != "README.md":
                problems.append(f"{entry.name}: put articles inside one of {', '.join(FOLDERS)}")
            continue
        if entry.name.startswith(("_", ".")):
            continue
        if entry.name not in FOLDERS:
            problems.append(f"{entry.name}/: unknown folder; use one of {', '.join(FOLDERS)}")
            continue
        for path in sorted(entry.iterdir(), key=lambda e: e.name):
            relative = f"{entry.name}/{path.name}"
            if not path.is_file() or not path.name.endswith(".md"):
                problems.append(f"{relative}: only .md articles belong here")
                continue
            try:
                article = parse_article(
                    path.read_text(encoding="utf-8"), entry.name, path.name.removesuffix(".md")
                )
            except ArticleError as error:
                problems.append(f"{relative}: {error}")
                continue
            if article.frontmatter.id in seen:
                problems.append(f"{relative}: id already used by {seen[article.frontmatter.id]}")
                continue
            seen[article.frontmatter.id] = relative
            articles.append(article)
    return articles, problems


@cache
def packaged_articles() -> tuple[Article, ...]:
    """Articles shipped with the worker. Invalid content fails loudly at start-up."""
    articles, problems = load_articles(knowledge_root())
    if problems:
        raise ArticleError("; ".join(problems))
    return tuple(articles)


def articles_for(folders: list[str]) -> list[Article]:
    """Articles visible to a profile, in the profile's folder order (most specific first)."""
    by_folder = {folder: index for index, folder in enumerate(folders)}
    visible = [a for a in packaged_articles() if a.folder in by_folder]
    return sorted(visible, key=lambda a: (by_folder[a.folder], a.frontmatter.id))
