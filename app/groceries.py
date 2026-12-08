"""Read-only adapter to VkusVill's official, anonymous MCP product catalog."""
import json
from html import unescape
from datetime import datetime
from decimal import Decimal
from urllib.parse import urlparse

from agents.mcp import MCPServerStreamableHttp

from .bank import money
from .config import TIMEZONE

MCP_URL = 'https://mcp.vkusvill.ru/mcp'
SOURCE_NAME = 'ВкусВилл'
CATALOG_SCOPE = 'Общий каталог ВкусВилл без авторизации. Цены не привязаны к вашему адресу; местное наличие и стоимость доставки не подтверждены.'


class CatalogError(ValueError):
    pass


def create_catalog_server():
    return MCPServerStreamableHttp(name=SOURCE_NAME, params={'url':MCP_URL}, client_session_timeout_seconds=40)


def decode_result(result):
    if getattr(result, 'is_error', getattr(result, 'isError', False)):
        raise CatalogError('Каталог ВкусВилл вернул ошибку. Повторите запрос позже.')
    data = getattr(result, 'structured_content', None) or getattr(result, 'structuredContent', None)
    if not data:
        try:
            data = json.loads('\n'.join(c.text for c in result.content if getattr(c,'type','') == 'text'))
        except (ValueError, TypeError) as exc:
            raise CatalogError('Неизвестный формат ответа каталога.') from exc
    if not isinstance(data,dict) or data.get('ok') is not True:
        raise CatalogError('Каталог ВкусВилл не подтвердил результат поиска.')
    return data.get('data', {})


def normalize_product(raw):
    prices = raw.get('price')
    if not isinstance(prices, dict) or prices.get('currency') != 'RUB' or not raw.get('id'):
        return None
    try:
        price = money(prices['current'])
        old = money(prices['old']) if prices.get('old') is not None else None
    except (ValueError, KeyError):
        return None
    if price <= 0:
        return None
    url = str(raw.get('url') or '')
    parsed = urlparse(url)
    if parsed.scheme != 'https' or parsed.hostname != 'vkusvill.ru':
        return None
    info = prices.get('discount_info')
    conditional = bool(info) or old is not None and old > price
    offer = price if conditional else None
    # A card/quantity/personal offer must not reduce the conservative menu budget.
    if conditional:
        if old is None or old <= 0:
            return None
        price = max(price,old)
    weight = raw.get('weight')
    size = f'{weight.get("value")} {weight.get("unit", "")}' if isinstance(weight,dict) else ''
    weight_grams = None
    unit = str(raw.get('unit') or 'шт')
    try:
        if unit.casefold() in ('кг','kg'):
            weight_grams = 1000  # Catalog price is per kilogram, regardless of a sample item's weight.
        elif isinstance(weight,dict):
            multiplier = {'кг':1000,'kg':1000,'г':1,'гр':1,'g':1}.get(str(weight.get('unit','')).casefold())
            if multiplier:
                weight_grams = int(Decimal(str(weight['value'])) * multiplier)
    except (ValueError,TypeError,KeyError):
        pass
    if weight_grams:
        size = '1 кг' if unit.casefold() in ('кг','kg') else f'{weight_grams} г'
    return {'product_key':f'vv_{raw["id"]}', 'name':unescape(str(raw.get('name') or ''))[:240],
            'price':price, 'old_price':old, 'offer_price':offer,
            'size':size, 'unit':unit, 'weight_grams':weight_grams, 'min_quantity':1, 'stock_limit':None,
            'url':url, 'source':SOURCE_NAME, 'scope':CATALOG_SCOPE,
            'promo':str(info or '')[:400],
            'price_note':'В корзине обычная цена; условия скидки уточняйте в магазине.' if conditional else '',
            'checked_at':datetime.now(TIMEZONE).isoformat()}


def product_view(product):
    result = {k:v for k,v in product.items() if k in ('product_key','name','size','unit','weight_grams','food_group','min_quantity','stock_limit','url','promo','price_note')}
    result['price_rub'] = f'{Decimal(product["price"])/100:.2f}'
    if product.get('offer_price') is not None:
        result['conditional_offer_rub'] = f'{Decimal(product["offer_price"])/100:.2f}'
    return result


async def search_products(server, query: str, max_price_rub=0, promo_only=False):
    if not query.strip() or len(query)>100 or max_price_rub<0:
        raise CatalogError('Некорректный запрос поиска продуктов.')
    if promo_only:
        payload = decode_result(await server.call_tool('vkusvill_products_discount', {'type':'quantity','sort':'price_asc','page':1}))
    else:
        payload = decode_result(await server.call_tool('vkusvill_products_search', {
            'q':query, 'page':1, 'limit':10, 'sort':'price_asc', 'mode':'custom',
            'fields':['id','name','price','unit','weight','url'],
        }))
    normalized = [p for raw in payload.get('items', []) if (p := normalize_product(raw)) is not None]
    if max_price_rub:
        normalized = [p for p in normalized if p['price']<=max_price_rub*100]
    if promo_only:
        words = query.casefold().split()
        normalized = [p for p in normalized if p.get('offer_price') is not None and any(w in p['name'].casefold() for w in words)]
    return sorted(normalized,key=lambda p:p['price'])[:8]
