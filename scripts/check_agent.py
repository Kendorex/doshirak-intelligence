"""Live regression: actual statement + real Yandex, using an explicit test balance."""
import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.agent import run_agent
from app.bank import money, parse_statement
from app.config import ROOT, STATEMENT_PATH, TIMEZONE
from app.facts import FactBook, rub
from app.finance import snapshot


async def check(with_menu,menu_only=False):
    statement = parse_statement(STATEMENT_PATH.read_bytes(),STATEMENT_PATH.name)
    finance = snapshot(statement,money('20000'),money('10000'),datetime.now(TIMEZONE).date(),money('1000'))
    restaurant = next(c['amount'] for c in finance['categories'] if c['name']=='Рестораны')
    taxi = sum(-t.amount for t in statement.transactions if '2026-11-01'<=t.date<='2026-11-30'
               and t.category=='Такси' and t.amount<0 and not t.transfer)
    cases = [
        ('restaurants','Сколько потрачено на рестораны за период анализа? Укажи точную сумму.',rub(restaurant)),
        ('purchase','Могу ли я купить пиццу за 600 рублей? Покажи свободный остаток после покупки и резерва.',rub(money('18400'))),
        ('month','Сколько ушло на такси с 1 по 30 ноября 2026 года?',rub(taxi)),
    ]
    reports = []
    for name, question, expected in ([] if menu_only else cases):
        reply, tools = await run_agent(finance,'',question,[],statement=statement)
        ok = expected in reply
        reports.append({'case':name,'passed':ok,'expected':expected,'reply':reply,'tools':tools})
        print(json.dumps(reports[-1],ensure_ascii=True),flush=True)
        if not ok:
            raise SystemExit('Live answer does not contain the expected verified value.')
    if with_menu or menu_only:
        menu, tools = await run_agent(finance,'','Составь меню до стипендии.',[],menu=True,statement=statement)
        assert menu['total']<=finance['food_budget']
        assert len(menu['days'])==finance['days_left']
        reports.append({'case':'menu','total':menu['total'],'days':len(menu['days']),'items':len(menu['basket']),'tools':tools})
        print(json.dumps(reports[-1],ensure_ascii=True),flush=True)
    target=ROOT/'data'/'agent-check.json'
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(reports,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--menu',action='store_true')
    parser.add_argument('--menu-only',action='store_true')
    args=parser.parse_args()
    asyncio.run(check(args.menu,args.menu_only))
