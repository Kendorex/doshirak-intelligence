"""Keep monetary arithmetic and every displayed number outside the language model."""
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from .bank import Statement, money


class AnswerValidationError(ValueError):
    pass


def rub(amount: int) -> str:
    sign = '-' if amount < 0 else ''
    whole, cents = divmod(abs(amount), 100)
    return f'{sign}{whole:,}'.replace(',', ' ') + (f',{cents:02d}' if cents else '') + ' ₽'


def period(start, end):
    return f'{date.fromisoformat(start):%d.%m.%Y}–{date.fromisoformat(end):%d.%m.%Y}' if start and end else 'нет истории'


class FactBook:
    def __init__(self):
        self.facts: dict[str, str] = {}

    def add(self, key: str, label: str, value: str):
        self.facts[key] = f'{label}: {value}'
        return key

    def add_snapshot(self, finance):
        fields = {'balance':'Текущий остаток', 'reserve':'Резерв на другие расходы',
                  'scholarship':'Следующая стипендия', 'daily_limit':'Дневной лимит после резерва',
                  'food_budget':'Всего доступно на продукты', 'average_daily':'Средний расход за день истории',
                  'projected_spending':'Прогноз расхода до стипендии при прежних привычках', 'shortfall':'Прогнозируемая нехватка'}
        for key, label in fields.items():
            if finance.get(key) is not None:
                self.add(key, label, rub(finance[key]))
        self.add('days_left', 'До стипендии', f'{finance["days_left"]} дн.')
        self.add('payday', 'Дата следующей стипендии', finance['next_scholarship'])
        if finance.get('probability') is not None:
            self.add('probability', 'Вероятность по исторической модели', f'{finance["probability"]:g}%'.replace('.', ','))
        self.add('history_period', 'Период анализа расходов', period(finance.get('history_start'), finance.get('history_end')))
        if finance.get('method'):
            self.add('forecast_method','Как рассчитана вероятность',finance['method'])
        for index, category in enumerate(finance.get('categories', [])):
            self.add(f'category_{index}', f'{category["name"]} за {period(finance["history_start"],finance["history_end"])}', rub(category['amount']))
        for index, item in enumerate(finance.get('discretionary', [])):
            self.add(f'purchase_{index}', f'{item["merchant"]}, {item["date"]}, {item["category"]}', rub(item['amount']))

    def model_view(self):
        return [{'reference': '{{' + key + '}}', 'verified_text': value} for key, value in self.facts.items()]

    def render(self, answer: str):
        if not answer.strip():
            raise AnswerValidationError('Пустой ответ.')
        pattern = re.compile(r'\{\{([a-zA-Z0-9_]+)\}\}')
        references = pattern.findall(answer)
        if any(key not in self.facts for key in references):
            raise AnswerValidationError('Неизвестная ссылка на финансовый факт.')
        prose = pattern.sub('', answer)
        if re.search(r'\d|\{\{|\}\}|[₽%]|\b(?:рубл\w*|копе\w*|процент\w*|тысяч\w*|миллион\w*|миллиард\w*|сотен|сотни)\b', prose, re.IGNORECASE):
            raise AnswerValidationError('Ответ содержит числа вне проверенных фактов.')
        return pattern.sub(lambda match: self.facts[match[1]], answer)

    def render_reply(self, commentary: str, fact_ids: list[str]):
        selected = list(dict.fromkeys(fact_ids))
        if any(key.startswith('vv_') for key in selected):
            selected += [key for key in ('catalog_scope','catalog_checked') if key in self.facts and key not in selected]
        for key in list(selected):
            if key.startswith('query_') and key.endswith('_total'):
                coverage = key[:-6] + '_coverage'
                if coverage in self.facts and coverage not in selected:
                    selected.append(coverage)
            if key.startswith('scenario_'):
                decision='_'.join(key.split('_')[:2])+'_decision'
                if decision in self.facts and decision not in selected:
                    selected.append(decision)
        if any(key not in self.facts for key in selected):
            raise AnswerValidationError('Ответ ссылается на неподтверждённые факты.')
        # Numerical assertions in free prose never reach the user, even if the
        # formatter violates its instructions. Verified labeled rows remain useful.
        try:
            if '{{' in commentary:
                raise AnswerValidationError('Ссылки должны быть отдельным списком.')
            text = self.render(commentary)
        except AnswerValidationError:
            safe_parts=[]
            for part in re.split(r'(?<=[.!?])\s+|\n+',commentary):
                try:
                    if '{{' in part:
                        continue
                    safe_parts.append(self.render(part.strip()))
                except AnswerValidationError:
                    continue
            text='\n'.join(safe_parts)
        rows = '\n'.join('- ' + self.facts[key] for key in selected)
        if not text and not rows:
            raise AnswerValidationError('Нет подтверждённого ответа.')
        return '\n\n'.join(part for part in (text,rows) if part)

    def query_spending(self, statement: Statement, today: date, start: str, end: str,
                       category: str = '', merchant: str = ''):
        begin, finish = date.fromisoformat(start), date.fromisoformat(end)
        if begin > finish or finish > today:
            raise ValueError('Нужен корректный период без будущих дат.')
        rows = [t for t in statement.transactions if start <= t.date <= end and t.amount < 0 and not t.transfer
                and (not category or category.casefold().replace('ё','е') in t.category.casefold().replace('ё','е'))
                and (not merchant or merchant.casefold().replace('ё','е') in t.merchant.casefold().replace('ё','е'))]
        prefix = f'query_{len(self.facts)}'
        label = f'Расходы за {period(start, end)}' + (f', категория «{category}»' if category else '') + (f', магазин «{merchant}»' if merchant else '')
        self.add(prefix + '_total', label, rub(sum(-t.amount for t in rows)))
        self.add(prefix + '_count', 'Количество покупок за выбранный период', str(len(rows)))
        available = [t.date for t in statement.transactions if t.date <= today.isoformat()]
        if available:
            self.add(prefix + '_coverage', 'Выписка содержит операции за', period(min(available), max(available)))
        groups = defaultdict(int)
        for row in rows:
            groups[row.category] -= row.amount
        for index, (name, amount) in enumerate(sorted(groups.items(), key=lambda p:p[1], reverse=True)):
            self.add(f'{prefix}_category_{index}', f'{name} за {period(start,end)}', rub(amount))
        for index, row in enumerate(sorted(rows, key=lambda t:t.amount)[:15]):
            self.add(f'{prefix}_purchase_{index}', f'{row.merchant}, {row.date}, {row.category}', rub(-row.amount))
        return [f for f in self.model_view() if f['reference'].startswith('{{' + prefix)]

    def check_purchase(self, finance, price_rub: str):
        price = money(price_rub)
        if price <= 0:
            raise ValueError('Цена должна быть положительной.')
        if finance.get('balance') is None:
            raise ValueError('Сначала укажите фактический остаток в форме.')
        prefix = f'scenario_{len(self.facts)}'
        remaining = finance['balance'] - finance.get('reserve', 0) - price
        self.add(prefix + '_price', 'Стоимость рассматриваемой покупки', rub(price))
        self.add(prefix + '_decision','Оценка покупки','Укладывается в свободный остаток после резерва.' if remaining>=0 else 'Не укладывается в свободный остаток после резерва.')
        self.add(prefix + '_remaining', 'Свободный остаток после покупки и резерва', rub(remaining))
        self.add(prefix + '_daily', 'Дневной лимит после покупки и резерва', rub(max(0, remaining) // finance['days_left']))
        return {'fits_free_balance': remaining >= 0,
                'facts':[f for f in self.model_view() if f['reference'].startswith('{{' + prefix)]}

    def project_savings(self, finance, category: str, reduction_percent: int):
        if not 0 <= reduction_percent <= 100:
            raise ValueError('Сокращение задаётся в процентах от нуля до ста.')
        matches = [c for c in finance['categories'] if category.casefold().replace('ё','е') in c['name'].casefold().replace('ё','е')]
        if not matches or not finance['history_days']:
            raise ValueError('Такая категория не найдена в периоде анализа.')
        amount = sum(c['amount'] for c in matches)
        savings = int((Decimal(amount) / finance['history_days'] * finance['days_left'] * reduction_percent / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        prefix = f'savings_{len(self.facts)}'
        self.add(prefix, f'Оценка экономии до стипендии: {category}, сокращение на {reduction_percent}% от исторического темпа', rub(savings))
        return [f for f in self.model_view() if f['reference'] == '{{' + prefix + '}}']
