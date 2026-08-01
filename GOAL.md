# AI Manim Studio — Goal

## Mục tiêu

Xây dựng MVP **AI Manim Studio** cho phép người dùng nhập một mô tả bằng
ngôn ngữ tự nhiên, tự động tạo mã Manim an toàn và xuất được một video MP4
cùng ảnh preview PNG.

> Từ một prompt, người dùng có thể nhận được một video Manim có thể sử dụng
> trong vòng dưới 3 phút mà không cần tự viết Python.

## Đối tượng sử dụng

- Giáo viên và người làm nội dung giáo dục.
- Người muốn minh họa toán học, thuật toán hoặc khoa học.
- Lập trình viên cần tạo diagram và animation kỹ thuật.
- Người chưa biết Manim hoặc không muốn viết toàn bộ scene bằng Python.

## Luồng sử dụng chính

1. Người dùng nhập prompt mô tả nội dung cần minh họa.
2. AI chuyển prompt thành storyboard có cấu trúc.
3. Hệ thống chuyển storyboard thành mã Manim.
4. Mã được kiểm tra và render trong môi trường sandbox.
5. Người dùng nhận mã nguồn, ảnh preview PNG và video MP4.
6. Người dùng có thể yêu cầu chỉnh sửa bằng ngôn ngữ tự nhiên và render lại.

## Tiêu chí hoàn thành MVP

- [ ] Nhận prompt qua API hoặc một giao diện đơn giản.
- [ ] Sinh storyboard có cấu trúc từ prompt.
- [ ] Chuyển storyboard thành mã Manim hợp lệ.
- [ ] Render mã trong môi trường sandbox có giới hạn tài nguyên.
- [ ] Trả về mã nguồn Manim.
- [ ] Trả về ít nhất một ảnh preview PNG.
- [ ] Trả về video MP4 hoàn chỉnh.
- [ ] Cho phép yêu cầu chỉnh sửa và render lại.
- [ ] Có thông báo lỗi dễ hiểu khi sinh mã hoặc render thất bại.
- [ ] Có ít nhất ba demo: toán học, thuật toán và diagram kỹ thuật.

## Ngoài phạm vi MVP

- Giọng đọc AI.
- Nhạc nền và phụ đề tự động.
- Video ảnh thực hoặc text-to-video tổng quát.
- Timeline editor phức tạp.
- Cộng tác thời gian thực.
- Hệ thống nhiều người dùng, phân quyền và thanh toán.

## Nguyên tắc sản phẩm

- **Chính xác:** công thức, đồ thị và nội dung kỹ thuật phải đúng.
- **Có thể tái tạo:** cùng một storyboard phải có thể render lại ổn định.
- **Có thể chỉnh sửa:** người dùng luôn nhận được mã nguồn và có thể yêu cầu sửa.
- **An toàn:** không chạy trực tiếp mã do AI sinh trên máy chủ chính.
- **Tập trung:** ưu tiên animation giáo dục và kỹ thuật thay vì video AI tổng quát.

## Thước đo thành công

- Ít nhất 80% prompt demo render thành công mà không cần sửa mã thủ công.
- Thời gian từ prompt đến preview đầu tiên dưới 3 phút.
- Người dùng có thể hoàn thành một lần chỉnh sửa bằng ngôn ngữ tự nhiên.
- Video đầu ra không có đối tượng bị cắt hoặc chữ chồng lên nhau trong các demo.
- Mọi job render đều chạy trong môi trường cô lập và có giới hạn thời gian.

## Hướng phát triển sau MVP

Sau khi MVP ổn định, có thể bổ sung:

- Text-to-speech và đồng bộ lời đọc với animation.
- Phụ đề tự động.
- Tạo hình minh họa hoặc background bằng mô hình tạo ảnh.
- AI tự xem frame preview và sửa lỗi bố cục.
- Thư viện template cho toán học, thuật toán và diagram.
- Trình chỉnh sửa storyboard và timeline trên web.
