import asyncio
from datetime import datetime
from decimal import Decimal
from urllib.parse import urlparse

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from openai import APIConnectionError, APIStatusError, AuthenticationError, RateLimitError
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import agent, store
from .bank import MAX_BYTES, money, parse_statement
from .config import ROOT, TIMEZONE
from .groceries import CATALOG_SCOPE, MCP_URL, SOURCE_NAME
from .finance import snapshot
from .llm import get_llm_config

app = FastAPI(title='Доширак Intelligence', docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['localhost', '127.0.0.1', '[::1]', 'testserver'])
locks: dict[str, asyncio.Lock] = {}


@app.middleware('http')
async def local_session(request: Request, call_next):
    if request.url.path.startswith('/api/'):
        origin = request.headers.get('origin')
        if request.method != 'GET' and origin and urlparse(origin).netloc != request.headers.get('host'):
            return JSONResponse({'detail': 'Запрос с другого сайта отклонён.'}, status_code=403)
        session_id, data, created = store.load(request.cookies.get('doshirak_session'))
        request.state.session_id, request.state.data = session_id, data
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        if created:
            response.set_cookie('doshirak_session', session_id, httponly=True, samesite='strict', max_age=60 * 60 * 24 * 90)
    else:
        response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['Content-Security-Policy'] = "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    return response


def finances(data):
    statement = store.get_statement(data)
    if statement is None:
        raise HTTPException(422, 'Загрузите выписку Т-Банка в CSV или XLSX.')
    return snapshot(statement, data['balance'], data['scholarship'], datetime.now(TIMEZONE).date(), data.get('reserve', 0))


def dashboard(data):
    llm = get_llm_config()
    finance = finances(data) if data['statement'] else None
    menu = data['menu']
    if menu and (menu.get('menu_version') != 3 or finance and menu['checked_at'][:10] != finance['today']):
        menu = None
    return {'finance': finance,
            'settings': {k: data.get(k, 0) for k in ('balance', 'scholarship', 'address', 'reserve')},
            'history': data['history'], 'menu': menu,
            'integrations': {'llm_configured': llm.error() is None, 'model': llm.display_model,
                             'provider': llm.label, 'configuration_error': llm.error(),
                             'catalog_source': SOURCE_NAME, 'catalog_scope': CATALOG_SCOPE, 'catalog_url': MCP_URL}}


class Settings(BaseModel):
    balance: Decimal = Field(ge=0, le=100_000_000, decimal_places=2)
    scholarship: Decimal = Field(default=Decimal('10000'), ge=0, le=1_000_000, decimal_places=2)
    address: str = Field(default='', max_length=250)
    reserve: Decimal = Field(default=Decimal('0'), ge=0, le=100_000_000, decimal_places=2)


class Chat(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


@app.get('/')
def index():
    return FileResponse(ROOT / 'static' / 'index.html')


@app.get('/api/dashboard')
def get_dashboard(request: Request):
    return dashboard(request.state.data)


@app.put('/api/settings')
async def update_settings(payload: Settings, request: Request):
    if payload.reserve > payload.balance:
        raise HTTPException(422, 'Резерв не может быть больше остатка.')
    session_id = request.state.session_id
    lock = locks.setdefault(session_id, asyncio.Lock())
    if lock.locked():
        raise HTTPException(409, 'Дождитесь ответа агента перед изменением данных.')
    async with lock:
        _, data, _ = store.load(session_id)
        data.update(balance=money(payload.balance), scholarship=money(payload.scholarship), address=payload.address.strip(), reserve=money(payload.reserve))
        data['menu'] = None
        store.save(session_id, data)
        return dashboard(data)


@app.post('/api/statement')
async def upload_statement(request: Request, file: UploadFile = File(...)):
    session_id = request.state.session_id
    lock = locks.setdefault(session_id, asyncio.Lock())
    if lock.locked():
        raise HTTPException(409, 'Дождитесь ответа агента перед заменой выписки.')
    async with lock:
        raw = await file.read(MAX_BYTES + 1)
        try:
            statement = await asyncio.to_thread(parse_statement, raw, file.filename or '')
        except Exception as exc:
            detail = str(exc) if isinstance(exc, ValueError) else 'Не удалось прочитать файл. Проверьте формат CSV или XLSX.'
            raise HTTPException(422, detail) from exc
        finally:
            await file.close()
        _, data, _ = store.load(session_id)
        data.update(statement=statement.to_dict(), history=[], menu=None)
        store.save(session_id, data)
        return dashboard(data)


async def respond(request: Request, message: str, menu: bool):
    session_id = request.state.session_id
    lock = locks.setdefault(session_id, asyncio.Lock())
    if lock.locked():
        raise HTTPException(409, 'Агент уже обрабатывает запрос. Дождитесь ответа.')
    async with lock:
        _, data, _ = store.load(session_id)
        finance = finances(data)
        try:
            async with asyncio.timeout(240):
                output, calls = await agent.run_agent(finance, data['address'], message, data['history'], menu,
                                                      statement=store.get_statement(data))
        except agent.IntegrationError as exc:
            raise HTTPException(422, str(exc)) from exc
        except AuthenticationError as exc:
            key_name = 'YANDEX_API_KEY и YANDEX_FOLDER_ID' if get_llm_config().provider == 'yandex' else 'OPENAI_API_KEY'
            raise HTTPException(502, f'LLM отклонил авторизацию. Проверьте {key_name} в .env.') from exc
        except RateLimitError as exc:
            raise HTTPException(429, 'Достигнут лимит LLM API. Проверьте баланс API-аккаунта и повторите позже.') from exc
        except (APIConnectionError, TimeoutError) as exc:
            raise HTTPException(504, 'Не удалось дождаться LLM или каталога. Проверьте сеть и повторите запрос.') from exc
        except APIStatusError as exc:
            raise HTTPException(502, f'LLM API вернул ошибку {exc.status_code}. Проверьте модель и настройки провайдера.') from exc
        except Exception as exc:
            raise HTTPException(502, 'Агент не смог завершить запрос. Проверьте поддержку инструментов и структурированного вывода у модели.') from exc
        if menu:
            data['menu'] = output
        else:
            data['history'].extend([{'role': 'user', 'content': message},
                                    {'role': 'assistant', 'content': output, 'context_signature':agent.context_signature(finance)}])
            data['history'] = data['history'][-24:]
        store.save(session_id, data)
        return {'menu' if menu else 'reply': output, 'tools': calls}


@app.post('/api/chat')
async def chat(payload: Chat, request: Request):
    if not payload.message.strip():
        raise HTTPException(422, 'Напишите сообщение.')
    return await respond(request, payload.message.strip(), False)


@app.post('/api/menu')
async def menu(request: Request):
    return await respond(request, 'Составь экономное меню на все оставшиеся дни до стипендии и корзину по актуальным ценам моего магазина.', True)


app.mount('/static', StaticFiles(directory=ROOT / 'static'), name='static')
