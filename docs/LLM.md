# Chiến lược LLM

## Mục tiêu

LLM phải tạo được JSON có cấu trúc, sinh Python/Manim đủ tốt và có chi phí thấp
để thử nghiệm. Thiết kế không phụ thuộc cố định vào một nhà cung cấp.

## Provider đầu tiên

### Groq

Mặc định cho MVP:

```text
Provider: Groq
Storyboard model: openai/gpt-oss-20b
Code/repair model: openai/gpt-oss-120b
```

Trong giai đoạn đầu có thể dùng `openai/gpt-oss-120b` cho mọi bước để giảm số
biến cần kiểm soát.

Lý do:

- Có free plan đủ cho phát triển ban đầu.
- API tương thích OpenAI Chat Completions.
- GPT-OSS 20B và 120B hỗ trợ structured outputs với `strict: true`.
- Chi phí paid thấp và tốc độ inference cao.

Tài liệu chính thức:

- [Groq rate limits](https://console.groq.com/docs/rate-limits)
- [Groq models và pricing](https://console.groq.com/docs/models)
- [Groq structured outputs](https://console.groq.com/docs/structured-outputs)

## Fallback

### Google Gemini

```text
Provider: Gemini
Fallback model: gemini-2.5-flash-lite
```

Gemini Flash-Lite có free tier, giá paid thấp và hỗ trợ structured output. Cần
benchmark chất lượng mã Manim trước khi dùng làm provider mặc định.

Tài liệu chính thức:

- [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing)
- [Gemini structured outputs](https://ai.google.dev/gemini-api/docs/structured-output)

## OpenRouter

OpenRouter phù hợp để benchmark nhiều model qua một API. Không dùng
`openrouter/free` làm mặc định vì model được router chọn có thể thay đổi, làm
giảm tính tái tạo của kết quả.

- [OpenRouter Free Models Router](https://openrouter.ai/openrouter/free)
- [OpenRouter structured outputs](https://openrouter.ai/docs/guides/features/structured-outputs)

## Pipeline gọi model

```text
1. Prompt -> create_scene_spec()
2. Validate SceneSpec
3. SceneSpec -> generate_manim_code()
4. Validate source
5. Render preview
6. Nếu lỗi có thể sửa:
   error + SceneSpec + source -> repair_manim_code()
7. Validate và render lại tối đa số lần cho phép
```

Giới hạn retry mặc định nên là một lần. Nếu vẫn lỗi, trả lỗi rõ ràng cho người
dùng thay vì tạo vòng lặp tốn token và tài nguyên.

## Yêu cầu đầu ra

### Storyboard

- Luôn dùng JSON Schema.
- Validate lại ở application layer.
- Không chấp nhận field lạ.
- Ghi lại `schema_version`, provider và model.

### Mã Manim

- Chỉ trả source code, không kèm Markdown fence.
- Chỉ dùng API Manim nằm trong allowlist của dự án.
- Không đọc environment, filesystem hoặc network.
- Phải có đúng một Scene entry point được khai báo.

## Quản lý cấu hình provider

MVP không yêu cầu đặt `GROQ_API_KEY`, `GEMINI_API_KEY` hoặc model cố định trong
environment. Admin UI tại `/admin` lưu các field sau trong SQLite:

- Tên cấu hình và loại provider.
- Base URL.
- Model mặc định cho Storyboard và các stage chưa có model riêng.
- Model tùy chọn cho Math, Scene và Review.
- Trạng thái active.
- API key đã mã hóa.

API key được mã hóa xác thực bằng Fernet. Local development tự sinh master key
tại `data/.secrets/llm-config.key`; production có thể inject master key qua
`AI_MANIM_CONFIG_KEY` hoặc thay adapter bằng secret manager. API không bao giờ
trả plaintext key cho frontend.

Provider hỗ trợ ban đầu:

- `demo`: deterministic, không gọi network hoặc cần key.
- `groq`: OpenAI-compatible Chat Completions với JSON Schema.
- `novita`: Novita OpenAI-compatible API tại
  `https://api.novita.ai/openai`; adapter tự nối `/v1` khi gọi REST. Mặc định
  dùng `deepseek/deepseek-v4-flash-0731`, nhưng có thể nhập model Novita khác
  cho Storyboard, Math, Scene và Review. Model phải hỗ trợ Structured Outputs;
  model Review phải có vision nếu muốn đánh giá ảnh render. Adapter thử
  Structured Outputs `json_schema` trước; nếu endpoint báo chỉ hỗ trợ
  `json_object`, nó tự chuyển chế độ. Nếu endpoint tiếp tục từ chối
  `json_object` bằng lỗi request 400, adapter bỏ `response_format`, yêu cầu JSON
  qua prompt và vẫn kiểm tra schema cục bộ. Chế độ dùng được được ghi nhớ cho
  các stage tiếp theo. Sampling dùng mặc định của model, không gán cứng theo tên.
- `deepseek`: API OpenAI-compatible chính thức tại `https://api.deepseek.com`;
  preset `deepseek-v4-flash`, có thể đổi sang `deepseek-v4-pro`. Provider dùng
  JSON Output (`json_object`) và không bật visual review vì API model hiện tại
  không nhận ảnh.
- `openrouter`: OpenRouter Chat Completions qua `https://openrouter.ai/api/v1`.
- `openai_compatible`: endpoint Chat Completions tùy chỉnh.
- `gemini`: Generate Content với structured JSON response.

## Theo dõi chất lượng

Lưu metadata cho mỗi lần gọi:

- Provider và model.
- Prompt template version.
- Input/output token.
- Latency.
- Kết quả validate.
- Kết quả render.
- Số lần repair.
- Chi phí ước tính.

Không ghi API key vào log. Prompt người dùng cần có chính sách retention rõ
ràng trước khi chạy production.

## Benchmark tối thiểu

Chạy cùng một tập prompt trên các model và đo:

- Tỷ lệ `SceneSpec` hợp lệ.
- Tỷ lệ source qua validation.
- Tỷ lệ render thành công lần đầu.
- Tỷ lệ repair thành công.
- Thời gian tới preview.
- Chi phí trung bình trên animation.
- Lỗi bố cục quan sát được.

Ba prompt demo trong `GOAL.md` là bộ benchmark đầu tiên.

## Ước tính chi phí

Với 5.000 input token và 4.000 output token trên GPT-OSS 120B, chi phí LLM
theo mức giá được ghi nhận khi lập tài liệu vào tháng 7/2026 vào khoảng
`$0.00315` cho một lần gọi. Luôn lấy pricing hiện tại từ provider và tính lại
trước khi đưa ra cam kết thương mại.
