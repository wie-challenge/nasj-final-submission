import json
from uuid import uuid4

import pytest

from nasj_ai.assistant_v1.labels import labels, localize
from nasj_ai.assistant_v1.output import PlainTextFilter
from nasj_ai.assistant_v1.prompt import after_tools_note, build_system_prompt
from nasj_ai.assistant_v1.schemas import ChatRequest

CUID = "cmw01p3na001l6wenydz6mmlj"


def request(language: str, text: str, persona: str = "BUYER_REPRESENTATIVE") -> ChatRequest:
    return ChatRequest.model_validate_json(
        json.dumps(
            {
                "version": 1,
                "requestId": str(uuid4()),
                "deadline": 9_999_999_999_999,
                "personas": [persona],
                "chat": {"language": language, "messages": [{"role": "user", "content": text}]},
            }
        )
    )


def test_quoted_names_follow_the_interface_language() -> None:
    text = 'Choose "Send request" on "Your cart". Send request is kept outside quotes.'
    assert localize(text, "en") == text
    assert localize(text, "fr").startswith('Choose "Envoyer la demande" on "Votre panier".')
    assert "Send request is kept" in localize(text, "fr")
    assert all(pair["fr"] and pair["ar"] for pair in labels().values())


@pytest.mark.parametrize("language", ["fr", "ar"])
def test_no_english_button_name_is_left_in_the_prompt(language: str) -> None:
    prompt = build_system_prompt(request(language, "Bonjour"), tools_on=True)
    for name in ("Send request", "Your cart", "Add to cart", "Support cases", "Request sent"):
        assert f'"{name}"' not in prompt


def test_reply_language_is_repeated_after_tool_results() -> None:
    french = request("fr", "Mets 30 paniers dans mon panier.")
    assert after_tools_note(french).endswith("[Reply language: French.]")
    woman = request("ar", "هل لدي طلبات جديدة الآن؟", "ARTISAN")
    assert "Derja" in after_tools_note(woman)


@pytest.mark.parametrize("size", [1, 3, 7, 500])
def test_record_ids_never_reach_the_user(size: int) -> None:
    text = (
        f"**Panier** – 45.000 TND, 12 jours ({CUID})\n- cadeau, commande NSJ-12 et c"
        f"\n[gift idea image: {CUID}]"
    )
    clean = PlainTextFilter()
    out = "".join(clean.feed(text[i : i + size]) for i in range(0, len(text), size))
    assert out + clean.flush() == (
        "**Panier** – 45.000 TND, 12 jours \n- cadeau, commande NSJ-12 et c\n"
    )
