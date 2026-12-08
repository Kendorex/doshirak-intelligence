import io

import pytest
from openpyxl import Workbook

from app.bank import money, parse_statement

HEADER = ['Дата операции', 'Сумма в валюте счёта', 'Валюта счёта', 'Статус', 'Категория по-умолчанию', 'Описание', 'Учёт в аналитике']


def csv_data(rows):
    import csv
    output = io.StringIO()
    writer = csv.writer(output, delimiter=';')
    writer.writerow(HEADER)
    writer.writerows(rows)
    return output.getvalue().encode('utf-8-sig')


def test_actual_tbank_layout_filters_and_redacts():
    rows = [
        ['05.12.2026 10:00:00', '-34,99', 'RUB', 'Ок', 'Супермаркеты', 'Хлеб-Соль', 'Да'],
        ['05.12.2026', '-999,00', 'RUB', 'FAILED', 'Кафе', 'Кофе', 'Да'],
        ['05.12.2026', '-5000', 'RUB', 'Ок', 'Переводы', 'Себе', 'Нет'],
        ['05.12.2026', '100', 'RUB', 'Ок', 'Переводы', 'Частное лицо', 'Да'],
        ['05.12.2026', '-20', 'USD', 'Ок', 'Кафе', 'Покупка', 'Да'],
    ]
    result = parse_statement(csv_data(rows), 'bank.csv')
    assert result.skipped == 3
    assert len(result.transactions) == 2
    assert result.transactions[0].amount == -3499
    assert result.transactions[1].merchant == 'Перевод'
    assert result.transactions[1].transfer is True
    assert 'Частное лицо' not in str(result.to_dict())


def test_excel_and_csv_have_same_values():
    row = ['05.12.2026', '-1 234,56', 'RUB', 'OK', 'Супермаркеты', 'Магазин', 'Да']
    workbook = Workbook()
    workbook.active.append(['Отчёт об операциях'])
    workbook.active.append(HEADER)
    workbook.active.append(row)
    content = io.BytesIO()
    workbook.save(content)
    assert parse_statement(content.getvalue(), 'bank.xlsx').transactions == parse_statement(csv_data([row]), 'bank.csv').transactions


@pytest.mark.parametrize('value', ['NaN', 'Infinity', '-Infinity', 'не сумма'])
def test_nonfinite_or_invalid_money_rejected(value):
    with pytest.raises(ValueError):
        money(value)


def test_bad_row_aborts_entire_import():
    rows = [['05.12.2026', '-34,99', 'RUB', 'Ок', 'Супермаркеты', 'Магазин', 'Да'],
            ['НЕ ДАТА', '-10', 'RUB', 'Ок', 'Кафе', 'Кофе', 'Да']]
    with pytest.raises(ValueError, match='Импорт отменён'):
        parse_statement(csv_data(rows), 'bank.csv')
