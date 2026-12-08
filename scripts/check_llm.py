"""Make live provider requests without sending any bank data."""
import asyncio
import sys
from datetime import datetime
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agents import Agent, RunConfig, Runner, function_tool, set_tracing_disabled
from openai import APIConnectionError, APIStatusError

from app.agent import MenuPlan, build_model
from app.config import TIMEZONE
from app.llm import create_client, get_llm_config


async def check():
    settings = get_llm_config()
    if error := settings.error():
        raise SystemExit(error)
    set_tracing_disabled(True)
    started = perf_counter()

    @function_tool
    def current_date() -> str:
        """Текущая дата для проверки вызова инструментов, без банковских данных."""
        return datetime.now(TIMEZONE).date().isoformat()

    async with create_client(settings) as client:
        model = build_model(client, settings)
        run_config = RunConfig(tracing_disabled=True)
        result = await Runner.run(Agent(name='Проверка соединения', model=model, tools=[current_date],
            instructions='Обязательно вызови current_date и коротко сообщи возвращённую дату.'),
            input='Проверь текущую дату инструментом.', max_turns=4, run_config=run_config)
        if not any(item.type == 'tool_call_output_item' for item in result.new_items):
            raise SystemExit('Модель ответила, но не вызвала инструмент. Проверьте поддержку Function Calling.')
        structured = await Runner.run(Agent(name='Проверка формата', model=model, output_type=MenuPlan,
            instructions='Это техническая проверка JSON-схемы, не меню пользователя. Верни переданную дату в explanation, а days оставь пустым массивом. Не добавляй товары или блюда.'),
            input=datetime.now(TIMEZONE).date().isoformat(), max_turns=1, run_config=run_config)
        if (datetime.now(TIMEZONE).date().isoformat() not in structured.final_output.explanation
                or structured.final_output.days):
            raise SystemExit('Структурированный ответ не прошёл проверку схемы меню.')
        print(f'{settings.label}: tools and menu JSON schema OK; {perf_counter() - started:.1f}s. No bank data sent.')


if __name__ == '__main__':
    try:
        asyncio.run(check())
    except APIStatusError as exc:
        raise SystemExit(f'Provider HTTP error {exc.status_code}. Check credentials, project permissions, model and billing.') from None
    except APIConnectionError:
        raise SystemExit('Connection failed. Check network and provider availability.') from None
