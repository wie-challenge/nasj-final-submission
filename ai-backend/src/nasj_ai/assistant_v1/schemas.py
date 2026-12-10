from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    SecretStr,
    StringConstraints,
    model_validator,
)

Persona = Literal[
    "PLATFORM_ADMIN",
    "NASJ_OPERATOR",
    "NASJ_COORDINATOR",
    "NASJ_FINANCE",
    "BUYER_REPRESENTATIVE",
    "ASSOCIATION_COORDINATOR",
    # A woman artisan with her own login (linked to her profile by her association).
    "ARTISAN",
]

# Values the worker may put in the `done` event's `provider` field. The website
# contract (packages/contracts/src/assistant.ts) must accept exactly these.
DoneProvider = Literal["fake", "ollama", "primary", "fallback"]

# Read tools on the website's internal MCP endpoint. Must equal assistantToolNames in
# packages/contracts/src/assistant.ts (the `status` event may only name these).
ToolName = Literal[
    "search_products",
    "get_my_cart",
    "list_my_orders",
    "get_order",
    "list_my_notifications",
    # Buyers only; run by the worker itself (images.py), the image is stored by the website.
    "draw_gift_idea",
    # Agent mode, companies and associations: check and propose; the user confirms each one
    # in the widget.
    "propose_cart_quantity",
    "propose_cancel_order",
    "propose_custom_request",
    "propose_checkout",
    "propose_order_step",
    "propose_open_page",
    # Work views for associations and NASJ staff: counts and summaries, no personal data.
    "get_my_work",
    "list_my_products",
    "get_artisanes_summary",
    "list_payments_to_check",
    "list_products_to_review",
    "list_organizations_to_review",
    # A woman artisan: her own orders and pay; in agent mode she can also accept, decline or
    # finish her part, and ask NASJ for help (each one a card she confirms).
    "get_my_artisane_work",
    "propose_my_work_step",
    "propose_help_request",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ChatMessage(StrictModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


# A file the user attached to the last message, stored by the website for 24 hours.
UploadId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]{20,40}$")]


class AttachmentRef(StrictModel):
    id: UploadId


class Attachment(StrictModel):
    id: UploadId
    kind: Literal["image", "pdf"]
    # Chosen by the user: shown to the model only as quoted data, never as an instruction.
    name: str = Field(min_length=1, max_length=120)


class Chat(StrictModel):
    language: Literal["en", "fr", "ar"]
    messages: list[ChatMessage] = Field(min_length=1, max_length=10)
    attachments: list[AttachmentRef] | None = Field(default=None, max_length=3)

    @model_validator(mode="after")
    def bounded_history(self) -> "Chat":
        if self.messages[-1].role != "user":
            raise ValueError("End with a user message")
        if sum(len(m.content) for m in self.messages) > 16000:
            raise ValueError("History too large")
        return self


class ChatRequest(StrictModel):
    version: Literal[1]
    requestId: UUID
    deadline: int = Field(strict=True, gt=0)
    personas: list[Persona] = Field(max_length=6)
    chat: Chat
    # Signed by the website for this request only; passed back to the MCP endpoint, never
    # logged or shown to the model. Absent when the website has tools switched off.
    toolToken: SecretStr | None = Field(default=None, min_length=20, max_length=2048)
    # Checked by the website: this user's own unexpired files, also listed in the token.
    attachments: list[Attachment] | None = Field(default=None, max_length=3)
    # What the worker read from the attachments (attachments.py); never taken from the request.
    _file_notes: str = PrivateAttr(default="")

    @property
    def file_notes(self) -> str:
        return self._file_notes

    def with_file_notes(self, notes: str) -> "ChatRequest":
        copy = self.model_copy()
        copy._file_notes = notes
        return copy
