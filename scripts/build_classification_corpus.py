"""Reproducible authored demonstration corpus, NOT real bank training data.

Each semantic seed and all six surface variants stay in a single split. SEEDS are things a person types;
SHOPS are names as they appear on a bank line, written from general knowledge of how Vietnamese shops are
named. No name was copied from anyone's statement.
No LLM/API or private transactions are used. Labels are authored, not independent
human annotations. Report this limitation with all evaluation results.
"""
import csv
import random
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from finance_ml.models.categorization import normalize_content

SEEDS = {
 'food': 'bún bò bữa trưa|cơm văn phòng bữa trưa|phở bò buổi sáng|bánh mì ăn sáng|trà sữa chiều nay|cà phê sáng tại quán|ăn tối nhà hàng|đồ ăn giao tận nhà|bún chả ăn trưa|cơm gà ăn tối|mì quảng bữa sáng|bánh cuốn ăn sáng|cafe mang đi|cơm phần tại căn tin|lẩu cùng bạn bè|bánh ngọt ăn nhẹ|nước uống tại quán|đặt suất ăn trưa|bữa tối quán chay|sữa chua tráng miệng',
 'transport': 'xăng xe máy|vé xe buýt tháng|taxi đi sân bay|gửi xe tại bãi|vé tàu về quê|xe ôm đi làm|phí đường bộ xe|đổ dầu ô tô|vé xe khách liên tỉnh|phí đỗ xe tầng hầm|chuyến xe công nghệ|cước taxi buổi tối|vé tàu điện nội đô|tiền xăng đi làm|thuê xe đạp đi lại|phí cầu đường|gửi xe máy tháng|vé xe bus đi học|nạp nhiên liệu xe|vé xe về nhà',
 'housing': 'tiền thuê nhà tháng này|thuê phòng trọ|cọc thuê căn hộ|phí quản lý chung cư|sửa mái nhà bị dột|thuê căn hộ ở|tiền phòng trọ tháng tới|phí bảo trì nhà ở|sửa cửa nhà|sơn tường căn hộ|trả chủ nhà tiền thuê|thuê chỗ ở tháng này|sửa đường ống trong nhà|phí dịch vụ chung cư|thuê phòng ở ký túc xá|đặt cọc nhà trọ|sửa chữa nhà ở|bảo dưỡng căn hộ|tiền thuê chỗ ở|phí vệ sinh tòa nhà',
 'utilities': 'tiền điện sinh hoạt|hóa đơn nước sinh hoạt|cước internet tháng này|nạp cước điện thoại|hóa đơn truyền hình cáp|tiền gas nấu ăn|gia hạn mạng internet|đóng tiền nước sạch|thanh toán cước wifi|hóa đơn điện gia đình|cước di động trả sau|gói dữ liệu điện thoại|phí mạng cáp quang|tiền nước chung cư|nạp điện thoại trả trước|đóng cước truyền hình|tiền điện tháng trước|gia hạn gói wifi|đổi bình gas gia đình|cước viễn thông tháng này',
 'shopping': 'mua áo sơ mi|mua quần jeans|đặt đôi giày thể thao|mua túi xách|mua bàn phím máy tính|đặt tai nghe bluetooth|mua đồ gia dụng|mua mỹ phẩm dưỡng da|đặt hàng quần áo|mua đồng hồ đeo tay|mua nồi cơm điện|mua chuột máy tính|mua áo khoác|mua giày đi làm|đặt kệ để đồ|mua điện thoại mới|mua váy dự tiệc|mua vali du lịch|đặt kem chống nắng|mua khăn tắm mới',
 'entertainment': 'vé xem phim tối nay|gia hạn netflix|vé ca nhạc cuối tuần|vé công viên giải trí|nạp game giải trí|thuê sân bóng cuối tuần|vé bảo tàng tham quan|dịch vụ nghe nhạc trực tuyến|karaoke cùng bạn bè|vé xem kịch|vé triển lãm nghệ thuật|phim trực tuyến tháng này|mua trò chơi điện tử|vé xem biểu diễn|đăng ký spotify|vé khu vui chơi|chơi bowling cuối tuần|vé rạp chiếu phim|dịch vụ giải trí trực tuyến|vé hòa nhạc tối nay',
 'health': 'khám bệnh tại phòng khám|mua thuốc theo đơn|viện phí điều trị|xét nghiệm máu|khám răng định kỳ|tiêm vaccine|mua thuốc nhà thuốc|khám sức khỏe tổng quát|chụp x quang|vật lý trị liệu|thuốc điều trị cảm|khám mắt đo thị lực|chi phí bệnh viện|đóng tiền khám bác sĩ|mua dụng cụ y tế|điều trị nha khoa|xét nghiệm tại bệnh viện|thuốc đau dạ dày|khám chuyên khoa|tiền giường bệnh',
 'education': 'học phí đại học|khóa học tiếng anh|mua giáo trình học tập|lệ phí thi chứng chỉ|học phí trung tâm ngoại ngữ|mua sách luyện thi|khóa học lập trình|đăng ký lớp kỹ năng|tiền học thêm|lệ phí thi học kỳ|học phí cao học|khóa đào tạo nghề|mua tài liệu môn học|đăng ký thi tiếng anh|học phí trường học|lớp luyện thi chứng chỉ|mua sách giáo khoa|khóa học thiết kế|lệ phí nhập học|học phí lớp bồi dưỡng',
 'salary': 'nhận lương tháng này|công ty trả lương|lương nhân viên tháng trước|tiền công làm việc|lương thử việc|thanh toán tiền công dự án|nhận lương làm thêm|lương theo hợp đồng|tiền công ca tối|công ty chuyển lương tháng|lương cơ bản kỳ này|nhận tiền công lao động|lương tháng tại doanh nghiệp|tiền công việc bán thời gian|trả lương kỳ hai|lương làm việc tuần này|tiền công hỗ trợ dự án|lương làm thêm giờ|nhận lương từ cơ quan|thanh toán lương hợp đồng',
 'bonus': 'thưởng hiệu suất công việc|thưởng tết công ty|nhận thưởng doanh số|thưởng dự án hoàn thành|tiền thưởng cuối năm|thưởng lễ công ty|nhận thưởng thành tích|thưởng chuyên cần|thưởng vượt chỉ tiêu|công ty thưởng quý|tiền thưởng sáng kiến|thưởng kết quả kinh doanh|nhận thưởng năng suất|thưởng doanh thu tháng|thưởng thi đua|tiền thưởng nhân viên xuất sắc|thưởng hoàn thành nhiệm vụ|nhận thưởng quý này|thưởng dịp lễ tết|thưởng hoàn thành kế hoạch',
 'expense_other': 'chuyển tiền theo yêu cầu|gửi tiền cá nhân|giao dịch chuyển khoản|nội dung không rõ|thanh toán khoản khác|gửi lại số tiền|chi khoản chưa ghi chú|chuyển tiền cho người quen|thanh toán theo thỏa thuận|khoản chi không xác định|gửi khoản đã hẹn|chuyển khoản thành công|chi tiền theo đề nghị|gửi tiền giúp bạn|giao dịch cá nhân|thanh toán mã tham chiếu|chuyển khoản bổ sung|chi khoản còn lại|gửi số tiền còn thiếu|thanh toán theo thông báo',
 'income_other': 'nhận chuyển khoản cá nhân|người quen gửi tiền|nhận tiền hoàn trả|tiền được tặng|nhận lại khoản ứng trước|bán đồ cũ nhận tiền|thu khoản chưa rõ|nhận khoản thanh toán khác|tiền hoàn đơn hàng|nhận tiền theo thỏa thuận|thu tiền chưa ghi chú|nhận chuyển tiền thành công|nhận lại tiền cọc|thu khoản bổ sung|nhận quà bằng tiền|thu tiền người quen trả|nhận tiền hoàn vé|thu khoản theo thông báo|nhận tiền từ bạn|thu khoản còn thiếu',
}

