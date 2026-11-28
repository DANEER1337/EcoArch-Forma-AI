"""OpenRouter configuration and credentials kept in this server process only."""

from dataclasses import dataclass, field
import os
import re

import httpx


OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
QWEN_MODELS = {
    "qwen/qwen3.5-flash-02-23": "Qwen3.5 Flash",
    "qwen/qwen3.8-flash": "Qwen3.8 Flash",
}
DEFAULT_MODEL = "qwen/qwen3.8-flash"


@dataclass(frozen=True)
class ProviderConfig:
    provider: str
    label: str
    base_url: str = field(repr=False)
    photo_model: str
    text_model: str
    key: str = field(default="", repr=False)

    @property
    def completion_url(self) -> str:
        return OPENROUTER_BASE_URL + "/chat/completions"

    @property
    def validation_url(self) -> str:
        return OPENROUTER_BASE_URL + "/key"


_runtime: ProviderConfig | None = None


def _model(value: str) -> str:
    if not isinstance(value, str) or value.strip() not in QWEN_MODELS:
        raise ValueError("Выберите Qwen3.5 Flash или Qwen3.8 Flash.")
    return value.strip()


def make_config(
    provider: str = "openrouter", *, key: str = "", base_url: str | None = None,
    photo_model: str | None = None, text_model: str | None = None,
) -> ProviderConfig:
    if not isinstance(provider, str) or provider.strip().lower() != "openrouter":
        raise ValueError("EcoArch использует OpenRouter. Выберите модель Qwen.")
    if base_url is not None and (
        not isinstance(base_url, str)
        or base_url.strip().rstrip("/") != OPENROUTER_BASE_URL
    ):
        raise ValueError("EcoArch использует официальный адрес API OpenRouter.")
    if not isinstance(key, str):
        raise ValueError("Проверьте ключ OpenRouter.")
    key = key.strip()
    if key and (len(key) > 2048 or any(ord(c) < 33 or ord(c) > 126 for c in key)):
        raise ValueError("Ключ должен быть одной строкой без пробелов и управляющих символов.")
    selected = photo_model if photo_model is not None else text_model
    photo = _model(selected if selected is not None else DEFAULT_MODEL)
    text = _model(text_model if text_model is not None else photo)
    if key and any(key in public for public in (
        "openrouter", "OpenRouter", OPENROUTER_BASE_URL, photo, text,
        QWEN_MODELS[photo], QWEN_MODELS[text],
    )):
        raise ValueError("Вводите ключ OpenRouter только в скрытом поле.")
    return ProviderConfig(
        provider="openrouter", label="OpenRouter", base_url=OPENROUTER_BASE_URL,
        photo_model=photo, text_model=text, key=key,
    )


def _checked_config(config: ProviderConfig) -> ProviderConfig:
    if not isinstance(config, ProviderConfig):
        raise ValueError("Перезапустите EcoArch и выберите модель Qwen.")
    return make_config(
        config.provider, key=config.key, base_url=config.base_url,
        photo_model=config.photo_model, text_model=config.text_model,
    )


def configure_runtime(config: ProviderConfig | None) -> None:
    """Install a process-only choice. An empty key explicitly disables AI."""
    global _runtime
    _runtime = _checked_config(config) if config is not None else None


def get_config() -> ProviderConfig:
    if _runtime is not None:
        return _runtime
    # Optional compatibility for a manual server launch. The launcher keeps new
    # credentials in memory and never writes them to the environment or a file.
    return make_config(key=os.getenv("OPENROUTER_API_KEY", ""))


def validate_api_key(config: ProviderConfig) -> None:
    """Check OpenRouter authentication without a billable model request."""
    checked = _checked_config(config)
    key = checked.key
    if not key:
        raise ValueError("Введите ключ OpenRouter или запустите без ИИ.")
    if not re.fullmatch(r"sk-or-v1-[A-Za-z0-9_-]{16,240}", key):
        raise ValueError("Проверьте формат ключа OpenRouter.")
    try:
        with httpx.Client(timeout=12, follow_redirects=False) as client:
            response = client.get(checked.validation_url, headers={"Authorization": f"Bearer {key}"})
            response.raise_for_status()
            account_key = response.json()["data"]
            if not isinstance(account_key, dict):
                raise ValueError
            if account_key.get("is_management_key") or account_key.get("is_provisioning_key"):
                raise ValueError("management-key")
    except httpx.HTTPStatusError as error:
        if error.response.status_code in {401, 403}:
            raise ValueError("OpenRouter не принял ключ. Проверьте его и доступ к API.") from None
        if 300 <= error.response.status_code < 400:
            raise ValueError("OpenRouter перенаправил запрос. Повторите проверку позже.") from None
        raise ValueError("OpenRouter временно не может проверить ключ.") from None
    except (httpx.RequestError, ValueError, KeyError, TypeError) as error:
        if error.args == ("management-key",):
            raise ValueError("Используйте обычный ключ OpenRouter для запросов к моделям.") from None
        raise ValueError("Не удалось проверить ключ OpenRouter. Проверьте интернет и доступ к API.") from None


def completion_payload(config: ProviderConfig, payload: dict) -> dict:
    """Keep OpenRouter options and reject models outside the Qwen selection."""
    _checked_config(config)
    adapted = dict(payload)
    adapted["model"] = _model(adapted.get("model"))
    return adapted
