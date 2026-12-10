"""Detect the language and script of the user's message, and tell the model how to reply.

The user's own words decide the reply language, not the interface language: a Tunisian
who types Derja in Latin letters on a French interface should get Derja in Latin letters.
This is a hint for the model, which still makes the final call.
"""

import re
from typing import Literal

Register = Literal["derja_arabic", "derja_latin", "arabic", "french", "english"]
_BY_INTERFACE: dict[str, Register] = {"en": "english", "fr": "french", "ar": "arabic"}

_ARABIC_LETTER = re.compile(r"[؀-ۿݐ-ݿ]")
_LATIN_LETTER = re.compile(r"[A-Za-zÀ-ÿ]")
_WORD = re.compile(r"[\w']+", re.UNICODE)
# Latin-script Derja ("Arabizi") writes some Arabic sounds with digits: 3 (ع), 7 (ح), 9 (ق), 5 (خ).
_ARABIZI_DIGIT_WORD = re.compile(r"^(?=.*[a-z])(?=.*[3579])[a-z3579']+$")

DERJA_ARABIC_MARKERS = frozenset(
    """
    عسلامة نحب كيفاش شنوة شنية شنوا شنو باش برشا برشة توا تو فما ماهوش موش مش متاعي متاعك
    متاع متاعنا متاعها علاش وقتاش قداش ياسر نجم نجمو تنجم تنجمو بالله يعيشك يعيشكم ديما زادة
    زادا هاذي هاذا هاذم هاذوما هكا هكاكة بركة لاباس باهي باهية مزيان نعمل نعملو تعمل خويا وينو
    وينها وين ورّيني وريني حطلي زيدلي سومو تعاونّي تعاوني استنّى استنى خليني خليها يعطيك
    الصحة فهمتش فهمتنيش كوموند البارح الزوز ياخي آش بيك نلوّج نلوج نرجعلك بدّلت رايي أنهي
    إنهي تنصحني نخلّص نخلص توصلني توصل تشبهلو منّو مازال نبدّل نبدل نلغي نشري نشوف تفسرلي
    خدمتي الخدمة نخدم نخدمو خلصوني خلّصوني فلوسي قداه وقتاه شكون اللي إي ايه
    """.split()
)
# Words a Tunisian rarely writes in Derja: Arabic messages with more of these than Derja words
# get Modern Standard Arabic back.
MSA_MARKERS = frozenset(
    """
    أريد أود هل ماذا لماذا متى كيف الذي التي هذه يمكنني يمكنك يمكن ليس لدي لديكم لديك سوف
    أيضا أيضاً جدا جداً الآن يوجد أين إلى فضلك أرجو حضرتك
    """.split()
)
_DIACRITICS = re.compile("[\u064b-\u0652\u0670\u0640]")  # short vowels, shadda, tatweel
# One-letter and article prefixes: "والكوموند" and "الكوموند" are still "كوموند".
_PREFIXES = ("وال", "بال", "فال", "لل", "ال", "و", "ب", "ف", "ل")


def _plain(word: str) -> str:
    return _DIACRITICS.sub("", word)


_DERJA_PLAIN = frozenset(_plain(w) for w in DERJA_ARABIC_MARKERS)
_MSA_PLAIN = frozenset(_plain(w) for w in MSA_MARKERS)


def _is(word: str, markers: frozenset[str]) -> bool:
    if word in markers:
        return True
    return any(word.startswith(p) and word[len(p) :] in markers for p in _PREFIXES)


def _arabic_scores(words: list[str]) -> tuple[int, int]:
    """Derja and formal-Arabic clues among the Arabic-script words."""
    plain = [w for w in words if _ARABIC_LETTER.search(w)]
    derja = sum(_is(w, _DERJA_PLAIN) for w in plain)
    # Tunisian negation "ما ...ش": ما فهمتش، ما وصلنيش, or one word like ماعنديش.
    derja += sum(
        len(w) > 2 and w.endswith("ش") and (w.startswith("ما") or (i > 0 and plain[i - 1] == "ما"))
        for i, w in enumerate(plain)
    )
    return derja, sum(_is(w, _MSA_PLAIN) for w in plain)


DERJA_LATIN_MARKERS = frozenset(
    """
    3aslema aslema chnowa chnoua chniya chnia chbik kifech kifeh kifach n7eb nheb n7ebb
    mte3i mte3ek mte3 mta3 metaa barcha barsha tawa taw famma fama mouch mich mech behi bahi
    yezzi yezi ya3tik ya3tek sa7a sahha bech bch win wa9t wakt 9adech 9adeh 9adesh ahla
    labes lebes chkoun 3lech 3lach nejem najem n7ebbou yaser yesser m3a ma3a 3andi 3andek
    walla wallah inchallah nchallah brabi brabbi 5ater khater ama soum soumou nchouf tchouf
    3andkom mennou o5ra okhra okhrin o5rin wsolt nkhalles tousselni hetha hedha hethi hedhi elli
    illi nlawwej nlawej 3lih bellehi belehi 3aweni ahwelek chnouwa chneya zouz ya5i yekhi haka
    hakka 7aja haja chwaya chouaya mte3na mte3kom khdemti khedma nekhdem
    """.split()
)
FRENCH_MARKERS = frozenset(
    """
    le la les un une des je tu il nous vous ils est sont pour avec dans sur pas comment
    bonjour merci commande commandes panier produit produits facture livraison quoi quand
    où combien mon ma mes votre vos c'est j'ai
    """.split()
)
ENGLISH_MARKERS = frozenset(
    """
    the a an is are i you we they my your our for with in on not how what when where why
    hello hi thanks order orders cart product products invoice delivery can do does
    """.split()
)