SHOPS = {
 'food': 'Quán cơm Bình Dân|Cơm niêu Sài Gòn|Cơm gà xối mỡ Hai Lúa|Cơm chay An Lạc|Phở Gia Truyền|Phở bò Nam Định|Bún bò Huế O Hoa|Bún đậu mắm tôm|Bánh mì Hòa Bình|Bánh ngọt ABC Bakery|Bánh xèo miền Tây|Bánh tráng trộn|Mì cay Hàn Quốc|Mì Quảng Hội An|Hủ tiếu Nam Vang|Lẩu nướng Hoàng Gia|Highlands Coffee|The Coffee House|Cà phê Muối|Trà sữa Gong Cha|Trà chanh Bụi Phố|Siêu thị Co.opmart|Bách hóa thực phẩm sạch|WinMart siêu thị|Chè Thái Sầu Riêng|Xôi gà Bà Chiểu|Ốc đêm Vĩnh Khánh|KFC gà rán|Nhà hàng Hải Sản Biển Đông|Tiệm trà Coffee and Tea|Kem Tràng Tiền|Gà nướng lu|Sinh tố nước ép trái cây|Cháo lòng Bà Út',
 'transport': 'Petrolimex cửa hàng xăng dầu|Xăng dầu PVOIL|Trạm xăng Comeco|Bến xe Miền Đông|Garage ô tô Thành Đạt|Sửa xe máy Honda Head|Bãi giữ xe Bến Thành|Grab chuyến xe|Be Group chuyến xe|Taxi Mai Linh|Taxi Vinasun|Xe khách Phương Trang Futa|Đường sắt Việt Nam vé tàu|Vietjet Air vé máy bay|Trạm thu phí VETC|Rửa xe Minh Phát',
 'housing': 'Nhà trọ Hòa Bình|Ban quản lý chung cư|Ký túc xá Đại học Quốc gia|Căn hộ dịch vụ cho thuê|Vật liệu xây dựng Tân Phú|Sửa chữa điện nước nhà ở|Phòng trọ sinh viên|Quản lý tòa nhà Savills',
 'utilities': 'Điện lực EVN HCMC|Cấp nước Sawaco|Viễn thông FPT Telecom internet|Viettel Telecom cước di động|VNPT Vinaphone|Mobifone trả sau|Gas Petrolimex đổi bình|Truyền hình cáp SCTV',
 'shopping': 'Shopee đơn hàng|Lazada Việt Nam|Tiki thương mại điện tử|Thế Giới Di Động|Điện máy Xanh|FPT Shop|CellphoneS|Uniqlo Việt Nam|Shop quần áo thời trang|Giày dép Biti s|Mỹ phẩm Hasaki|Guardian mỹ phẩm|Cửa hàng đồ gia dụng|Tạp hóa Cô Ba|Cửa hàng tiện lợi GS25|Đồng hồ Hải Triều',
 'entertainment': 'CGV Cinemas|Lotte Cinema|BHD Star rạp phim|Karaoke Icool|Sân bóng đá mini|Sân cầu lông|Netflix|Spotify|Steam Games nạp game|Khu du lịch Suối Tiên|Billiards Club|Khách sạn nghỉ dưỡng du lịch',
 'health': 'Nhà thuốc Long Châu|Nhà thuốc An Khang|Dược phẩm Trung Sơn Pharma|Bệnh viện Chợ Rẫy|Bệnh viện Từ Dũ|Phòng khám đa khoa|Nha khoa Kim|Trung tâm tiêm chủng VNVC|Xét nghiệm Medlatec|Mắt kính thuốc|Quầy thuốc tây|Trung tâm y tế quận',
 'education': 'Trường Đại học Bách Khoa|Học viện Tài chính|Trường Cao đẳng nghề|Trung tâm Anh ngữ ILA|Trung tâm ngoại ngữ|Nhà sách Fahasa|Nhà sách Phương Nam|Photocopy in ấn tài liệu|Văn phòng đào tạo sau đại học|Lệ phí đăng ký học phần|Coursera khóa học|Trung tâm luyện thi',
 'expense_other': 'Công ty bảo hiểm nhân thọ|Quỹ từ thiện|Kho bạc nhà nước|Công ty tài chính trả góp|Dịch vụ công chứng|Cửa hàng hoa tươi|Chuyển phát nhanh giao hàng|Công ty TNHH Thành Công|Doanh nghiệp Hoàng Long|Hộ kinh doanh Minh Anh|Công ty cổ phần Đại Việt|Cửa hàng Tuấn Kiệt',
}


