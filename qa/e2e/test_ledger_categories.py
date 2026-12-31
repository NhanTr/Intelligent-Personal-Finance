"""Real Flutter UI against isolated account data, never the live preview DB."""
from datetime import datetime
from pathlib import Path
import re

from playwright.sync_api import expect

from qa.e2e.test_google_browser import google_server
from scripts.ci.run_flutter_acceptance import fill


def test_search_filter_classify_custom_category_and_rules(browser, tmp_path, monkeypatch):
    output = Path('.cache/ledger-evidence')
    output.mkdir(parents=True, exist_ok=True)
    with google_server(tmp_path, monkeypatch) as (base, provider):
        context = browser.new_context(viewport={'width':1360,'height':1000}, locale='vi-VN')
        page = context.new_page()
        page.set_default_timeout(30000)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        def button(name):
            target=page.get_by_role('button',name=name,exact=True)
            expect(target).to_be_enabled(timeout=30000)
            expect(target).to_be_visible(timeout=30000)
            target.click(force=True)
        try:
            page.goto(base)
            button('Đăng nhập với Google')
            button('Thiết lập sau')
            expect(page.get_by_text('Tổng quan tài chính',exact=True)).to_be_visible()
            csrf=context.request.get(base+'/auth/session').json()['csrf_token']
            headers={'Origin':base,'X-CSRF-Token':csrf}
            stamp=datetime.now().strftime('%Y-%m-%d')+'T10:00:00+07:00'
            for i in range(35):
                r=context.request.post(base+'/transactions',headers=headers,data={
                    'transaction_id':f'coffee-{i:03}', 'timestamp':stamp,'type':'expense','amount_vnd':50000,
                    'category':'food','is_internal_transfer':False,'note':f'Cà phê sáng {i:03}'})
                assert r.status==201,r.text()
            r=context.request.post(base+'/transactions',headers=headers,data={
                'transaction_id':'salary','timestamp':stamp,'type':'income','amount_vnd':1000000,
                'category':'salary','is_internal_transfer':False,'note':'Lương tháng'})
            assert r.status==201
            page.reload()
            button('Thu chi')
            expect(page.get_by_text('36 giao dịch · Không tính chuyển nội bộ vào thu/chi',exact=True)).to_be_attached()
            expect(page.get_by_text('1.750.000 ₫',exact=True)).to_be_attached()
            fill(page,'Tìm giao dịch','ca phe')
            expect(page.get_by_text('35 giao dịch · Không tính chuyển nội bộ vào thu/chi',exact=True)).to_be_attached()
            button('Xem thêm · Đang hiển thị 30/35')
            expect(page.get_by_text(re.compile('^Cà phê sáng 034'))).to_be_attached()
            button('Bộ lọc')
            fill(page,'Số tiền từ (VND)','60.000')
            fill(page,'Số tiền đến (VND)','50.000')
            button('Áp dụng')
            expect(page.get_by_text('Số tiền đến phải lớn hơn hoặc bằng số tiền từ.',exact=True).first).to_be_attached()
            fill(page,'Số tiền từ (VND)','50.000')
            button('Áp dụng')
            expect(page.get_by_text('35 giao dịch · Không tính chuyển nội bộ vào thu/chi',exact=True)).to_be_attached()
            # Direct category action; keyboard search and custom creation.
            page.get_by_role('checkbox',name=re.compile('Phân loại giao dịch')).first.click(force=True)
            button('Tạo danh mục')
            fill(page,'Tên danh mục','Cà phê cá nhân')
            page.get_by_role('button',name=re.compile('^Thuộc nhóm')).click(force=True)
            page.get_by_role('menuitem',name='Ăn uống',exact=True).click(force=True)
            button('Lưu danh mục')
            expect(page.get_by_text('Đã cập nhật phân loại.',exact=True).first).to_be_attached()
            items=context.request.get(base+'/transactions?q=ca%20phe').json()['items']
            changed=[r for r in items if r['custom_category_id']]
            assert len(changed)==1 and changed[0]['category']=='food' and changed[0]['classification_source']=='manual'
            button('Danh mục & quy tắc')
            page.get_by_role('checkbox',name='Quy tắc tự động',exact=True).click(force=True)
            button('Thêm quy tắc')
            fill(page,'Nội dung có từ khóa','HIGHLANDS')
            button('Chọn danh mục')
            page.get_by_role('button',name=re.compile('^Cà phê cá nhân')).click(force=True)
            button('Lưu quy tắc')
            rules=context.request.get(base+'/category-rules').json()['items']
            assert len(rules)==1 and rules[0]['custom_category_id']==changed[0]['custom_category_id']
            # Close management; cross-page navigation preserves current filters.
            button('Đóng')
            button('Tổng quan');button('Thu chi')
            page.get_by_label('Tìm giao dịch',exact=True).click(force=True)
            expect(page.get_by_label('Tìm giao dịch',exact=True)).to_have_value('ca phe')
            button('Bộ lọc')
            page.get_by_role('checkbox',name='Cà phê cá nhân',exact=True).click(force=True)
            button('Áp dụng')
            expect(page.get_by_text('1 giao dịch · Không tính chuyển nội bộ vào thu/chi',exact=True)).to_be_attached()
            for width in (390,768,1360):
                page.set_viewport_size({'width':width,'height':1000})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                page.screenshot(path=output/f'ledger-{width}.png',full_page=True)
                button('Bộ lọc')
                page.screenshot(path=output/f'filters-{width}.png',full_page=True)
                button('Đóng')
            # Archive preserves history and labels.
            page.set_viewport_size({'width':1360,'height':1000})
            button('Danh mục & quy tắc')
            button('Lưu trữ danh mục')
            expect(page.get_by_role('button',name=re.compile('^Cà phê cá nhân Ăn uống · Đã lưu trữ'))).to_be_attached()
            button('Đóng')
            page.reload();button('Thu chi')
            expect(page.get_by_role('checkbox',name='Phân loại giao dịch Cà phê cá nhân',exact=True)).to_be_attached()
            assert not errors,errors
        except Exception:
            page.screenshot(path=output/'failure.png',full_page=True)
            (output/'failure.txt').write_text(page.locator('body').aria_snapshot(),encoding='utf-8')
            raise
        finally:
            context.close()
