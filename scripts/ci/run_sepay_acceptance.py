"""Exercise personal setup and bank/cash UI against SQLite + a simulated SePay HTTP API.

No live credentials, banks or external network are used. Only the built Flutter
client, local FastAPI and the provider HTTP adapter participate.
"""

from argparse import ArgumentParser
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import re
import os
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
import threading
import time
from uuid import UUID

from cryptography.fernet import Fernet
import httpx
from playwright.sync_api import expect, sync_playwright
import uvicorn

from finance_api.app import create_app
from finance_api.flutter_web import mount_flutter
from finance_api.db import Database
from finance_api.security import hash_password
from finance_api.sepay_client import SePayClient
from finance_api.webhook_gateway import create_gateway

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.ci.run_flutter_acceptance import button as click_button, press

AID, BID = str(UUID(int=1)), str(UUID(int=2))
DEMO_TOKEN = 'simulated-provider-token'


class NoWait:
    def wait(self):
        pass


@contextmanager
def serve(app):
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning'))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
    thread.start()
    try:
        until = time.monotonic() + 30
        while not server.started:
            if not thread.is_alive() or time.monotonic() > until:
                raise RuntimeError('Local server did not start')
            time.sleep(.05)
        yield f'http://127.0.0.1:{port}'
    finally:
        server.should_exit = True
        thread.join(timeout=30)
        sock.close()
        assert not thread.is_alive(), 'Local server did not stop'


