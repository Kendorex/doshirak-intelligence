import asyncio
import json
from types import SimpleNamespace

import httpx2
import pytest
from agents import OpenAIResponsesModel
from openai import AsyncOpenAI

from app import agent
from app.llm import create_client, get_llm_config


@pytest.fixture
def yandex(monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'yandex')
    monkeypatch.setenv('YANDEX_API_KEY', 'unit-test-key')
    monkeypatch.setenv('YANDEX_FOLDER_ID', 'unit-test-folder')
    monkeypatch.setenv('YANDEX_MODEL', 'yandexgpt-5.1')


def test_yandex_uri_project_and_api_selection(yandex, monkeypatch):
    # Stale settings for another provider must not override Yandex's endpoint/model.
    monkeypatch.setenv('OPENAI_BASE_URL', 'https://other.invalid/v1')
    monkeypatch.setenv('OPENAI_MODEL', 'other-model')
    monkeypatch.setenv('LLM_API', 'chat_completions')
    settings = get_llm_config()
    assert settings.error() is None
    assert settings.model == 'gpt://unit-test-folder/yandexgpt-5.1'
    assert settings.base_url == 'https://ai.api.cloud.yandex.net/v1'
    assert settings.project == 'unit-test-folder'
    assert settings.api == 'responses'
    assert 'unit-test-key' not in repr(settings)

    async def check():
        async with create_client(settings) as client:
            assert client.project == settings.project
            assert isinstance(agent.build_model(client, settings), OpenAIResponsesModel)
    asyncio.run(check())


@pytest.mark.parametrize('name,value', [('YANDEX_API_KEY',''),('YANDEX_API_KEY','A***U'),('YANDEX_FOLDER_ID','b***m')])
def test_incomplete_credentials_never_count_as_connected(yandex, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    assert name in get_llm_config().error()
    assert not agent.configured()


def response(output, number):
    return {'id': f'resp_{number}', 'object': 'response', 'created_at': 1_790_000_000,
            'status': 'completed', 'model': 'gpt://unit-test-folder/yandexgpt-5.1',
            'output': output, 'parallel_tool_calls': False, 'tool_choice': 'auto', 'tools': [],
            'usage': {'input_tokens': 10, 'output_tokens': 5, 'total_tokens': 15}}


def text_output(text, number):
    return [{'id': f'msg_{number}', 'type': 'message', 'role': 'assistant', 'status': 'completed',
             'content': [{'type': 'output_text', 'text': text, 'annotations': []}]}]


def sdk_client(monkeypatch, outputs, requests):
    def handle(request):
        requests.append(request)
        body = response(outputs[len(requests) - 1], len(requests))
        return httpx2.Response(200, json=body)

    def create(settings):
        return AsyncOpenAI(api_key=settings.api_key, base_url=settings.base_url, project=settings.project,
                           http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handle)), max_retries=0)
    monkeypatch.setattr(agent, 'create_client', create)


def finance():
    return {'balance':10000,'reserve':0,'food_budget':10000,'days_left':1,'next_scholarship':'2026-12-25',
            'history_start':'2026-09-07','history_end':'2026-12-05','history_days':90,
            'categories':[{'name':'Рестораны','amount':268800}]}


def test_actual_agents_sdk_executes_tool_cycle_with_yandex_headers(yandex, monkeypatch):
    requests = []
    outputs = [[{'type':'function_call', 'id':'fc_1', 'call_id':'call_1', 'name':'financial_snapshot',
                 'arguments':'{}', 'status':'completed'}], text_output('Расчёт получен.', 2),
               text_output(json.dumps({'commentary':'Расчёт получен.','fact_ids':[]}),3)]
    sdk_client(monkeypatch, outputs, requests)
    reply, calls = asyncio.run(agent.run_agent(finance(), '', 'Проверь бюджет', []))
    assert reply == 'Расчёт получен.'
    assert calls == ['Расчёт бюджета']
    assert len(requests) == 3
    for request in requests:
        assert str(request.url) == 'https://ai.api.cloud.yandex.net/v1/responses'
        assert request.headers['openai-project'] == 'unit-test-folder'
        assert request.headers['authorization'] == 'Bearer unit-test-key'
        body = json.loads(request.content)
        assert body['model'] == 'gpt://unit-test-folder/yandexgpt-5.1'
        assert not (body.get('tools') and body.get('text',{}).get('format',{}).get('type') == 'json_schema')
    assert any(item.get('type') == 'function_call_output' for item in json.loads(requests[1].content)['input'])


