from pathlib import Path

import pytest

from nasj_ai.assistant_v1.eval_set import load_questions
from nasj_ai.assistant_v1.knowledge import (
    FOLDERS,
    knowledge_root,
    load_articles,
    packaged_articles,
)
from nasj_ai.assistant_v1.profiles import PERSONA_PRIORITY, load_profiles, profile_for

ROOT = Path(__file__).parents[2]
ARTICLE = """---
id: {id}
status: live
routes: [/orders]
last_verified: 2026-12-06
source: test fixture
---
# A title

{body}
"""
BODY = "This sentence explains one platform task in enough plain words for the checker. " * 3


def write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_repository_content_is_valid() -> None:
    articles, article_problems = load_articles(knowledge_root())
    questions, question_problems = load_questions(ROOT / "evaluation" / "assistant")
    assert article_problems == []
    assert question_problems == []
    assert articles and questions
    assert packaged_articles()  # what the worker loads at start-up


def test_every_profile_uses_known_folders_that_have_articles() -> None:
    with_articles = {a.folder for a in packaged_articles()}
    for profile in load_profiles().values():
        assert set(profile.config.knowledge) <= set(FOLDERS), profile.name
        assert set(profile.config.knowledge) & with_articles, profile.name


def test_staff_knowledge_never_reaches_buyers_associations_or_guests() -> None:
    for name in ("buyer", "association", "guest"):
        folders = load_profiles()[name].config.knowledge
        assert "staff" not in folders and "finance" not in folders, name


@pytest.mark.parametrize(
    "personas,expected",
    [
        (["BUYER_REPRESENTATIVE"], "buyer"),
        (["ASSOCIATION_COORDINATOR"], "association"),
        (["NASJ_OPERATOR"], "operator"),
        (["NASJ_COORDINATOR"], "coordinator"),
        (["NASJ_FINANCE"], "finance"),
        (["PLATFORM_ADMIN"], "admin"),
        ([], "guest"),
        # Several personas: the landing-page priority wins, whatever the order.
        (["BUYER_REPRESENTATIVE", "PLATFORM_ADMIN"], "admin"),
        (["ASSOCIATION_COORDINATOR", "NASJ_FINANCE"], "finance"),
    ],
)
def test_personas_map_to_one_profile(personas: list[str], expected: str) -> None:
    assert profile_for(personas).name == expected  # type: ignore[arg-type]


def test_every_persona_has_a_profile() -> None:
    claimed = [p for profile in load_profiles().values() for p in profile.config.personas]
    assert sorted(claimed) == sorted(PERSONA_PRIORITY)


def test_valid_article_is_loaded_with_its_folder(tmp_path: Path) -> None:
    write(tmp_path, "buyer/buyer-order.md", ARTICLE.format(id="buyer-order", body=BODY))
    articles, problems = load_articles(tmp_path)
    assert problems == []
    assert articles[0].folder == "buyer"
    assert articles[0].title == "A title"


def test_article_mistakes_are_reported(tmp_path: Path) -> None:
    write(tmp_path, "buyer/wrong-name.md", ARTICLE.format(id="other-id", body=BODY))
    write(tmp_path, "secret/admin-notes.md", ARTICLE.format(id="admin-notes", body=BODY))
    write(tmp_path, "staff/too-short.md", ARTICLE.format(id="too-short", body="Short."))
    write(tmp_path, "shared/no-frontmatter.md", "# Title\n\n" + BODY)
    write(tmp_path, "loose.md", ARTICLE.format(id="loose", body=BODY))
    articles, problems = load_articles(tmp_path)
    assert articles == []
    assert len(problems) == 5


def test_duplicate_article_ids_are_reported(tmp_path: Path) -> None:
    text = ARTICLE.format(id="same-id", body=BODY)
    write(tmp_path, "buyer/same-id.md", text)
    write(tmp_path, "staff/same-id.md", text)
    articles, problems = load_articles(tmp_path)
    assert len(articles) == 1
    assert "already used" in problems[0]


def test_question_mistakes_are_reported(tmp_path: Path) -> None:
    write(
        tmp_path,
        "buyer.yaml",
        """
- id: ok-question
  personas: [BUYER_REPRESENTATIVE]
  locale: fr
  kind: app
  question: Bonjour ?
  must_include: [greets the user]
- id: no-points
  personas: [BUYER_REPRESENTATIVE]
  locale: fr
  kind: app
  question: Bonjour ?
- id: bad-persona
  personas: [STRANGER]
  locale: fr
  kind: app
  question: Bonjour ?
  must_avoid: [anything]
""",
    )
    questions, problems = load_questions(tmp_path)
    assert [question.id for question in questions] == ["ok-question"]
    assert len(problems) == 2
