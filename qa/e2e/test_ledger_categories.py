"""Real Flutter UI against isolated account data, never the live preview DB."""
from pathlib import Path
import re

from playwright.sync_api import expect

from qa.e2e.test_google_browser import google_server
from scripts.ci.run_flutter_acceptance import button as click_button, fill, press, vietnam_today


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
            click_button(page,name)
        try:
            page.goto(base)
            button('Đăng nhập với Google')
            button('Thiết lập sau')
            expect(page.get_by_text('Tổng quan tài chính',exact=True)).to_be_visible()
            csrf=context.request.get(base+'/auth/session').json()['csrf_token']
            headers={'Origin':base,'X-CSRF-Token':csrf}
            stamp=vietnam_today()+'T10:00:00+07:00'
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
            expect(page.get_by_text('Xem thêm · Đang hiển thị 12/35',exact=True)).to_be_attached()
            page.mouse.move(680, 500)
            for _ in range(30):
                if page.get_by_text('Đã hiển thị tất cả 35 giao dịch',exact=True).count():
                    break
                page.mouse.wheel(0, 900)
                page.wait_for_timeout(300)
            expect(page.get_by_text('Đã hiển thị tất cả 35 giao dịch',exact=True)).to_be_attached()
            for i in range(35):
                expect(page.get_by_text(re.compile(f'^Cà phê sáng {i:03}'))).to_have_count(1)
            button('Bộ lọc')
            fill(page,'Số tiền từ (VND)','60.000')
            fill(page,'Số tiền đến (VND)','50.000')
            button('Áp dụng')
            expect(page.get_by_text('Số tiền đến phải lớn hơn hoặc bằng số tiền từ.',exact=True).first).to_be_attached()
            fill(page,'Số tiền từ (VND)','50.000')
            button('Áp dụng')
            expect(page.get_by_text('35 giao dịch · Không tính chuyển nội bộ vào thu/chi',exact=True)).to_be_attached()
            # Direct category action; keyboard search and custom creation.
            press(page.get_by_role('checkbox',name=re.compile('Phân loại giao dịch')).first)
            button('Tạo danh mục')
            fill(page,'Tên danh mục','Cà phê cá nhân')
            press(page.get_by_role('button',name=re.compile('^Thuộc nhóm')))
            press(page.get_by_role('menuitem',name='Ăn uống',exact=True))
            button('Lưu danh mục')
            expect(page.get_by_text('Đã cập nhật phân loại.',exact=True).first).to_be_attached()
            items=context.request.get(base+'/transactions?q=ca%20phe').json()['items']
            changed=[r for r in items if r['custom_category_id']]
            assert len(changed)==1 and changed[0]['category']=='food' and changed[0]['classification_source']=='manual'
            button('Danh mục & quy tắc')
            press(page.get_by_role('checkbox',name='Quy tắc tự động',exact=True))
            button('Thêm quy tắc')
            fill(page,'Nội dung có từ khóa','HIGHLANDS')
            button('Chọn danh mục')
            press(page.get_by_role('button',name=re.compile('^Cà phê cá nhân')))
            button('Lưu quy tắc')
            rules=context.request.get(base+'/category-rules').json()['items']
            assert len(rules)==1 and rules[0]['custom_category_id']==changed[0]['custom_category_id']
            # Close management; cross-page navigation preserves current filters.
            button('Đóng')
            button('Tổng quan');button('Thu chi')
            press(page.get_by_label('Tìm giao dịch',exact=True))
            expect(page.get_by_label('Tìm giao dịch',exact=True)).to_have_value('ca phe')
            button('Bộ lọc')
            press(page.get_by_role('checkbox',name='Cà phê cá nhân',exact=True))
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
            expect(page.get_by_role('button',name=re.compile('^Cà phê cá nhân Chi · Nhóm Ăn uống · Đã lưu trữ'))).to_be_attached()
            button('Đóng')
            page.reload()
            # A reload stays on the ledger.
            expect(page.get_by_role('checkbox',name='Phân loại giao dịch Cà phê cá nhân',exact=True)).to_be_attached()
            expect(page).to_have_url(re.compile('#/thu-chi$'))
            # A category added later files what was waiting for an answer, without asking.
            waiting=context.request.post(base+'/transactions',headers=headers,data={
                'transaction_id':'a-waiting','timestamp':stamp,'type':'expense','amount_vnd':20000,
                'is_internal_transfer':False,'classification_mode':'auto','note':'tra no Lan'})
            assert waiting.status==201 and waiting.json()['needs_review'],waiting.text()
            button('Danh mục & quy tắc')
            button('Tạo danh mục')
            fill(page,'Tên danh mục','Trả nợ')
            button('Lưu danh mục')
            expect(page.get_by_role('button',name=re.compile('^Trả nợ Chi · Nhóm Khác'))).to_be_attached()
            filed=context.request.get(base+'/transactions/a-waiting').json()
            assert (filed['custom_category_name'],filed['classification_source'],filed['needs_review'])==('Trả nợ','rule',False)
            button('Đóng')
            expect(page.get_by_role('checkbox',name='Phân loại giao dịch Trả nợ',exact=True)).to_be_attached()
            page.screenshot(path=output/'auto-filed.png',full_page=True)
            # Deleting asks first, keeps the transaction and frees only that category.
            button('Danh mục & quy tắc')
            press(page.get_by_role('button',name='Xóa danh mục',exact=True).first)
            expect(page.get_by_text(re.compile('1 giao dịch đang dùng sẽ được giữ lại và chuyển về nhóm Khác'))).to_be_attached()
            button('Hủy')
            assert len(context.request.get(base+'/custom-categories').json()['items'])==2
            press(page.get_by_role('button',name='Xóa danh mục',exact=True).first)
            button('Xóa')
            expect(page.get_by_role('button',name=re.compile('^Trả nợ Chi · Nhóm Khác'))).to_have_count(0)
            kept=context.request.get(base+'/transactions/a-waiting').json()
            assert kept['custom_category_id'] is None and kept['category']=='other' and kept['amount_vnd']==20000
            assert kept['needs_review']
            assert [c['name'] for c in context.request.get(base+'/custom-categories').json()['items']]==['Cà phê cá nhân']
            button('Đóng')
            assert not errors,errors
        except Exception:
            page.screenshot(path=output/'failure.png',full_page=True)
            (output/'failure.txt').write_text(page.locator('body').aria_snapshot(),encoding='utf-8')
            raise
        finally:
            context.close()
