from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ChatSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NASJ_CHAT_", env_file=".env", extra="ignore")
    amqp_url: SecretStr
    provider: Literal["fake", "ollama", "openai_compatible"] = "fake"
    ollama_url: str = "http://127.0.0.1:11434"
    api_base_url: str = "https://integrate.api.nvidia.com/v1"
    approved_api_hosts: tuple[str, ...] = (
        "integrate.api.nvidia.com",
        "api.openai.com",
        "api.groq.com",
    )
    api_key: SecretStr | None = None
    model: str = ""
    # Second model on the same OpenAI-compatible endpoint; empty disables fallback.
    fallback_model: str = ""
    # Nemotron and other reasoning models otherwise spend the token budget on hidden
    # reasoning and return empty content. Sent as chat_template_kwargs.enable_thinking.
    disable_thinking: bool = True
    # Time allowed for the first token before moving to the next model.
    primary_first_token_seconds: float = Field(default=20, ge=1, le=50)
    fallback_first_token_seconds: float = Field(default=15, ge=1, le=50)
    provider_timeout_seconds: float = Field(default=55, ge=1, le=55)
    max_output_tokens: int = Field(default=512, ge=1, le=2048)
    max_history_messages: int = Field(default=6, ge=1, le=10)
    max_requests_per_minute: int = Field(default=20, ge=1, le=1000)
    max_requests_per_day: int = Field(default=500, ge=1, le=100000)
    max_daily_output_chars: int = Field(default=500000, ge=1000, le=10000000)
    max_daily_spend_usd: float = Field(default=1.0, ge=0.0, le=1000.0)
    input_cost_per_1m_tokens_usd: float = Field(default=0.0, ge=0.0, le=1000.0)
    output_cost_per_1m_tokens_usd: float = Field(default=0.0, ge=0.0, le=1000.0)
    quota_state_path: Path | None = None
    # The website's internal MCP endpoint, for example http://127.0.0.1:3001/internal/mcp.
    # Empty: no tools, even when a request carries a tool token.
    tools_url: str = ""
    tool_timeout_seconds: float = Field(default=10, ge=1, le=20)
    max_tool_rounds: int = Field(default=4, ge=1, le=6)
    # Per model tier; two tiers plus the tool list stay under the website's 10 calls.
    max_tool_calls: int = Field(default=4, ge=1, le=4)
    # Reading attached photos and PDFs (attachments.py): a vision model turns each file into
    # data for the answering model. Same endpoint and key; empty disables file reading.
    vision_model: str = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    vision_fallback_model: str = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"
    vision_timeout_seconds: float = Field(default=20, ge=3, le=40)
    # Voice input (voice.py): ElevenLabs Scribe first (best on Tunisian Derja, tested 6 Dec),
    # then Nemotron Omni on the NVIDIA key (good English, poor Derja). Audio is never stored.
    elevenlabs_api_key: SecretStr | None = None
    elevenlabs_stt_model: str = "scribe_v2"  # scribe_v3 rewrote Derja into formal Arabic
    voice_fallback_model: str = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"
    voice_timeout_seconds: float = Field(default=10, ge=2, le=15)
    # Spend cap: audio seconds per UTC day across all users, both providers.
    max_daily_voice_seconds: int = Field(default=3600, ge=60, le=360000)
    # Reading answers aloud (speech.py): ElevenLabs only (the NVIDIA key has no TTS model).
    # Flash v2.5 speaks Arabic and costs 0.5 credit per character (checked 9 Dec). The voice
    # must be a default voice on the free plan; default voices end on 31 Dec 2026.
    elevenlabs_tts_model: str = "eleven_flash_v2_5"
    elevenlabs_voice_id: str = Field(
        default="EXAVITQu4vr4xnSDxMaL", pattern=r"^[A-Za-z0-9]{10,40}$"
    )
    speech_timeout_seconds: float = Field(default=20, ge=3, le=25)
    # Spend cap: characters read aloud per UTC day across all users (cached replays are free).
    max_daily_speech_chars: int = Field(default=8000, ge=100, le=1000000)
    # Gift idea images (images.py), buyers only: a safety model checks the description, then
    # FLUX.2 Klein draws it. Same NVIDIA key. Empty image_url disables the tool.
    image_url: str = "https://ai.api.nvidia.com/v1/genai/black-forest-labs/flux.2-klein-4b"
    image_safety_model: str = "nvidia/llama-3.1-nemotron-safety-guard-8b-v3"
    # Each step has its own limit; past it the tool answers UNAVAILABLE (fails closed).
    # 6 Dec night: the safety check took 0.8 s normally but 30 s under load, FLUX 5-11 s
    # normally but 26 s under load. Safety + image + saving (tool_timeout_seconds) must fit
    # in tool_round_seconds, or the router would drop the main model mid-drawing.
    image_safety_timeout_seconds: float = Field(default=6, ge=1, le=20)
    image_timeout_seconds: float = Field(default=22, ge=5, le=45)
    # How long the router waits for the next event while tools run (router.py).
    tool_round_seconds: float = Field(default=40, ge=10, le=55)
    # Spend cap: images per UTC day across all users (the website allows 5 per user per day).
    max_daily_images: int = Field(default=100, ge=1, le=10000)

    @model_validator(mode="after")
    def validate_provider(self) -> "ChatSettings":
        from urllib.parse import urlparse

        if urlparse(self.amqp_url.get_secret_value()).scheme not in ("amqp", "amqps"):
            raise ValueError("Use a private AMQP URL")
        url = urlparse(self.ollama_url)
        if (
            url.scheme not in ("http", "https")
            or not url.hostname
            or url.username
            or url.password
            or url.query
            or url.fragment
            or url.path not in ("", "/")
        ):
            raise ValueError("Use one private Ollama HTTP(S) origin")
        api_url = urlparse(self.api_base_url)
        if (
            api_url.scheme != "https"
            or not api_url.hostname
            or api_url.username
            or api_url.password
            or api_url.query
            or api_url.fragment
        ):
            raise ValueError("Use one clean HTTPS origin for NASJ_CHAT_API_BASE_URL")
        if self.tools_url:
            tools = urlparse(self.tools_url)
            if (
                tools.scheme not in ("http", "https")
                or not tools.hostname
                or tools.username
                or tools.password
                or tools.query
                or tools.fragment
                or tools.path != "/internal/mcp"
            ):
                raise ValueError("NASJ_CHAT_TOOLS_URL must be the website's /internal/mcp URL")
        if self.image_url:
            image = urlparse(self.image_url)
            if (
                image.scheme != "https"
                or image.hostname != "ai.api.nvidia.com"
                or image.username
                or image.password
                or image.query
                or image.fragment
            ):
                raise ValueError("NASJ_CHAT_IMAGE_URL must be an https://ai.api.nvidia.com URL")
        drawing = self.image_safety_timeout_seconds + self.image_timeout_seconds
        drawing += self.tool_timeout_seconds  # saving the image on the website
        if drawing > self.tool_round_seconds:
            raise ValueError(
                "NASJ_CHAT_IMAGE_SAFETY_TIMEOUT_SECONDS + NASJ_CHAT_IMAGE_TIMEOUT_SECONDS + "
                "NASJ_CHAT_TOOL_TIMEOUT_SECONDS must fit in NASJ_CHAT_TOOL_ROUND_SECONDS"
            )
        if self.tool_round_seconds >= self.provider_timeout_seconds:
            raise ValueError("NASJ_CHAT_TOOL_ROUND_SECONDS must be below the whole answer's limit")
        if self.provider == "ollama" and not self.model.strip():
            raise ValueError("Configure NASJ_CHAT_MODEL for the available hardware")
        if self.provider == "openai_compatible":
            if api_url.hostname not in self.approved_api_hosts:
                raise ValueError("NASJ_CHAT_API_BASE_URL host is not in approved_api_hosts")
            if not self.model.strip():
                raise ValueError("Configure NASJ_CHAT_MODEL for the external provider")
            if self.fallback_model.strip() == self.model.strip():
                raise ValueError("NASJ_CHAT_FALLBACK_MODEL must differ from NASJ_CHAT_MODEL")
            if self.api_key is None or not self.api_key.get_secret_value().strip():
                raise ValueError("Configure NASJ_CHAT_API_KEY for the external provider")
        return self
