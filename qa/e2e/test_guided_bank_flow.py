"""Google + bank onboarding in a real Flutter browser; providers are test doubles."""
from datetime import datetime, timezone
from pathlib import Path
import re
import time
from uuid import UUID

from cryptography.fernet import Fernet
from playwright.sync_api import expect

from finance_api.sepay_client import BankingError
from qa.e2e.test_google_browser import google_server
from scripts.ci.run_flutter_acceptance import fill


class GuidedBankProvider:
    environment = 'live'

    def __init__(self):
        self.banks = [{'id': str(UUID(int=1)), 'bank_code': 'MB', 'account_number': '11112222',
                       'account_holder_name': 'NGUYEN VAN DEMO', 'active': True}]
        self.rows = []
        self.fail = False

    def accounts(self, token):
        if token != 'guided-test-token':
            raise BankingError(409, 'SEPAY_TOKEN_INVALID', 'Mã kết nối không hợp lệ.')
        return self.banks

    def transactions(self, token, account_id, start, end):
        if self.fail:
            raise BankingError(502, 'SEPAY_UNAVAILABLE', 'Chưa nhận được dữ liệu từ SePay.')
        return [r for r in self.rows if r['bank_account_id'] == account_id]


def test_guided_bank_setup_resume_refresh_sync_and_responsive(browser, tmp_path, monkeypatch):
    monkeypatch.setenv('FINANCE_SEPAY_KEY', Fernet.generate_key().decode())
    provider = GuidedBankProvider()
    output = Path('.cache/guided-bank-evidence')
    output.mkdir(parents=True, exist_ok=True)
    with google_server(tmp_path, monkeypatch, bank_provider=provider) as (base, google):
        context = browser.new_context(viewport={'width': 1360, 'height': 1000}, locale='vi-VN')
        page = context.new_page()
        page.set_default_timeout(25000)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))

        def button(name):
            page.get_by_role('button', name=name, exact=True).click(force=True)

        def wait_for(predicate):
            deadline = time.monotonic() + 30
            while not predicate():
                assert time.monotonic() < deadline
                page.wait_for_timeout(200)

        def connection():
            return context.request.get(base + '/integrations/sepay').json()['connection']

        try:
            page.goto(base)
            button('Đăng nhập với Google')
            button('Liên kết ngân hàng')
            expect(page.get_by_text('Kết nối MB một lần trên SePay', exact=True)).to_be_visible()
            for width in (390, 768, 1360, 1920):
                page.set_viewport_size({'width': width, 'height': 1000})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                page.screenshot(path=output / f'prepare-{width}.png', full_page=True)
            page.set_viewport_size({'width': 1360, 'height': 1000})
            button('Tôi đã liên kết trên SePay')
            fill(page, 'Mã kết nối SePay — API token', 'incorrect-test-token')
            button('Kiểm tra và tiếp tục')
            # Flutter chèn thêm bản sao tạm thời của lỗi cho trình đọc màn hình ở ngoài cây này.
            content = page.locator('flt-semantics-host')
            expect(content.get_by_text(re.compile('Mã kết nối không hợp lệ'))).to_be_visible()
            fill(page, 'Mã kết nối SePay — API token', 'guided-test-token')
            button('Kiểm tra và tiếp tục')
            expect(page.get_by_text('Chọn tài khoản để tạo ví', exact=True)).to_be_visible()
            page.reload()
            expect(page.get_by_text('Chọn tài khoản để tạo ví', exact=True)).to_be_visible()
            page.get_by_role('checkbox', name=re.compile(r'MB · 11112222')).click(force=True)
            provider.banks.append({'id': str(UUID(int=2)), 'bank_code': 'MB', 'account_number': '99990000',
                                   'account_holder_name': 'SECOND ACCOUNT', 'active': False})
            button('Làm mới danh sách')
            expect(page.get_by_role('checkbox', name=re.compile(r'MB · 99990000'))).to_be_disabled()
            expect(page.get_by_role('checkbox', name=re.compile(r'MB · 11112222'))).to_be_checked()
            page.screenshot(path=output / 'accounts.png', full_page=True)
            button('Theo dõi tài khoản đã chọn')
            expect(page.get_by_text('Số dư bắt đầu của bạn', exact=True)).to_be_visible()
            page.reload()
            expect(page.get_by_text('Số dư bắt đầu của bạn', exact=True)).to_be_visible()
            fill(page, 'Số dư bắt đầu', '1.000.000')
            page.screenshot(path=output / 'balance.png', full_page=True)
            button('Xác nhận số dư')
            expect(page.get_by_text('Ví ngân hàng đã sẵn sàng', exact=True)).to_be_visible(timeout=30000)
            # Provider reports a real-shaped income/expense after the opening instant.
            for i, direction, amount in [(11, 'in', 20000), (12, 'out', 5000)]:
                provider.rows.append({'id': str(UUID(int=i)), 'bank_account_id': str(UUID(int=1)),
                    'transfer_type': direction, 'amount_in': amount if direction == 'in' else 0,
                    'amount_out': amount if direction == 'out' else 0,
                    'transaction_date': datetime.now(timezone.utc).isoformat(), 'transaction_content': 'DEMO',
                    'reference_number': None, 'accumulated': None})
            button('Kiểm tra giao dịch mới')
            wait_for(lambda: context.request.get(base + '/transactions').json()['total'] == 2)
            expect(page.get_by_text('Ví ngân hàng đã sẵn sàng', exact=True)).to_be_visible()
            assert context.request.get(base + '/balances').json()['bank_vnd'] == 1015000
            provider.fail = True
            button('Kiểm tra giao dịch mới')
            wait_for(lambda: connection()['last_error'] is not None)
            expect(page.get_by_text('Ví ngân hàng đã sẵn sàng', exact=True)).to_have_count(0, timeout=10000)
            provider.fail = False
            button('Kiểm tra giao dịch mới')
            expect(page.get_by_text('Ví ngân hàng đã sẵn sàng', exact=True)).to_be_visible(timeout=30000)
            assert context.request.get(base + '/transactions').json()['total'] == 2
            page.screenshot(path=output / 'complete.png', full_page=True)
            button('Xem ví của tôi')
            # Existing shell lands on dashboard after onboarding, then opens wallets.
            page.get_by_role('button', name='Ví', exact=True).click(force=True)
            expect(page.get_by_text('Ngân hàng của bạn', exact=True)).to_be_visible()
            for width in (390, 768, 1360, 1920):
                page.set_viewport_size({'width': width, 'height': 1000})
                page.screenshot(path=output / f'wallet-{width}.png', full_page=True)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.set_viewport_size({'width': 1360, 'height': 1000})
            button('Quản lý kết nối')
            expect(page.get_by_text('Ví ngân hàng đã sẵn sàng', exact=True)).to_be_visible()
            button('Cập nhật mã kết nối')
            expect(page.get_by_label('Mã kết nối SePay — API token', exact=True)).to_have_value('')
            button('Thiết lập sau')
            assert not errors, errors
        except Exception:
            page.screenshot(path=output / 'failure.png', full_page=True)
            (output / 'failure-semantics.txt').write_text(page.locator('body').aria_snapshot(), encoding='utf-8')
            raise
        finally:
            context.close()