def main():
    parser = ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--web-dir', type=Path, default=ROOT / 'mobile/build/web')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    key = Fernet.generate_key().decode()
    rows = []
    observed = []

    def provider(request):
        observed.append((request.method, request.url.path))
        assert request.headers['authorization'] == 'Bearer ' + DEMO_TOKEN
        if request.url.path.endswith('/bank-accounts'):
            data = [{'id': AID, 'bank_code': 'MBBank', 'account_number': '111', 'account_holder_name': 'PERSONAL DEMO'},
                    {'id': BID, 'bank_code': 'VCB', 'account_number': '222', 'account_holder_name': 'PERSONAL DEMO'}]
        else:
            data = [r for r in rows if r['bank_account_id'] == request.url.params['bank_account_id']]
        return httpx.Response(200, json={'data': data, 'meta': {'pagination': {'has_more': False}}})

    with TemporaryDirectory(prefix='somay-sepay-') as directory:
        db = Database(Path(directory) / 'personal.sqlite3')
        db.initialize()
        with db.connect() as conn, conn:
            conn.execute('INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)',
                         ('personal-demo', hash_password('local-test-password'), datetime.now(timezone.utc).isoformat()))
        adapter = SePayClient(transport=httpx.MockTransport(provider), limiter=NoWait())
        app = create_app(db.path, sepay_key=key, sepay_client=adapter, start_worker=True)
        mount_flutter(app, args.web_dir)
        previous_key = os.environ.get('FINANCE_SEPAY_KEY')
        os.environ['FINANCE_SEPAY_KEY'] = key
        gateway = create_gateway(db.path)
        if previous_key is None:
            os.environ.pop('FINANCE_SEPAY_KEY', None)
        else:
            os.environ['FINANCE_SEPAY_KEY'] = previous_key
        with serve(app) as base, serve(gateway) as gateway_base, sync_playwright() as playwright:
            from dataclasses import replace
            app.state.settings = replace(app.state.settings, app_origin=base)
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={'width': 1360, 'height': 1000}, locale='vi-VN')
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.set_default_timeout(25000)
            def wait_for(predicate, description, timeout=25):
                until=time.monotonic()+timeout
                while time.monotonic()<until:
                    if predicate(): return
                    page.wait_for_timeout(100)
                raise AssertionError(description)

            def button(name): click_button(page, name)
            def theme(name):
                button('Giao diện')
                press(page.get_by_role('menuitemcheckbox',name=name,exact=True))
            def locked_field(name):
                field=page.get_by_label(name,exact=True)
                press(field)
                expect(field).to_have_js_property('readOnly',True)
                before=field.input_value()
                page.keyboard.press('ControlOrMeta+A')
                page.keyboard.insert_text('1')
                expect(field).to_have_value(before)
            def fill(name,value):
                field=page.get_by_label(name,exact=True)
                for attempt in range(3):
                    press(field)
                    page.wait_for_timeout(150)
                    page.keyboard.press('ControlOrMeta+A')
                    page.keyboard.insert_text(value)
                    try:
                        expect(field).to_have_value(value,timeout=1500)
                        return
                    except AssertionError:
                        if attempt==2:
                            raise

            def response(method,path,action,status=200):
                with page.expect_response(lambda r:r.request.method==method and r.url.split('?')[0]==base+path) as captured:
                    action()
                result=captured.value
                assert result.status==status,(method,path,result.status,result.text())
                return result.json() if status!=204 else None
            try:
                page.goto(base)
                if httpx.get(base+'/auth/config').json()['google_enabled']:
                    button('Dùng tài khoản hiện có')
                fill('Tên đăng nhập','personal-demo')
                fill('Mật khẩu','local-test-password')
                login=response('POST','/auth/web/login',lambda:button('Vào không gian tài chính'))
                expect(page.get_by_text(re.compile(r'^personal-demo(?:\s|$)')).first).to_be_attached()
                expect(page.get_by_text(re.compile(r'^U001(?:\s|$)'))).to_have_count(0)
                headers={'Authorization':'Bearer '+next(c['value'] for c in page.context.cookies() if c['name']=='somay_session')}
                press(page.get_by_text('Ví',exact=True).first)
                response('POST','/wallets',lambda:button('Tạo ví tiền mặt'))
                with httpx.Client(base_url=base,headers=headers) as http:
                    cash=http.get('/wallets').json()['items'][0]
                    opened=datetime.now(timezone(timedelta(hours=7)))-timedelta(days=1)
                    opening=opened.isoformat()
                    # The actual cash checkpoint form is exercised in the browser.
                    button('Xác nhận số dư')
                    fill('Số dư (VND)','500000')
                    fill('Ngày',opened.strftime('%d/%m/%Y'))
                    fill('Giờ',opened.strftime('%H:%M'))
                    response('PUT',f"/wallets/{cash['wallet_id']}/opening-balance",lambda:button('Xác nhận'))
                    button('Liên kết ngân hàng')
                    button('Tôi đã liên kết trên SePay')
                    fill('Mã kết nối SePay — API token',DEMO_TOKEN)
                    connected=response('PUT','/integrations/sepay',lambda:button('Kiểm tra và tiếp tục'))
                    cid=connected['connection']['connection_id']
                    secret=connected['webhook_secret']
                    expect(page.get_by_label('Mã kết nối SePay — API token',exact=True)).to_have_count(0)
                    press(page.get_by_role('checkbox',name=re.compile(r'MBBank · 111')))
                    press(page.get_by_role('checkbox',name=re.compile(r'VCB · 222')))
                    selected=response('POST','/integrations/sepay/accounts',lambda:button('Theo dõi tài khoản đã chọn'))
                    for a in selected['connection']['accounts']:
                        r=http.put(f"/wallets/{a['wallet_id']}/opening-balance",json={'amount_vnd':1000000,'as_of':opening})
                        assert r.status_code==200,r.text
                    expect(page.get_by_text('Xác nhận số dư',exact=True).first).to_be_attached()
                    button('Thiết lập sau')
                    button('Quản lý nâng cao')
                    press(page.get_by_role('switch',name=re.compile('Webhook nâng cao')))
                    fill('Địa chỉ HTTPS tunnel','https://simulated.example.test')
                    response('POST','/integrations/sepay/webhook-url',lambda:button('Cập nhật địa chỉ webhook'))
                    at=(datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat()
                    for i,aid,direction in ((10,AID,'out'),(11,BID,'in')):
                        rows.append({'id':str(UUID(int=i)),'bank_account_id':aid,'transfer_type':direction,
                                     'amount_in':100000 if direction=='in' else 0,'amount_out':100000 if direction=='out' else 0,
                                     'transaction_date':at,'transaction_content':'CAFE acceptance','reference_number':None,'accumulated':0})
                    body=json.dumps({'id':123,'gateway':'MBBank','transactionDate':datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                                     'accountNumber':'111','transferType':'out','transferAmount':100000}).encode()
                    ts=str(int(time.time()))
                    signature='sha256='+hmac.new(secret.encode(),ts.encode()+b'.'+body,hashlib.sha256).hexdigest()
                    signed={'X-SePay-Signature':signature,'X-SePay-Timestamp':ts}
                    r=httpx.post(gateway_base+'/webhooks/sepay/'+cid,content=body,headers=signed)
                    assert r.status_code==200,r.text
                    wait_for(lambda: http.get('/balances').json()['complete'], 'Background worker did not complete synchronization')
                    assert httpx.post(gateway_base+'/webhooks/sepay/'+cid,content=body,headers=signed).status_code==200
                    assert httpx.post(gateway_base+'/webhooks/sepay/'+cid,content=body+b' ',headers=signed).status_code==401
                    assert httpx.get(gateway_base+'/auth/login').status_code==404
                    assert httpx.get(gateway_base+'/openapi.json').status_code==404
                    with db.connect() as connection:
                        assert connection.execute('SELECT COUNT(*) FROM webhook_inbox').fetchone()[0]==1
                    assert http.get('/transactions').json()['total']==2
                    balance=http.get('/balances').json()
                    assert balance['complete'] and balance['total_vnd']==2500000,balance
                    response('GET','/balances',lambda:button('Tải lại số dư'))
                    theme('Tối')
                    page.screenshot(path=args.output/'sepay-settings-1360.png',full_page=True)
                    response('POST','/transfers',lambda:button('Xác nhận'))
                    assert http.get('/stats').json()['totals']['expense_vnd']==0
                    press(page.get_by_text('Thu chi',exact=True).first)
                    press(page.get_by_role('button',name=re.compile('^Thao tác với ')).first)
                    expect(page.get_by_role('menuitem',name='Xóa',exact=True)).to_have_count(0)
                    expect(page.get_by_role('menuitem',name='Hủy liên kết chuyển nội bộ',exact=True)).to_be_attached()
                    press(page.get_by_role('menuitem',name='Sửa',exact=True))
                    locked_field('Số tiền (VND)')
                    expect(page.get_by_role('button',name='Chọn ngày',exact=True)).to_be_disabled()
                    locked_field('Ngày')
                    locked_field('Giờ')
                    fill('Ghi chú','Ghi chú ngân hàng sau tích hợp giao diện')
                    with page.expect_response(lambda r:r.request.method=='PATCH' and r.url.startswith(base+'/transactions/sepay-')) as edited:
                        button('Lưu')
                    assert edited.value.status==200,edited.value.text()
                    saved=edited.value.json()
                    assert saved['amount_vnd']==100000 and saved['is_internal_transfer'] is True,saved
                    assert saved['note']=='Ghi chú ngân hàng sau tích hợp giao diện',saved
                    # Server-side money lock is tested with real authenticated requests.
                    transaction='sepay-'+str(UUID(int=10))
                    assert http.patch('/transactions/'+transaction,json={'amount_vnd':1}).status_code==409
                    assert http.delete('/transactions/'+transaction).status_code==409
                    assert '/transactions/import' not in http.get('/openapi.json').json()['paths']
                    page.set_viewport_size({'width':390,'height':844})
                    press(page.get_by_role('tab',name='Ví',exact=True))
                    expect(page.get_by_role('button',name='Tùy chọn tài khoản personal-demo',exact=True)).to_be_attached()
                    expect(page.get_by_role('button',name=re.compile(r'^Tùy chọn tài khoản U001'))).to_have_count(0)
                    theme('Sáng')
                    page.screenshot(path=args.output/'sepay-settings-390.png',full_page=True)
                    assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
                    page.mouse.move(180, 300)
                    page.mouse.wheel(0, -10000)
                    page.wait_for_timeout(500)
                    button('Ẩn quản lý nâng cao')
                    page.mouse.wheel(0, 900)
                    page.wait_for_timeout(500)
                    page.get_by_role('button', name='Ngắt kết nối', exact=True).scroll_into_view_if_needed()
                    button('Ngắt kết nối')
                    confirmation = page.get_by_role('alertdialog')
                    expect(confirmation).to_be_visible()
                    response('DELETE','/integrations/sepay',
                             lambda: confirmation.get_by_role('button',name='Ngắt kết nối',exact=True).click(),204)
                    assert http.get('/integrations/sepay').json()['connection']['status']=='disconnected'
                assert not errors,errors
                assert all(method=='GET' for method,path in observed)
                receipt={'personal_login':True,'cash_checkpoint_ui':True,'token_settings_ui':True,
                         'account_selection_ui':True,'hmac_webhook':True,'v2_sync':True,'total_vnd':2500000,
                         'worker_background':True,'separate_gateway':True,'duplicate_webhook':True,'tampered_webhook_rejected':True,
                         'internal_transfer_ui':True,'bank_fact_locks':True,'csv_removed':True,
                         'bank_editor_locks_ui':True,'bank_note_edit_ui':True,'theme_switching_ui':True,
                         'personal_account_label_ui':True,
                         'disconnect_ui':True,'viewports':[1360,390],'horizontal_overflow':False,
                         'provider':'simulated httpx transport','live_bank_tested':False}
                (args.output/'receipt.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
                print(json.dumps(receipt))
            except Exception:
                page.screenshot(path=args.output/'failure.png')
                (args.output/'semantics.txt').write_text(page.locator('body').aria_snapshot(),encoding='utf-8')
                raise
            finally:
                browser.close()
                adapter.close()


if __name__=='__main__':
    main()