def build(path: Path):
    rows = []
    for key, phrases in SEEDS.items():
        kind = 'income' if key in ('salary', 'bonus', 'income_other') else 'expense'
        category = 'other' if key.endswith('_other') else key
        groups = list(range(20))
        random.Random(42).shuffle(groups)
        splits = {g: ('train' if i < 12 else 'validation' if i < 16 else 'test') for i, g in enumerate(groups)}
        for i, phrase in enumerate(phrases.split('|')):
            variants = [phrase, phrase.upper(), normalize_content(phrase),
                        f'GD 123456789 {phrase}', f'Nội dung: {phrase}', f'{phrase} theo hóa đơn 987654321']
            for j, text in enumerate(variants):
                rows.append({'id': f'{key}-{i:02}-{j}', 'group_id': f'{key}-{i:02}',
                             'type': kind, 'content': text, 'category': category,
                             'split': splits[i], 'label_source': 'authored_demo'})
    for key, names in SHOPS.items():
        names = names.split('|')
        groups = list(range(len(names)))
        random.Random(43).shuffle(groups)
        # The same 60/20/20 shares; every split gets at least one group of each category.
        test = max(1, round(len(names) * .2))
        splits = {g: ('test' if i < test else 'validation' if i < 2 * test else 'train') for i, g in enumerate(groups)}
        for i, name in enumerate(names):
            plain = normalize_content(name)
            variants = [name, name.upper(), plain, f'{plain} chi nhanh quan', f'{name} 102', f'don hang {plain}']
            for j, text in enumerate(variants):
                rows.append({'id': f'{key}-shop-{i:02}-{j}', 'group_id': f'{key}-shop-{i:02}', 'type': 'expense', 'content': text,
                             'category': 'other' if key.endswith('_other') else key, 'split': splits[i], 'label_source': 'authored_demo'})
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    print(f"Wrote {len(rows)} authored variants in {len({r['group_id'] for r in rows})} semantic groups to {path}")


if __name__ == '__main__':
    build(ROOT / 'data/classification/demo.csv')
