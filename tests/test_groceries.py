import json
from types import SimpleNamespace

import pytest

from app.groceries import CatalogError, decode_result, normalize_product, product_view


def product(**kwargs):
    return {'id':123,'name':'Крупа 500 г','price':{'currency':'RUB','current':65.99},
            'url':'https://vkusvill.ru/goods/krupa-123/','unit':'шт',**kwargs}


def test_official_price_normalization_and_ruble_view():
    p=normalize_product(product())
    assert p['price']==6599
    assert product_view(p)['price_rub']=='65.99'
    assert 'price' not in product_view(p)
    assert p['stock_limit'] is None
    assert 'Общий каталог' in p['scope']


def test_conditional_discount_not_used_for_menu_budget():
    p=normalize_product(product(price={'currency':'RUB','current':50,'old':80,'discount_info':{'type':'card'}}))
    assert p['price']==8000
    assert p['offer_price']==5000
    assert p['min_quantity']==1


@pytest.mark.parametrize('raw',[product(price={'currency':'USD','current':10}),product(price={'currency':'RUB','current':0}),
    product(url='https://evil.example/123'),product(price={'currency':'RUB','current':50,'discount_info':{'type':'card'}})])
def test_invalid_or_unverifiable_price_not_used(raw):
    assert normalize_product(raw) is None


def test_structured_and_text_mcp_payloads_supported():
    payload={'ok':True,'data':{'items':[]}}
    assert decode_result(SimpleNamespace(is_error=False,structured_content=payload))=={'items':[]}
    assert decode_result(SimpleNamespace(is_error=False,content=[SimpleNamespace(type='text',text=json.dumps(payload))]))=={'items':[]}


def test_upstream_failure_is_not_reported_as_empty_success():
    with pytest.raises(CatalogError):
        decode_result(SimpleNamespace(is_error=False,structured_content={'ok':False,'error':'unavailable'}))
