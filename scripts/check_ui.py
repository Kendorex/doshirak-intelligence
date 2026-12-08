"""Exercise the real local UI in installed Chrome; no mocked API responses."""
import json
import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
IMAGES = ROOT / 'images'


def main(live=False):
    IMAGES.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome', headless=True)
        context = browser.new_context(viewport={'width':1440,'height':1150},device_scale_factor=1)
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto('http://127.0.0.1:8000')
        expect(page.locator('#statement-info')).to_contain_text('операций')
        assert page.locator('#balance').input_value() == ''
        assert page.locator('#scholarship').input_value() == '10000'
        assert page.locator('#probability').inner_text() == '—'
        page.screenshot(path=str(IMAGES/'desktop.png'),full_page=True)
        page.locator('#balance').fill('10000')
        page.locator('.reserve-settings summary').click()
        page.locator('#reserve').fill('1000')
        page.locator('#save-settings').click()
        expect(page.locator('#settings-status')).to_have_text('Бюджет пересчитан.')
        assert '9' in page.locator('#food-budget').inner_text()
        assert '%' in page.locator('#probability').inner_text()
        page.screenshot(path=str(IMAGES/'calculated.png'),full_page=True)
        page.reload()
        expect(page.locator('#balance')).to_have_value('10000')
        integration = page.request.get('http://127.0.0.1:8000/api/dashboard').json()['integrations']
        if not integration['llm_configured']:
            page.locator('#message').fill('На чём сэкономить?')
            page.locator('#send-message').click()
            page.wait_for_selector('#chat-error:not([hidden])')
            assert '_API_KEY' in page.locator('#chat-error').inner_text()
            assert not page.locator('.message.assistant').count()
        else:
            # Browser QA must not silently send private bank data to a configured provider.
            expect(page.locator('#llm-status')).to_have_text(integration['model'])
            expect(page.locator('#connection-notice')).to_be_hidden()
            if live:
                page.locator('#message').fill('Сколько потрачено на рестораны за период анализа?')
                page.locator('#send-message').click()
                expect(page.locator('.message.assistant')).to_be_visible(timeout=120_000)
                assert not page.locator('#chat-error').is_visible()
                page.locator('#create-menu').click()
                expect(page.locator('#menu-content')).to_be_visible(timeout=240_000)
                assert not page.locator('#menu-error').is_visible()
                assert page.locator('#menu-content .basket li').count()>0
                assert page.locator('#menu-content .basket a').first.get_attribute('href').startswith('https://vkusvill.ru/')
                menu=page.request.get('http://127.0.0.1:8000/api/dashboard').json()['menu']
                assert {'grain','protein','vegetables','fat'} <= {p['food_group'] for p in menu['basket']}
                assert menu['total']==sum(p['quantity']*p['price'] for p in menu['basket'])
                assert all(p['quantity']*p['weight_grams']>=p['grams_required'] for p in menu['basket'])
                page.screenshot(path=str(IMAGES/'menu.png'),full_page=True)
                print('Live chat and menu HTTP checks passed.',flush=True)
        page.locator('#statement-file').set_input_files({'name':'bad.csv','mimeType':'text/csv','buffer':b'bad'})
        page.wait_for_selector('#global-error:not([hidden])')
        assert 'Дата операции' in page.locator('#global-error').inner_text()
        expect(page.locator('#statement-info')).to_contain_text('операций')
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        mobile = browser.new_context(viewport={'width':390,'height':844},device_scale_factor=1,is_mobile=True,has_touch=True)
        mobile_page = mobile.new_page()
        mobile_page.on('pageerror', lambda error: errors.append(str(error)))
        mobile_page.goto('http://127.0.0.1:8000')
        expect(mobile_page.locator('#statement-info')).to_contain_text('операций')
        assert mobile_page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        mobile_page.screenshot(path=str(IMAGES/'mobile.png'),full_page=True)
        mobile.close()
        context.close()
        browser.close()
        assert errors == [], errors
        print(json.dumps({'desktop':'passed','mobile':'passed','persistence':'passed','import_error':'passed','missing_key':'not run (provider configured)' if integration['llm_configured'] else 'passed','page_errors':errors}))


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--live',action='store_true',help='Also call the configured LLM and product catalog using the provided bank statement.')
    main(parser.parse_args().live)
