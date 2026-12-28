from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import aiohttp

DEFAULT_SAKURA_AI_BASE_URL = "https://api.ai.sakura.ad.jp/v1"
DEFAULT_SAKURA_AI_MODEL = "gpt-oss-120b"
DEFAULT_TIMEOUT_SECONDS = 60.0
DISCORD_MAX_MESSAGE_LENGTH = 2000


class AIError(RuntimeError):
    """Error raised when querying Sakura AI Engine fails."""


@dataclass(frozen=True)
class SakuraAIConfig:
    token: str
    model: str = DEFAULT_SAKURA_AI_MODEL
    base_url: str = DEFAULT_SAKURA_AI_BASE_URL
    system_prompt: str | None = None
    timeout: float = DEFAULT_TIMEOUT_SECONDS


class SakuraAIClient:
    """Async client for Sakura AI Engine's OpenAI-compatible Chat Completions API."""

    def __init__(
        self,
        config: SakuraAIConfig,
        *,
        session: aiohttp.ClientSession | None = None,
    ) -> None:
        self._config = config
        self._session = session
        self._owns_session = session is None

    @property
    def default_model(self) -> str:
        return self._config.model

    def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=self._config.timeout)
            self._session = aiohttp.ClientSession(timeout=timeout)
            self._owns_session = True
        return self._session

    async def close(self) -> None:
        if self._owns_session and self._session is not None and not self._session.closed:
            await self._session.close()

    async def ask(
        self,
        prompt: str,
        *,
        model: str | None = None,
    ) -> tuple[str, str]:
        """Send a single-turn prompt and return (used_model, answer_text)."""
        cleaned_prompt = prompt.strip()
        if not cleaned_prompt:
            raise AIError("質問内容を入力してください。")

        used_model = (model or "").strip() or self._config.model
        messages: list[dict[str, str]] = []
        if self._config.system_prompt:
            messages.append(
                {"role": "system", "content": self._config.system_prompt}
            )
        messages.append({"role": "user", "content": cleaned_prompt})

        url = f"{self._config.base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._config.token}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": used_model,
            "messages": messages,
        }

        session = self._get_session()
        try:
            async with session.post(url, headers=headers, json=payload) as resp:
                data = await self._read_json(resp)
                if resp.status >= 400:
                    raise self._build_http_error(resp.status, data)
        except AIError:
            raise
        except TimeoutError as exc:
            raise AIError(
                "さくらの AI Engine からの応答がタイムアウトしました。時間をおいて再度お試しください。"
            ) from exc
        except aiohttp.ClientError as exc:
            raise AIError(
                "さくらの AI Engine への接続に失敗しました。ネットワークや設定を確認してください。"
            ) from exc

        answer = self._extract_content(data)
        return used_model, answer

    @staticmethod
    async def _read_json(resp: aiohttp.ClientResponse) -> Any:
        try:
            return await resp.json(content_type=None)
        except Exception:
            return None

    @staticmethod
    def _build_http_error(status: int, data: Any) -> AIError:
        detail = ""
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict) and isinstance(err.get("message"), str):
                detail = err["message"].strip()
            elif isinstance(err, str):
                detail = err.strip()
            elif isinstance(data.get("detail"), str):
                detail = data["detail"].strip()

        if status in (401, 403):
            return AIError(
                "さくらの AI Engine の認証に失敗しました。`SAKURA_AI_TOKEN` を確認してください。"
            )
        if status == 429:
            return AIError(
                "さくらの AI Engine のレート制限または利用上限に達しました。時間をおいて再度お試しください。"
            )
        if detail:
            return AIError(
                f"さくらの AI Engine でエラーが発生しました (HTTP {status}): {detail}"
            )
        return AIError(f"さくらの AI Engine でエラーが発生しました (HTTP {status})。")

    @staticmethod
    def _extract_content(data: Any) -> str:
        if not isinstance(data, dict):
            raise AIError("さくらの AI Engine から不正なレスポンスが返されました。")
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise AIError("さくらの AI Engine から回答を取得できませんでした。")
        first = choices[0]
        if not isinstance(first, dict):
            raise AIError("さくらの AI Engine から不正なレスポンスが返されました。")
        message = first.get("message")
        if not isinstance(message, dict):
            raise AIError("さくらの AI Engine から回答を取得できませんでした。")
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise AIError("さくらの AI Engine から空の回答が返されました。")
        return content.strip()


def split_message(
    text: str,
    *,
    max_length: int = DISCORD_MAX_MESSAGE_LENGTH,
) -> list[str]:
    """Split text into chunks of at most `max_length` characters."""
    if len(text) <= max_length:
        return [text]

    chunks: list[str] = []
    remaining = text
    while len(remaining) > max_length:
        window = remaining[:max_length]
        split_at = window.rfind("\n")
        if split_at <= max_length // 4:
            split_at = window.rfind(" ")
        if split_at <= max_length // 4:
            split_at = max_length

        chunk = remaining[:split_at].rstrip()
        if not chunk:
            chunk = remaining[:max_length]
            split_at = max_length
        chunks.append(chunk)
        remaining = remaining[split_at:].lstrip("\n")

    if remaining:
        chunks.append(remaining)

    return chunks


def format_ask_messages(
    prompt: str,
    answer: str,
    *,
    model: str,
    max_length: int = DISCORD_MAX_MESSAGE_LENGTH,
) -> list[str]:
    """Format an /ask response with quoted prompt, answer, and model footer."""
    cleaned_prompt = prompt.strip()
    if len(cleaned_prompt) > 300:
        cleaned_prompt = cleaned_prompt[:297] + "..."
    quoted_prompt = "\n".join(f"> {line}" for line in cleaned_prompt.splitlines())
    footer = f"-# model: {model}"
    full_text = f"{quoted_prompt}\n\n{answer.strip()}\n{footer}"
    return split_message(full_text, max_length=max_length)
