from datetime import date

import pytest

from app.bank import Statement, Transaction
from app.finance import next_scholarship, snapshot


@pytest.mark.parametrize('today,expected', [('2026-12-09','2026-12-25'),('2026-12-24','2026-12-25'),('2026-12-25','2027-01-25'),('2027-01-25','2027-02-25'),('2028-02-26','2028-03-25')])
def test_payday_and_year_rollover(today, expected):
    assert next_scholarship(date.fromisoformat(today)).isoformat() == expected


def history():
    return Statement('bank.csv', [
        Transaction('2026-11-01', -10000, 'Супермаркеты', 'Магазин', False),
        Transaction('2026-11-30', 1000000, 'Переводы', 'Перевод', True),
        Transaction('2026-11-30', -9999999, 'Переводы', 'Перевод', True),
        Transaction('2026-12-31', -9999999, 'Кафе', 'Будущее', False),
    ])


def test_zero_days_transfers_future_and_stipend_not_available_now():
    f = snapshot(history(), 10000, 1000000, date(2026,12,1))
    assert f['history_days'] == 30
    assert f['average_daily'] == 333
    assert f['statement']['future_rows'] == 1
    assert f['daily_limit'] == 10000 // 24
    assert f['categories'] == [{'name':'Супермаркеты','amount':10000}]
    assert snapshot(history(), 10000, 9999999, date(2026,12,1))['probability'] == f['probability']
    assert f['probability'] < 100


def test_empty_balance_is_not_inferred_from_turnover():
    f = snapshot(history(), None, 1000000, date(2026,12,1))
    assert f['balance'] is None and f['daily_limit'] is None and f['probability'] is None


def test_simulation_is_stable_and_budget_monotonic():
    low = snapshot(history(),0,1000000,date(2026,12,1))
    same = snapshot(history(),0,1000000,date(2026,12,1))
    high = snapshot(history(),10000000,1000000,date(2026,12,1))
    assert low == same
    assert low['probability'] <= high['probability'] == 100


def test_sparse_history_does_not_claim_certainty():
    s = Statement('bank.csv',[Transaction('2026-12-01',-10000,'Кафе','Кофе',False)])
    result = snapshot(s,1000000,1000000,date(2026,12,2))
    assert result['probability'] is None
    assert result['food_budget'] == 1000000


def test_food_budget_available_even_without_past_history():
    s = Statement('bank.csv',[Transaction('2026-12-31',-10000,'Кафе','Кофе',False)])
    result = snapshot(s,1000000,1000000,date(2026,12,2),100000)
    assert result['probability'] is None
    assert result['food_budget'] == 900000


def test_reserve_limits_food_but_does_not_double_count_old_expenses():
    plain = snapshot(history(),1000000,1000000,date(2026,12,1))
    reserved = snapshot(history(),1000000,1000000,date(2026,12,1),250000)
    assert reserved['food_budget'] == 750000
    assert reserved['daily_limit'] == 750000 // 24
    assert plain['probability'] == reserved['probability']
