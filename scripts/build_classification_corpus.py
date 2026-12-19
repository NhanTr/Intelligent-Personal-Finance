"""Reproducible authored demonstration corpus, NOT real bank training data.

Each semantic seed and all six surface variants stay in a single split.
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
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    print(f'Wrote {len(rows)} authored variants in 240 semantic groups to {path}')


if __name__ == '__main__':
    build(ROOT / 'data/classification/demo.csv')
