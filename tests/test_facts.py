from datetime import date

import pytest

from app.bank import Statement, Transaction
from app.facts import AnswerValidationError, FactBook, rub


def test_money_is_rendered_in_rubles_without_llm_conversion():
    book=FactBook()
    book.add('restaurant','Рестораны за период',rub(268800))
    assert book.render('{{restaurant}}')=='Рестораны за период: 2 688 ₽'
    assert rub(905896)=='9 058,96 ₽'
    assert rub(-101)=='-1,01 ₽'


@pytest.mark.parametrize('text',['Потрачено 268800 ₽','Ты потратил тысячи','{{unknown}}','{{restaurant}} и ещё 100','двести рублей',''])
def test_model_generated_amounts_and_unknown_references_are_rejected(text):
    book=FactBook()
    book.add('restaurant','Рестораны',rub(268800))
    with pytest.raises(AnswerValidationError):
        book.render(text)


def test_monthly_query_uses_original_statement_not_90_day_total():
    statement=Statement('bank.csv',[
        Transaction('2026-10-12',-900000,'Такси','Такси',False),
        Transaction('2026-11-12',-12345,'Такси','Такси',False),
        Transaction('2026-11-15',-30000,'Переводы','Перевод',True),
        Transaction('2026-12-01',-50000,'Такси','Такси',False),
    ])
    book=FactBook()
    result=book.query_spending(statement,date(2026,12,9),'2026-11-01','2026-11-30','такси')
    assert '123,45 ₽' in result[0]['verified_text']
    assert '01.11.2026–30.11.2026' in result[0]['verified_text']
    assert '9 000' not in str(result)


def test_purchase_and_savings_use_python_arithmetic():
    book=FactBook()
    f={'balance':2000000,'reserve':100000,'days_left':16,'history_days':90,
       'categories':[{'name':'Такси','amount':900000}]}
    result=book.check_purchase(f,'600')
    assert result['fits_free_balance']
    assert result['facts'][2]['verified_text'].endswith('18 400 ₽')
    assert result['facts'][3]['verified_text'].endswith('1 150 ₽')
    savings=book.project_savings(f,'такси',50)
    assert savings[0]['verified_text'].endswith('800 ₽')


def test_query_rejects_future_dates():
    with pytest.raises(ValueError):
        FactBook().query_spending(Statement('bank.csv',[]),date(2026,12,9),'2026-12-01','2026-12-31')


def test_qualitative_advice_survives_without_model_generated_amounts():
    book=FactBook()
    book.add('restaurant','Рестораны',rub(268800))
    reply=book.render_reply('Ты потратил 268800 рублей. Попробуй готовить дома вместо доставки.',['restaurant'])
    assert '268800' not in reply
    assert 'Попробуй готовить дома' in reply
    assert '2 688 ₽' in reply
