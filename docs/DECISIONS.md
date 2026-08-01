# Các quyết định nền tảng

## D-001: SceneSpec là nguồn dữ liệu chính

**Trạng thái:** Chấp nhận.

Mã Manim được xem là artifact sinh từ `SceneSpec`, không phải trạng thái duy
nhất của animation.

Hệ quả:

- Có thể validate trước khi sinh code.
- Dễ thay model hoặc renderer.
- Revision dễ so sánh và tái tạo.
- Schema cần được version hóa và migrate.

## D-002: Render bất đồng bộ

**Trạng thái:** Chấp nhận.

Public API trả `job_id` ngay và client polling trạng thái. Render có thể mất
vài phút nên không giữ HTTP request đồng bộ.

SSE và webhook được để sau MVP.

## D-003: Groq là provider đầu tiên

**Trạng thái:** Chấp nhận cho MVP.

Groq được chọn vì free plan, API quen thuộc, tốc độ cao và strict structured
outputs trên GPT-OSS. `LLMProvider` abstraction vẫn bắt buộc để tránh lock-in.

## D-004: Revision là immutable

**Trạng thái:** Chấp nhận.

Yêu cầu chỉnh sửa tạo revision mới. Không ghi đè source, `SceneSpec` hay
artifact của revision trước.

## D-005: Sandbox là yêu cầu trước production

**Trạng thái:** Chấp nhận.

Mã AI sinh không đáng tin cậy. Validation không đủ để tạo ranh giới bảo mật;
renderer phải được cô lập và giới hạn tài nguyên.

## D-006: Preview trước, final sau

**Trạng thái:** Chấp nhận.

Pipeline ưu tiên ảnh/video chất lượng thấp để phản hồi nhanh. Chỉ render chất
lượng cao khi preview hợp lệ hoặc người dùng yêu cầu.

