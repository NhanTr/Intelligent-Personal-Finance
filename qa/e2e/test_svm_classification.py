"""SVM UI on an isolated database; no real banking writes."""
from pathlib import Path
from datetime import datetime
import re
from playwright.sync_api import expect
from qa.e2e.test_google_browser import google_server
from scripts.ci.run_flutter_acceptance import fill


def test_svm_preview_save_and_review(browser, tmp_path, monkeypatch):
    output = Path('.cache/svm-evidence')
    output.mkdir(parents=True, exist_ok=True)
    with google_server(tmp_path, monkeypatch) as (base, provider):
        context = browser.new_context(viewport={'width':1360,'height':1000}, locale='vi-VN')
        page = context.new_page()
        page.set_default_timeout(30000)
        errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        def button(name):
            target=page.get_by_role('button',name=name,exact=True)
            expect(target).to_be_enabled()
            target.click(force=True)
        try:
            page.goto(base)
            button('Đăng nhập với Google')
            button('Thiết lập sau')
            button('Thu chi')
            button('Thêm giao dịch')
            button('Thời điểm nâng cao')
            fill(page,'Thời điểm (ISO-8601)',datetime.now().strftime('%Y-%m-%d')+'T10:00:00+07:00')
            button('Ẩn thời điểm nâng cao')
            fill(page,'Số tiền (VND)','120000')
            fill(page,'Ghi chú','khám bệnh tại phòng khám')
            expect(page.get_by_text(re.compile('^Danh mục đề xuất:'))).to_be_visible()
            for width in (390,768,1360):
                page.set_viewport_size({'width':width,'height':1000})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                page.screenshot(path=output/f'preview-{width}.png',full_page=True)
            button('Lưu')
            expect(page.get_by_text('khám bệnh tại phòng khám',exact=False).first).to_be_attached()
            items=context.request.get(base+'/transactions').json()['items']
            assert len(items)==1 and items[0]['classification_source']=='svm'
            assert items[0]['category']=='health' and not items[0]['needs_review']
            button('Thêm giao dịch')
            button('Thời điểm nâng cao')
            fill(page,'Thời điểm (ISO-8601)',datetime.now().strftime('%Y-%m-%d')+'T10:00:00+07:00')
            button('Ẩn thời điểm nâng cao')
            fill(page,'Số tiền (VND)','50000')
            fill(page,'Ghi chú','Nguyen Van A chuyen tien')
            expect(page.get_by_text('Cần bạn xác nhận danh mục',exact=True)).to_be_visible()
            button('Lưu')
            expect(page.get_by_text('Nguyen Van A chuyen tien',exact=False).first).to_be_attached()
            items=context.request.get(base+'/transactions').json()['items']
            unknown=next(row for row in items if row['note']=='Nguyen Van A chuyen tien')
            assert unknown['needs_review']
            page.get_by_role('checkbox',name='Phân loại giao dịch Khác',exact=True).click(force=True)
            candidate=page.get_by_role('checkbox',name='Sức khỏe',exact=True)
            expect(candidate).to_be_visible()
            candidate.click(force=True)
            expect(page.get_by_text('Đã cập nhật phân loại.',exact=True).first).to_be_attached()
            confirmed=context.request.get(base+'/transactions/'+unknown['transaction_id']).json()
            assert confirmed['classification_source']=='manual' and not confirmed['needs_review']
            assert 'user_confirmed' in context.request.get(base+'/classification/feedback/export').text()
            assert not errors,errors
        except Exception:
            page.screenshot(path=output/'failure.png',full_page=True)
            (output/'failure.txt').write_text(page.locator('body').aria_snapshot(),encoding='utf-8')
            raise
        finally:
            context.close()
