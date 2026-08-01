# Bảo mật

## Mô hình đe dọa

Mã Python do LLM sinh là dữ liệu không tin cậy. Prompt người dùng cũng có thể
cố ý yêu cầu đọc file, gọi network, chạy process hoặc tiêu thụ tài nguyên quá
mức.

## Nguyên tắc bắt buộc

1. Không chạy mã AI sinh trực tiếp trên API server.
2. Sandbox là ranh giới bảo mật chính.
3. AST validation chỉ là lớp phòng vệ bổ sung.
4. Renderer không có network theo mặc định.
5. Mỗi job có filesystem và process riêng.
6. API key chỉ nằm trong secret manager hoặc environment của API service.
7. Render worker không được nhận LLM provider key.

## Lưu LLM credential trong development

- Provider credential được mã hóa bằng Fernet trước khi ghi SQLite.
- Master key local nằm riêng tại `data/.secrets/llm-config.key`, mode `0600`.
- Không trả plaintext credential qua API; UI chỉ nhận fingerprint.
- Mất master key đồng nghĩa không thể giải mã credential đã lưu.
- Không commit database, master key hoặc artifact trong `data/`.
- Admin API MVP chỉ cho phép client loopback.

Mã hóa trong SQLite giúp tránh lộ key do copy database, nhưng không thay thế
secret manager, authentication, authorization và audit log trong production.

## Sandbox render

Mỗi job cần:

- Image/container version cố định.
- User không có quyền root.
- Root filesystem read-only nếu khả thi.
- Input mount read-only.
- Output directory riêng có quota.
- Không mount Docker socket hoặc host secrets.
- Giới hạn CPU, RAM, process count và thời gian.
- Tắt network.
- Dọn sandbox sau khi lấy artifact.

Giá trị development ban đầu:

```text
Timeout: 180 giây
Memory: 2 GB
CPU: 2
Network: disabled
```

## Source validation

Từ chối ít nhất:

- `subprocess`, `socket`, `requests`, `urllib`.
- `os.system`, process spawning và shell execution.
- `eval`, `exec`, `compile`, dynamic import.
- Đọc environment.
- Truy cập đường dẫn ngoài working directory.
- Import module không nằm trong allowlist.

Allowlist ban đầu nên nhỏ:

- `manim`
- Một phần cần thiết của thư viện chuẩn, nếu có lý do rõ ràng.

Không cố xây một Python sandbox chỉ bằng blacklist.

## Public API

- Hash API key khi lưu.
- Scope key theo quyền.
- Rate limit theo key và IP.
- Giới hạn độ dài prompt và request body.
- Dùng idempotency cho endpoint tạo job.
- Artifact URL có thời hạn.
- Không trả stack trace.
- Gắn `request_id` vào log và error response.

## Dữ liệu và log

- Không log header `Authorization`.
- Redact secret và đường dẫn nội bộ.
- Giới hạn dung lượng render log.
- Định nghĩa thời gian lưu prompt, source và artifact.
- Free tier của một số LLM provider có thể dùng dữ liệu để cải thiện sản phẩm;
  cần công bố và đánh giá trước khi xử lý dữ liệu nhạy cảm.

## Trước production

- Threat-model review.
- Dependency scanning.
- Container image scanning.
- Test prompt injection và resource exhaustion.
- Test không thể truy cập network/host filesystem từ scene.
- Đặt budget limit cho LLM và compute.
- Thiết lập backup, retention và quy trình xóa dữ liệu.