def detect(text: str, interface_language: Literal["en", "fr", "ar"]) -> Register:
    arabic = len(_ARABIC_LETTER.findall(text))
    latin = len(_LATIN_LETTER.findall(text))
    # Vowel marks first: they are not word characters, so "ورّيني" would split in two.
    words = [w.lower() for w in _WORD.findall(_plain(text))]
    derja_ar, msa = _arabic_scores(words) if arabic else (0, 0)
    if arabic > latin:
        # French or English words inside an Arabic-script message: code-switching, so Derja.
        derja_ar += any(_LATIN_LETTER.search(w) and not w.isdigit() for w in words)
        # On a Tunisian platform, Arabic letters with no clue either way are read as Derja.
        return "arabic" if msa > derja_ar else "derja_arabic"
    if derja_ar:
        return "derja_arabic"  # mostly French letters, but the Derja is in Arabic script
    if not words:
        return _BY_INTERFACE[interface_language]
    derja = sum(w in DERJA_LATIN_MARKERS for w in words)
    derja += sum(bool(_ARABIZI_DIGIT_WORD.match(w)) and not w.isdigit() for w in words)
    french = sum(w in FRENCH_MARKERS for w in words)
    english = sum(w in ENGLISH_MARKERS for w in words)
    if derja >= 1 and derja >= min(french, english):
        return "derja_latin"
    if french > english:
        return "french"
    if english > french:
        return "english"
    return _BY_INTERFACE[interface_language]


# Built with Tunisian speakers' examples (7 Dec 2026). The live tests drifted to formal Arabic
# and added blessings nobody asked for, so both are named explicitly.
_DERJA_RULES = (
    "Write Tunisian Derja the way Tunisians chat when they shop online: short, friendly and "
    "simple. Never switch to Modern Standard Arabic in a Derja reply. Use the Derja word, "
    "not the formal one: نحب not أريد، شنوّة not ماذا، كيفاش not كيف، علاش not لماذا، "
    "وقتاش not متى، قدّاش not كم، وين not أين، فمّا not يوجد، ما فمّاش not لا يوجد، موش not "
    "ليس، توّا not الآن، برشا not جدا، زادة not أيضا، باش not سوف، اللي not الذي، تنجم not "
    "يمكنك، ينجم not يقدر، تحب not تبي، تستحق not تحتاج، قدّاش من قطعة not كم قطعة، فكرة "
    "not مفهوم، هاذي not هذه، متاع not الخاص ب، يعيشك not شكرا لك. "
    "Mix in the French words Tunisians use: commande (كوموند), panier, livraison, facture, "
    "prix, couleur, taille, cadeau. "
    "Never use Egyptian, Gulf, Libyan or Levantine forms such as ده، دي، كده، ايش، شلون، هيك، "
    "عايز، بدّي، تبي، تبغى، وايد. "
    "Good style: \"عسلامة! الكوموند متاعك NSJ-12 توّا في مرحلة 'Request sent'.\" "
    '"ما لقيت حتى منتوج بالكلمة هاذي. نوريك الكل؟" '
    "No blessings, wishes or compliments (like ربي يحفظك، إن شاء الله تعجبك، يا حبيبتي) unless "
    "the user wrote them first: at most a one-word greeting, then the answer. "
    "Keep page and button names in quotes exactly as written in the reference articles."
)

_INSTRUCTIONS: dict[Register, str] = {
    "derja_arabic": (
        "The user wrote in Tunisian Derja with Arabic letters. Reply in Tunisian Derja with "
        "Arabic letters. " + _DERJA_RULES
    ),
    "derja_latin": (
        "The user wrote in Tunisian Derja with Latin letters and digits (3 for ع, 7 for ح, "
        "9 for ق, 5 for خ, ch for ش). Reply the same way, in Latin letters, never in Arabic "
        "letters, for example: '3aslema! Tnajem tchouf el commande mte3ek fi \"Your orders\".' "
        "The rules below apply, spelled in Latin letters. " + _DERJA_RULES
    ),
    "arabic": (
        "The user wrote in Arabic. Reply in clear, simple Modern Standard Arabic. If the "
        "user mixes in Tunisian words, you may answer in Tunisian Derja instead."
    ),
    "french": (
        "The user wrote in French. Reply in French. If the user mixes French with Tunisian "
        "Derja, mirror that mix."
    ),
    "english": "The user wrote in English. Reply in English.",
}


def reply_instruction(register: Register) -> str:
    return (
        _INSTRUCTIONS[register]
        + " Write prices with Western digits and TND (for example 45.500 TND)."
        + " If the user switches language later, follow the language of their latest message."
    )
