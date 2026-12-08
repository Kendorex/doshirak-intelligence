"""Provider settings shared by the agent, connection status and diagnostics."""
import os
from dataclasses import dataclass, field

from openai import AsyncOpenAI

from . import config  # Load the workspace .env before reading provider settings.


def _filled(value: str) -> bool:
    return bool(value) and not any(marker in value for marker in ('*', '<', '>'))


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    api_key: str = field(repr=False)
    model: str
    display_model: str
    base_url: str
    api: str = 'responses'
    project: str | None = field(default=None, repr=False)

    @property
    def label(self) -> str:
        return 'Yandex AI Studio' if self.provider == 'yandex' else 'OpenAI-совместимый API'

    def error(self) -> str | None:
        if self.provider not in ('openai', 'yandex'):
            return 'Укажите LLM_PROVIDER=yandex или LLM_PROVIDER=openai в .env.'
        required = [('YANDEX_API_KEY', self.api_key), ('YANDEX_FOLDER_ID', self.project or '')] if self.provider == 'yandex' else [('OPENAI_API_KEY', self.api_key)]
        missing = [name for name, value in required if not _filled(value)]
        if missing:
            return f'Укажите полные значения {", ".join(missing)} в .env и перезапустите приложение. Пустые и замаскированные значения не работают.'
        if self.api not in ('responses', 'chat_completions'):
            return 'Укажите LLM_API=responses или LLM_API=chat_completions в .env.'
        return None


def get_llm_config() -> LLMConfig:
    provider = os.getenv('LLM_PROVIDER', 'openai').strip().lower()
    if provider == 'yandex':
        folder = os.getenv('YANDEX_FOLDER_ID', '').strip()
        model = os.getenv('YANDEX_MODEL', 'yandexgpt-5.1').strip() or 'yandexgpt-5.1'
        return LLMConfig(provider=provider, api_key=os.getenv('YANDEX_API_KEY', '').strip(),
                         model=f'gpt://{folder}/{model}', display_model=model,
                         base_url='https://ai.api.cloud.yandex.net/v1', project=folder)
    model = os.getenv('OPENAI_MODEL', 'gpt-4.1-mini').strip()
    return LLMConfig(provider=provider, api_key=os.getenv('OPENAI_API_KEY', '').strip(),
                     model=model, display_model=model,
                     base_url=os.getenv('OPENAI_BASE_URL') or 'https://api.openai.com/v1',
                     api=os.getenv('LLM_API', 'responses'))


def create_client(settings: LLMConfig) -> AsyncOpenAI:
    return AsyncOpenAI(api_key=settings.api_key, base_url=settings.base_url,
                       project=settings.project, timeout=60, max_retries=1)
