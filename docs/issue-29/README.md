# Hồ sơ bảo vệ Sổ Mây

Dành cho ba thành viên nhóm khi chuẩn bị và trình bày trước hội đồng. Số liệu trong thư mục này thay cho số liệu cũ ở
`docs/issue-25` và `docs/issue-27` khi hai nơi khác nhau.

| Cần gì | Mở |
|---|---|
| Trả lời "hệ thống thông minh ở chỗ nào?" | [Bảng tiêu chí](bang-tieu-chi.md) |
| Tập trình bày 10 phút hoặc 3 phút, và khi mất mạng | [Kịch bản](kich-ban.md) |
| Chuẩn bị câu hỏi phản biện | [Hỏi và đáp](hoi-dap.md) |
| Làm slide | [Nội dung từng slide](noi-dung-slide.md), [ảnh và video sáu bước](demo/) |
| Viết báo cáo | [Chương hệ thống thông minh](chuong-he-thong-thong-minh.md) |
| Đo phân loại trên nhãn độc lập (Nhân, Duy) | [Hướng dẫn gán nhãn](gan-nhan.md) |
| Đối chiếu phân loại với sao kê thật (Khoa) | [Thử trên một sao kê thật](../SVM_CATEGORIZATION.md#thử-trên-một-sao-kê-thật) |

> **Cần soát lại trước khi dùng (từ API 0.16.0):** ứng dụng chỉ còn dự báo **cuối tháng**, không còn dự báo 7 ngày. Trong thư mục này, mọi số về
> "tuần" của F3 (WAPE 74,7% so với 123,3%, 10/10 điều kiện, tài khoản trình diễn lệch 42%) là kết quả của mô hình 7 ngày, không phải của màn hình
> hiện tại. Số của mô hình cuối tháng nằm ở `artifacts/month_outlook/month-v1.0.0/holdout_report.json`. Ảnh `demo/buoc-3-du-bao.png`,
> `demo/buoc-6-da-hoc.png` và video `demo/sau-buoc.webm` quay giao diện cũ, cần chụp lại. Kịch bản bước 3 đã sửa; slide, hỏi đáp và chương báo cáo chưa sửa.

## Chia phần

| Người | Phần trình bày | Việc cần xong trước ngày thi |
|---|---|---|
| Khoa | Bài toán, kiến trúc, dự báo, kết luận | Chạy thử trọn kịch bản trên máy trình chiếu |
| Duy | Thao tác trên ứng dụng | Slide, 100 nhãn, tập đủ sáu bước trong 5 phút |
| Nhân | Số đo và giới hạn | Đọc lại số liệu v1 và v3, 100 nhãn |

## Ba quy tắc khi nói số liệu

1. Luôn nói số đo được **trên dữ liệu nào**: mô phỏng, tài khoản ngân hàng công khai, hay tài khoản trình diễn.
2. Tài khoản trình diễn là **mô phỏng**. Nó cho thấy hệ thống hoạt động ra sao, không chứng minh độ chính xác thực tế.
3. Không mở tài khoản cá nhân hay dữ liệu ngân hàng của thành viên khi trình bày. Chỉ được mở [tài khoản minh chứng đã che tên](../SVM_CATEGORIZATION.md#dựng-tài-khoản-minh-chứng), do chính chủ sao kê mở.
