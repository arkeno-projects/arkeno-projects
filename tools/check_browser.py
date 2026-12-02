"""Smoke-test the local portfolio in Chromium. No external service is contacted."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright
import sys

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass

root = Path(sys.argv[1] if len(sys.argv) > 1 else 'docs').resolve()
server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Quiet, directory=str(root)))
Thread(target=server.serve_forever, daemon=True).start()
base = f'http://127.0.0.1:{server.server_port}/'
try:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for name, other in [('index.html', 'en.html'), ('en.html', 'index.html')]:
            for width in (320, 390, 768, 1024, 1440):
                page = browser.new_page(viewport={'width': width, 'height': 850})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('response', lambda r: errors.append(f'HTTP {r.status} {r.url}') if r.status >= 400 and not r.url.endswith('/favicon.ico') else None)
                page.route('**/*', lambda route: route.continue_() if route.request.url.startswith(base) else route.abort())
                response = page.goto(base+name, wait_until='load')
                assert response and response.ok, name
                assert page.locator('article.project').count() == 4
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'), (name, width, 'overflow')
                page.locator('.project summary').first.focus()
                page.keyboard.press('Enter')
                assert page.locator('.project details').first.get_attribute('open') is not None, 'keyboard toggle failed'
                for panel in page.locator('.project details').all():
                    if panel.get_attribute('open') is None:
                        panel.locator('summary').click()
                page.evaluate("document.querySelectorAll('img').forEach(im=>im.loading='eager')")
                page.wait_for_function("Array.from(document.querySelectorAll('.project img')).every(im=>im.complete && im.naturalWidth>=1280)")
                assert page.locator('details[open]').count() == 4
                assert page.locator('.project img').count() == 11
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'), (name, width, 'expanded overflow')
                assert page.evaluate("document.querySelector('.hero-panel').scrollWidth <= document.querySelector('.hero-panel').clientWidth+1"), 'hero overflow'
                page.locator('.hero a[href="#contact"]').click()
                assert page.url.endswith('#contact')
                page.locator('.language').click()
                assert page.url.endswith(other), 'language switch failed'
                image_url = page.locator('.project a.media').first.get_attribute('href')
                response = page.goto(base+image_url)
                assert response and response.ok and page.locator('img').first.evaluate('im=>im.naturalWidth>=1280'), 'full-size image failed'
                assert not errors, errors
                print(f'PASS {name} {width}px: responsive, keyboard, gallery, contact, language, image link', flush=True)
                page.close()
        browser.close()
finally:
    server.shutdown()
