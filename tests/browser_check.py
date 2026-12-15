"""Optional real-browser development UI check; no model/provider calls."""
from pathlib import Path
import sys
import tempfile
import shutil
import threading
from http.server import ThreadingHTTPServer
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hermes_runtime.server import Runtime, handler
from test_runtime import FakeProviders


def main():
    from playwright.sync_api import sync_playwright, expect
    with tempfile.TemporaryDirectory() as directory:
        runtime = Runtime(Path(directory) / 'runtime', {'project': 'browser-test'}, FakeProviders())
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler(runtime))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, executable_path=shutil.which('chromium'))
                page = browser.new_page(viewport={'width': 390, 'height': 844})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                origin = f'http://127.0.0.1:{server.server_port}/'
                with patch.object(runtime.providers, 'models', return_value=[]):
                    page.goto(origin + '#ticket=' + runtime.pairing.issue())
                    expect(page.locator('#status')).to_have_text('Paired · workbench only')
                    assert page.url == origin
                    expect(page.locator('#send')).to_be_disabled()
                    page.locator('#evolution-toggle').click()
                    expect(page.locator('#evolution-panel')).to_contain_text('Project: browser-test')
                    page.locator('#evolution-toggle').click()
                page.locator('#refresh').click()
                expect(page.locator('#send')).to_be_enabled()
                page.reload()
                expect(page.locator('#send')).to_be_enabled()
                page.evaluate('() => localStorage.clear()')
                page.goto('about:blank')
                page.goto(origin + '#pair=' + runtime.token)
                assert page.url == origin
                try:
                    expect(page.locator('#settings')).to_have_text('Paired')
                except AssertionError:
                    print('Browser errors:', errors)
                    print('Connection notice:', page.locator('#notice').inner_text())
                    raise
                page.locator('#models').select_option('fixture-local')
                page.locator('#prompt').fill('Hello browser')
                page.locator('#send').click()
                expect(page.locator('#messages')).to_contain_text('Fixture response: Hello browser')
                page.locator('#runtime-toggle').click()
                page.get_by_role('heading', name='Tasks and setup').wait_for()
                page.locator('#runtime-toggle').click()
                if not page.locator('#evolution-panel').is_visible():
                    page.locator('#evolution-toggle').click()
                page.get_by_role('heading', name='Hermes Evolution workbench').wait_for()
                page.screenshot(path=str(Path(directory) / 'runtime-ui.png'), full_page=True)
                assert not errors, errors
                browser.close()
                print('PASS: mobile browser ticket and QR pairing, offline workbench, model refresh, chat and tasks')
        finally:
            server.shutdown(); server.server_close(); thread.join(); runtime.close()


if __name__ == '__main__':
    main()
