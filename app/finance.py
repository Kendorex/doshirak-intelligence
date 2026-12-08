import hashlib
import random
from collections import defaultdict
from datetime import date, timedelta
from statistics import mean

from .bank import Statement

FOOD_CATEGORIES = ('супермаркет', 'продукт', 'кафе', 'ресторан', 'фастфуд', 'фаст-фуд', 'доставк', 'еда')


def next_scholarship(today: date) -> date:
    # On the 25th, the user-entered balance already includes today's payment.
    month = today.month + (today.day >= 25)
    return date(today.year + (month > 12), 1 if month > 12 else month, 25)


def snapshot(statement: Statement, balance: int | None, scholarship: int, today: date, reserve: int = 0) -> dict:
    eligible = [t for t in statement.transactions if t.date <= today.isoformat()]
    next_date = next_scholarship(today)
    days = (next_date - today).days
    result = {
        'today': today.isoformat(), 'next_scholarship': next_date.isoformat(), 'days_left': days,
        'scholarship': scholarship, 'balance': balance, 'reserve': reserve,
        'daily_limit': max(0, balance - reserve) // days if balance is not None else None,
        'probability': None, 'food_budget': max(0, balance - reserve) if balance is not None else None,
        'statement': {'filename': statement.filename, 'rows': len(statement.transactions),
                      'skipped': statement.skipped, 'future_rows': len(statement.transactions) - len(eligible)},
        'categories': [], 'discretionary': [], 'history_days': 0,
        'history_start': None, 'history_end': None, 'average_daily': None,
        'average_nonfood_daily': None, 'projected_spending': None, 'shortfall': None,
        'stale_days': None,
        'method': '4000 сценариев: ежедневные траты случайно выбираются из последних 90 дней истории, включая дни без покупок. Доходы и переводы исключены. Будущая стипендия не прибавляется к остатку. Оценка предполагает прежние привычки, не учитывает неизвестные будущие платежи и не является гарантией.',
    }
    if not eligible:
        return result
    end = min(date.fromisoformat(eligible[-1].date), today - timedelta(days=1))
    start = max(date.fromisoformat(eligible[0].date), end - timedelta(days=89))
    if start > end:
        return result
    count = (end - start).days + 1
    daily = [0] * count
    nonfood = [0] * count
    categories = defaultdict(int)
    purchases = []
    for t in eligible:
        day = date.fromisoformat(t.date)
        if t.amount >= 0 or t.transfer or not start <= day <= end:
            continue
        expense = -t.amount
        daily[(day - start).days] += expense
        categories[t.category] += expense
        purchases.append(t)
        if not any(word in t.category.casefold() for word in FOOD_CATEGORIES):
            nonfood[(day - start).days] += expense
    avg, nonfood_avg = round(mean(daily)), round(mean(nonfood))
    result.update({
        'history_days': count, 'history_start': start.isoformat(), 'history_end': end.isoformat(),
        'stale_days': (today - end).days, 'average_daily': avg, 'average_nonfood_daily': nonfood_avg,
        'projected_spending': avg * days,
        'categories': [{'name': k, 'amount': v} for k, v in sorted(categories.items(), key=lambda p: p[1], reverse=True)],
        'discretionary': [{'date': t.date, 'category': t.category, 'merchant': t.merchant, 'amount': -t.amount}
                          for t in sorted(purchases, key=lambda t: t.amount)
                          if any(s in t.category.casefold() for s in ('кафе', 'фаст', 'ресторан', 'развлеч', 'подпис', 'маркетплейс'))][:8],
    })
    if balance is None:
        return result
    result['food_budget'] = max(0, balance - reserve)
    result['shortfall'] = max(0, avg * days - balance)
    if count < 14 or not any(daily):
        # Sparse/empty statements do not justify a numerical probability.
        return result
    seed = hashlib.sha256(f'{daily}|{days}|{balance}'.encode()).digest()
    rng = random.Random(seed)
    survived = sum(sum(rng.choices(daily, k=days)) <= balance for _ in range(4000))
    result['probability'] = round(survived / 4000 * 100, 1)
    return result
