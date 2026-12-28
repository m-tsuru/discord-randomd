from __future__ import annotations

from typing import Any

import aiohttp
import pytest

from discord_randomd.ai import (
    AIError,
    SakuraAIClient,
    SakuraAIConfig,
    format_ask_messages,
    split_message,
)


class FakeResponse:
    def __init__(self, status: int, data: Any) -> None:
        self.status = status
        self._data = data

    async def json(self, content_type: Any = None) -> Any:
        return self._data

    async def __aenter__(self) -> FakeResponse:
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None


class FakeSession:
    def __init__(
        self,
        response: FakeResponse | None = None,
        *,
        error: Exception | None = None,
    ) -> None:
        self.closed = False
        self._response = response
        self._error = error
        self.calls: list[dict[str, Any]] = []

    def post(
        self,
        url: str,
        *,
        headers: dict[str, str],
        json: dict[str, Any],
    ) -> FakeResponse:
        self.calls.append({"url": url, "headers": headers, "json": json})
        if self._error is not None:
            raise self._error
        assert self._response is not None
        return self._response


async def test_ask_success_with_system_prompt_and_model_override() -> None:
    session = FakeSession(
        FakeResponse(
            200,
            {
                "choices": [
                    {"message": {"role": "assistant", "content": "  こんにちは！  "}}
                ]
            },
        )
    )
    client = SakuraAIClient(
        SakuraAIConfig(
            token="test-token",
            model="gpt-oss-120b",
            base_url="https://api.ai.sakura.ad.jp/v1/",
            system_prompt="簡潔に答えてください。",
        ),
        session=session,  # type: ignore[arg-type]
    )

    used_model, answer = await client.ask(
        "挨拶して", model="llm-jp-3.1-8x13b-instruct4"
    )
    assert used_model == "llm-jp-3.1-8x13b-instruct4"
    assert answer == "こんにちは！"
    assert len(session.calls) == 1
    call = session.calls[0]
    assert call["url"] == "https://api.ai.sakura.ad.jp/v1/chat/completions"
    assert call["headers"]["Authorization"] == "Bearer test-token"
    assert call["json"] == {
        "model": "llm-jp-3.1-8x13b-instruct4",
        "messages": [
            {"role": "system", "content": "簡潔に答えてください。"},
            {"role": "user", "content": "挨拶して"},
        ],
    }


async def test_ask_uses_default_model_when_none() -> None:
    session = FakeSession(
        FakeResponse(
            200,
            {"choices": [{"message": {"content": "42"}}]},
        )
    )
    client = SakuraAIClient(
        SakuraAIConfig(token="tok"),
        session=session,  # type: ignore[arg-type]
    )
    used_model, answer = await client.ask("答えは？")
    assert used_model == "gpt-oss-120b"
    assert answer == "42"
    assert session.calls[0]["json"]["messages"] == [
        {"role": "user", "content": "答えは？"}
    ]


@pytest.mark.parametrize(
    ("status", "body", "expected_substr"),
    [
        (401, {"error": {"message": "Unauthorized"}}, "認証に失敗"),
        (429, {"error": {"message": "Too many requests"}}, "レート制限"),
        (400, {"error": {"message": "Invalid model"}}, "Invalid model"),
        (500, None, "HTTP 500"),
    ],
)
async def test_ask_http_errors(
    status: int, body: Any, expected_substr: str
) -> None:
    session = FakeSession(FakeResponse(status, body))
    client = SakuraAIClient(
        SakuraAIConfig(token="tok"),
        session=session,  # type: ignore[arg-type]
    )
    with pytest.raises(AIError, match=expected_substr):
        await client.ask("テスト")


async def test_ask_timeout_and_network_and_empty_errors() -> None:
    timeout_client = SakuraAIClient(
        SakuraAIConfig(token="tok"),
        session=FakeSession(error=TimeoutError()),  # type: ignore[arg-type]
    )
    with pytest.raises(AIError, match="タイムアウト"):
        await timeout_client.ask("テスト")

    net_client = SakuraAIClient(
        SakuraAIConfig(token="tok"),
        session=FakeSession(error=aiohttp.ClientConnectionError("boom")),  # type: ignore[arg-type]
    )
    with pytest.raises(AIError, match="接続に失敗"):
        await net_client.ask("テスト")

    empty_client = SakuraAIClient(
        SakuraAIConfig(token="tok"),
        session=FakeSession(FakeResponse(200, {"choices": []})),  # type: ignore[arg-type]
    )
    with pytest.raises(AIError, match="質問内容"):
        await empty_client.ask("   ")
    with pytest.raises(AIError, match="回答を取得できません"):
        await empty_client.ask("テスト")


def test_split_and_format_ask_messages() -> None:
    short = format_ask_messages("Python とは？", "プログラミング言語です。", model="gpt-oss-120b")
    assert short == [
        "> Python とは？\n\nプログラミング言語です。\n-# model: gpt-oss-120b"
    ]

    long_answer = "\n".join(f"line {i}: " + "あ" * 80 for i in range(40))
    chunks = format_ask_messages("長文テスト", long_answer, model="gpt-oss-120b", max_length=500)
    assert len(chunks) > 1
    assert all(len(c) <= 500 for c in chunks)
    assert chunks[0].startswith("> 長文テスト\n\n")
    assert chunks[-1].endswith("-# model: gpt-oss-120b")

    hard = split_message("x" * 120, max_length=50)
    assert hard == ["x" * 50, "x" * 50, "x" * 20]
