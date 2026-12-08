"""Check real product prices through the official VkusVill MCP."""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.groceries import CATALOG_SCOPE, create_catalog_server, product_view, search_products


async def check(query):
    async with create_catalog_server() as server:
        products = await search_products(server,query)
    if not products:
        raise SystemExit('No verified products returned for this query.')
    print(json.dumps({'scope':CATALOG_SCOPE,'products':[product_view(p) for p in products[:3]]},ensure_ascii=True))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--query',default='крупа гречневая')
    asyncio.run(check(parser.parse_args().query))