def test_menu_tool_requests_are_separate_from_structured_output(yandex, monkeypatch, tmp_path):
    class CatalogFixture:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def call_tool(self, name, args):
            assert name == 'vkusvill_products_search'
            candidates={'хлопья овсяные':(1,'Хлопья овсяные'),'яйцо куриное':(2,'Яйцо куриное'),
                        'морковь':(3,'Морковь'),'масло подсолнечное':(4,'Масло подсолнечное')}
            candidate=candidates.get(args['q'])
            data = {'ok':True, 'data':{'items':[
                {'id':candidate[0], 'name':candidate[1], 'price':{'current':10,'currency':'RUB'}, 'unit':'шт',
                 'weight':{'value':0.5,'unit':'кг'}, 'url':f'https://vkusvill.ru/goods/product-{candidate[0]}/'},
            ] if candidate else []}}
            return SimpleNamespace(is_error=False, content=[SimpleNamespace(type='text', text=json.dumps(data))])

    monkeypatch.setattr(agent, 'create_catalog_server', CatalogFixture)
    requests = []
    plan = {'explanation':'План', 'days':[{'day':1,
        'breakfast':{'preparation':'каша','ingredients':[{'product_key':'vv_1','grams':50}]},
        'lunch':{'preparation':'варка','ingredients':[{'product_key':'vv_2','grams':50},{'product_key':'vv_4','grams':10}]},
        'dinner':{'preparation':'салат','ingredients':[{'product_key':'vv_3','grams':50}]},
    }]}
    sdk_client(monkeypatch, [text_output(json.dumps(plan),1)], requests)
    menu, _ = asyncio.run(agent.run_agent(finance(),
                                         'Тестовый адрес', 'Меню', [], menu=True))
    assert menu['total'] == 4000
    assert len(requests) == 1
    bodies = [json.loads(r.content) for r in requests]
    assert not bodies[0].get('tools')
    assert bodies[0]['text']['format']['type'] == 'json_schema'
    assert 'Хлопья' in str(bodies[0]['input'])
    for body in bodies:
        assert not (body.get('tools') and body.get('text',{}).get('format',{}).get('type') == 'json_schema')


def test_unverified_numbers_are_repaired_before_user_sees_them(yandex, monkeypatch):
    requests = []
    sdk_client(monkeypatch, [text_output('Рестораны: 268800 ₽',1),
        text_output(json.dumps({'commentary':'По выписке потрачено 268800 ₽','fact_ids':['category_0']}),2)], requests)
    reply, _ = asyncio.run(agent.run_agent(finance(), '', 'Сколько ушло на рестораны?', []))
    assert '2 688 ₽' in reply
    assert '268800' not in reply
    assert '07.09.2026–05.12.2026' in reply
    assert len(requests) == 2
    assert '"amount":268800' not in requests[0].content.decode()


def test_old_wrong_assistant_responses_do_not_enter_new_context(yandex, monkeypatch):
    requests = []
    sdk_client(monkeypatch, [text_output('{{balance}}',1),
        text_output(json.dumps({'commentary':'','fact_ids':['balance']}),2)], requests)
    reply, _ = asyncio.run(agent.run_agent(finance(), '', 'Какой остаток?', [
        {'role':'assistant','content':'НЕВЕРНЫЙ_СТАРЫЙ_ОТВЕТ 999999999 ₽'},
    ]))
    assert 'НЕВЕРНЫЙ_СТАРЫЙ_ОТВЕТ' not in requests[0].content.decode()
    assert reply == '- Текущий остаток: 100 ₽'
