import pytest
from app.agent import IntegrationError, MenuDay, MenuPlan, validate_menu


def products():
    return {f'p{i}':{'product_key':f'p{i}','price':i*100,'name':group,'food_group':group,
                     'weight_grams':100,'min_quantity':1,'stock_limit':None}
            for i,group in enumerate(('grain','protein','vegetables','fat'),1)}


def meal(preparation,*keys):
    return {'preparation':preparation,'ingredients':[{'product_key':key,'grams':50} for key in keys]}


def plan(days=2):
    return MenuPlan(explanation='Меню',days=[MenuDay(day=i,
        breakfast=meal('каша','p1'),lunch=meal('варка','p2','p4'),dinner=meal('салат','p3'))
        for i in range(1,days+1)])


def finance(days=2,budget=1000):
    return {'days_left':days,'food_budget':budget,'next_scholarship':'2026-12-25'}


def test_pack_counts_and_cost_are_calculated_from_every_meal_ingredient():
    result=validate_menu(plan(),products(),finance(),'')
    assert result['total']==1000
    assert result['remaining']==0
    assert all(p['quantity']==1 and p['grams_required']==100 for p in result['basket'])
    rounded=validate_menu(plan(3),products(),finance(3,2000),'')
    assert rounded['total']==2000
    assert all(p['quantity']==2 and p['grams_required']==150 for p in rounded['basket'])
    assert rounded['days'][0]['breakfast']=='Каша: grain — 50 г'


def test_promotion_minimum_is_respected_when_rounding_packs():
    source=products()
    source['p1']['min_quantity']=2
    result=validate_menu(plan(),source,finance(budget=1100),'')
    assert result['basket'][0]['quantity']==2
    assert result['total']==1100


@pytest.mark.parametrize('bad_case',['unknown','empty_meal','no_weight','no_vegetables','over_budget','stock'])
def test_unverified_or_impossible_cart_rejected(bad_case):
    source,proposed,budget=products(),plan(),1000
    if bad_case=='unknown':
        proposed.days[0].breakfast.ingredients[0].product_key='hallucinated-honey'
    elif bad_case=='empty_meal':
        proposed.days[0].breakfast.ingredients=[]
    elif bad_case=='no_weight':
        source['p1']['weight_grams']=None
    elif bad_case=='no_vegetables':
        for day in proposed.days:
            day.dinner.ingredients[0].product_key='p2'
    elif bad_case=='over_budget':
        budget=999
    elif bad_case=='stock':
        source['p1']['stock_limit']=0
    with pytest.raises(IntegrationError):
        validate_menu(proposed,source,finance(budget=budget),'')


def test_missing_days_and_fabricated_amount_in_explanation_rejected():
    with pytest.raises(IntegrationError,match='все дни'):
        validate_menu(plan(1),products(),finance(),'')
    proposed=plan()
    proposed.explanation='Всё стоит 999999 рублей'
    with pytest.raises(IntegrationError,match='неподтверждённые'):
        validate_menu(proposed,products(),finance(),'')


def test_weighted_price_is_per_kilogram():
    from app.groceries import normalize_product
    p=normalize_product({'id':1,'name':'Морковь','unit':'кг','price':{'current':80,'currency':'RUB'},
                         'weight':{'value':0.1,'unit':'кг'},'url':'https://vkusvill.ru/goods/carrot-1/'})
    assert p['weight_grams']==1000


def test_model_cannot_name_an_unpurchased_ingredient():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        MenuDay(day=1,breakfast='Каша с выдуманным мёдом',lunch=meal('варка','p2'),dinner=meal('салат','p3'))


def test_weekly_cycle_expands_to_whole_period_and_counts_all_ingredients():
    result=validate_menu(plan(7),products(),finance(16,8000),'')
    assert len(result['days'])==16
    assert result['cycle_days']==7
    assert all(p['grams_required']==800 and p['quantity']==8 for p in result['basket'])
    assert result['total']==8000
