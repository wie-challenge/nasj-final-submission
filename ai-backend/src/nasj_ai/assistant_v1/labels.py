"""Page, button and step names in the language of the user's screen.

The articles and prompts quote them in English ("Send request"), but a French or Arabic
interface shows the translated name, and the model copies what it reads. So the quoted names are
replaced before the model sees them. labels.json comes from the website's own translations:
scripts/export_nasouj_labels.mts.
"""

import json
import re
from functools import cache
from importlib.resources import files
from typing import Literal

Interface = Literal["en", "fr", "ar"]


@cache
def labels() -> dict[str, dict[str, str]]:
    text = files("nasj_ai.assistant_v1").joinpath("labels.json").read_text(encoding="utf-8")
    loaded: dict[str, dict[str, str]] = json.loads(text)
    return loaded


@cache
def _quoted() -> re.Pattern[str]:
    names = "|".join(re.escape(name) for name in labels())
    return re.compile(rf"""(["'])({names})\1""")


def localize(text: str, interface: Interface) -> str:
    """Replace each quoted English name by the one this user sees."""
    if interface == "en":
        return text
    return _quoted().sub(lambda m: f"{m[1]}{labels()[m[2]][interface]}{m[1]}", text)
