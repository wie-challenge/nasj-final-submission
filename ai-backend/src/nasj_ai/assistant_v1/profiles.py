"""Role profiles: which prompt and knowledge each user gets, chosen from server-derived personas."""

from functools import cache
from importlib.resources import files
from importlib.resources.abc import Traversable

import yaml
from pydantic import BaseModel, ConfigDict, Field

from nasj_ai.assistant_v1.schemas import Persona, ToolName

PROFILE_NAMES = (
    "buyer",
    "association",
    "artisane",
    "operator",
    "coordinator",
    "finance",
    "admin",
    "guest",
)
# Same priority as the website's landing page (AccessService.context, landingPath): a user
# with several personas gets the profile of the role they land on.
PERSONA_PRIORITY: tuple[Persona, ...] = (
    "PLATFORM_ADMIN",
    "NASJ_OPERATOR",
    "NASJ_COORDINATOR",
    "NASJ_FINANCE",
    "BUYER_REPRESENTATIVE",
    "ASSOCIATION_COORDINATOR",
    "ARTISAN",
)
GUEST = "guest"


class ProfileConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    personas: list[Persona]
    version: int = Field(ge=1)
    knowledge: list[str] = Field(min_length=1)
    # Tools this profile may be offered; the website's own per-persona list still applies.
    tools: list[ToolName]
    # Arabic-script messages always get Tunisian Derja, even with formal words in them.
    derja_first: bool = False


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str
    config: ProfileConfig
    prompt: str

    @property
    def label(self) -> str:
        return f"{self.name}@{self.config.version}"


def profiles_root() -> Traversable:
    return files("nasj_ai.assistant_v1").joinpath("profiles")


@cache
def base_rules() -> str:
    return profiles_root().joinpath("base.md").read_text(encoding="utf-8").strip()


@cache
def load_profiles() -> dict[str, Profile]:
    profiles: dict[str, Profile] = {}
    owner: dict[Persona, str] = {}
    for name in PROFILE_NAMES:
        folder = profiles_root().joinpath(name)
        config = ProfileConfig.model_validate(
            yaml.safe_load(folder.joinpath("profile.yaml").read_text(encoding="utf-8"))
        )
        prompt = folder.joinpath("prompt.md").read_text(encoding="utf-8").strip()
        for persona in config.personas:
            if persona in owner:
                raise ValueError(f"{persona} is in both {owner[persona]} and {name}")
            owner[persona] = name
        profiles[name] = Profile(name=name, config=config, prompt=prompt)
    missing = set(PERSONA_PRIORITY) - set(owner)
    if missing:
        raise ValueError(f"No profile for personas: {sorted(missing)}")
    if profiles[GUEST].config.personas:
        raise ValueError("The guest profile must not claim personas")
    return profiles


def profile_for(personas: list[Persona]) -> Profile:
    profiles = load_profiles()
    for persona in PERSONA_PRIORITY:
        if persona in personas:
            return next(p for p in profiles.values() if persona in p.config.personas)
    return profiles[GUEST]
