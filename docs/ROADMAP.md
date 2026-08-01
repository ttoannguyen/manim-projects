# Lộ trình

## Milestone 0 — Hợp đồng nền tảng

- [x] Xác định goal và phạm vi MVP.
- [x] Phác thảo kiến trúc.
- [x] Xác định public API.
- [x] Version hóa `SceneSpec`.
- [x] Chọn chiến lược LLM ban đầu.
- [x] Ghi nhận yêu cầu sandbox.

Điều kiện hoàn thành: tài liệu và schema nhất quán, đủ để bắt đầu code.

## Milestone 1 — Vertical slice cục bộ

- [x] Tạo Python package.
- [x] Parse và validate `SceneSpec`.
- [x] Viết một `SceneSpec` demo bằng tay.
- [x] Sinh mã Manim từ demo.
- [ ] Render PNG và MP4 cục bộ.
- [x] Lưu artifact theo revision.
- [x] Có test cho schema và pipeline.

Điều kiện hoàn thành: một command cục bộ biến `SceneSpec` thành PNG và MP4.

## Milestone 2 — LLM

- [ ] Implement `LLMProvider`.
- [ ] Implement Groq provider.
- [ ] Prompt tạo `SceneSpec` strict.
- [ ] Prompt sinh mã Manim.
- [ ] Repair một lần khi render lỗi.
- [ ] Theo dõi token, latency và kết quả.

Điều kiện hoàn thành: prompt toán học tạo được preview mà không sửa code thủ
công.

## Milestone 3 — API bất đồng bộ

- [ ] `POST /v1/animations`.
- [ ] `GET /v1/animations/{id}`.
- [ ] `POST /v1/animations/{id}/revisions`.
- [ ] `GET /v1/jobs/{id}`.
- [ ] `GET /v1/artifacts/{id}`.
- [ ] Local job runner và trạng thái job.
- [ ] Error format thống nhất.

Điều kiện hoàn thành: client có thể tạo và theo dõi animation qua HTTP.

## Web MVP — giao diện kiểm thử

- [x] React + TypeScript + Tailwind Studio.
- [x] Form prompt và inspector cho SceneSpec/mã Manim/artifact.
- [x] LLM admin CRUD và chọn provider active.
- [x] Lưu cấu hình trong SQLite.
- [x] Mã hóa API key và không trả key qua API.
- [x] Demo provider để test không cần credential.
- [ ] Authentication/authorization cho admin khi mở ra network.

## Milestone 4 — Sandbox

- [ ] Container renderer không có network.
- [ ] CPU/RAM/time/disk limits.
- [ ] AST validation và import allowlist.
- [ ] Artifact extraction an toàn.
- [ ] Test escape, file access và resource exhaustion.

Điều kiện hoàn thành: mã không tin cậy không chạy trên API host.

## Milestone 5 — Demo và benchmark

- [ ] Demo toán học.
- [ ] Demo thuật toán.
- [ ] Demo diagram kỹ thuật.
- [ ] Đo tỷ lệ render thành công.
- [ ] Đo thời gian tới preview.
- [ ] Đo chi phí LLM trung bình.
- [ ] Kiểm tra lỗi chữ chồng và vật thể bị cắt.

Điều kiện hoàn thành: đạt các thước đo trong `GOAL.md`.

## Sau MVP

- Gemini fallback.
- SSE hoặc webhook.
- Voice-over và phụ đề.
- Image generation cho asset.
- AI kiểm tra frame và tự sửa bố cục.
- Web storyboard/timeline editor.
- PostgreSQL, Redis và object storage.
- Multi-user, phân quyền và billing.
