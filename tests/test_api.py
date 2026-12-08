import json
import pytest
from fastapi.testclient import TestClient

from app import store
from app.main import app
from tests.test_bank import csv_data


@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(store,'DATABASE_PATH',tmp_path/'sessions.sqlite3')
    statement_path=tmp_path/'bank.csv'
    statement_path.write_bytes(csv_data([
        ['07.09.2026','-100,00','RUB','OK','Супермаркеты','Магазин','Да'],
        ['05.12.2026','-200,00','RUB','OK','Супермаркеты','Магазин','Да'],
    ]))
    monkeypatch.setattr(store,'STATEMENT_PATH',statement_path)
    monkeypatch.setenv('LLM_PROVIDER','openai')
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    with TestClient(app) as client:
        yield client


def test_default_statement_scholarship_and_missing_api_key(client):
    response=client.get('/api/dashboard')
    assert response.status_code==200
    data=response.json()
    assert data['settings']['scholarship']==1000000
    assert data['settings']['balance'] is None
    assert data['finance']['statement']['rows']>0
    assert data['integrations']['llm_configured'] is False
    response=client.post('/api/chat',json={'message':'Привет'})
    assert response.status_code==422
    assert 'OPENAI_API_KEY' in response.json()['detail']
    assert client.get('/api/dashboard').json()['history']==[]


def test_settings_are_persistent_and_private(client):
    client.get('/api/dashboard')
    response=client.put('/api/settings',json={'balance':'1234.56','scholarship':'10000','address':'Город, адрес'})
    assert response.status_code==200
    assert client.get('/api/dashboard').json()['settings']['balance']==123456
    with TestClient(app) as second:
        assert second.get('/api/dashboard').json()['settings']['balance'] is None


def test_negative_balance_and_cross_origin_write_rejected(client):
    assert client.put('/api/settings',json={'balance':-1}).status_code==422
    assert client.put('/api/settings',json={'balance':0},headers={'Origin':'https://other.example'}).status_code==403


def test_failed_import_preserves_prior_statement(client):
    before=client.get('/api/dashboard').json()['finance']['statement']
    assert client.post('/api/statement',files={'file':('bad.csv',b'bad','text/csv')}).status_code==422
    assert client.get('/api/dashboard').json()['finance']['statement']==before


def test_successful_import_and_no_account_data_leak(client):
    content=csv_data([['05.12.2026','-1,01','RUB','OK','Супермаркеты','Магазин','Да']])
    response=client.post('/api/statement',files={'file':('my.csv',content,'text/csv')})
    assert response.status_code==200
    assert response.json()['finance']['statement']['rows']==1
    assert client.get('/static/../.env').status_code==404


def test_previous_unverified_conversation_is_archived_once(client):
    client.get('/api/dashboard')
    session_id=client.cookies.get('doshirak_session')
    _,data,_=store.load(session_id)
    data.pop('answer_version')
    data['history']=[{'role':'assistant','content':'Неверная старая сумма: 268800 ₽'}]
    data['balance']=2000000
    store.save(session_id,data)
    migrated=client.get('/api/dashboard').json()
    assert migrated['history']==[]
    assert migrated['settings']['balance']==2000000
    _,saved,_=store.load(session_id)
    assert len(saved['archived_history'])==1
    assert saved['answer_version']==2
    assert len(store.load(session_id)[1]['archived_history'])==1
