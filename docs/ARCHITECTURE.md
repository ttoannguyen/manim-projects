# Kiến trúc

## Mục tiêu kiến trúc

Hệ thống cần tạo được animation có thể tái tạo, chỉnh sửa và kiểm tra. LLM
không được coi là renderer hoặc nguồn trạng thái duy nhất.

## Tổng quan

```text
Web UI / AI plugin / API client
              |
              v
        Public REST API
              |
       Animation service
        /             \
       v               v
 SceneSpec planner   Revision service
       |
       v
 Manim code generator
       |
       v
 Validation boundary
       |
       v
 Render queue -> Isolated worker -> Artifact storage
                                  -> source.py
                                  -> preview.png
                                  -> video.mp4
```

## Thành phần

### Public REST API

- Xác thực API key.
- Validate request.
- Tạo animation, revision và render job.
- Trả trạng thái job và URL artifact.
- Không thực hiện render đồng bộ trong request.

### Animation service

- Quản lý animation và revision.
- Giữ liên hệ giữa prompt, `SceneSpec`, mã Manim và artifact.
- Đảm bảo revision cũ không bị ghi đè.

### LLM provider

- Chuyển prompt thành `SceneSpec`.
- Sinh mã Manim từ `SceneSpec`.
- Sửa `SceneSpec` hoặc mã dựa trên yêu cầu và lỗi render.
- Ẩn khác biệt giữa Groq, Gemini và các provider tương lai.

Interface khái niệm:

```python
class LLMProvider:
    async def create_scene_spec(self, prompt, options): ...
    async def generate_manim_code(self, scene_spec): ...
    async def revise_scene_spec(self, scene_spec, instruction): ...
    async def repair_manim_code(self, scene_spec, code, error): ...
```

### Validation boundary

- Validate `SceneSpec` theo JSON Schema.
- Parse Python AST.
- Từ chối import, lời gọi và thao tác file không được phép.
- Giới hạn kích thước source và độ phức tạp của scene.
- Validation giảm rủi ro nhưng không thay thế sandbox.

### Render worker

- Chạy Manim trong container hoặc sandbox riêng.
- Không có network theo mặc định.
- Giới hạn CPU, RAM, disk và thời gian.
- Chỉ mount input read-only và output directory riêng.
- Thu thập log có giới hạn dung lượng.

### Artifact storage

Mỗi revision có thể tạo:

- `scene-spec.json`
- `source.py`
- `preview.png`
- `video.mp4`
- `render-YYYY-MM-DD_HH-MM-SS.log`

Trong development có thể dùng filesystem. Production có thể chuyển sang object
storage mà không đổi public API.

## Mô hình dữ liệu tối thiểu

### Animation

- `id`
- `original_prompt`
- `language`
- `created_at`
- `current_revision_id`

### Revision

- `id`
- `animation_id`
- `parent_revision_id`
- `instruction`
- `scene_spec_version`
- `scene_spec`
- `source_code`
- `created_at`

### Job

- `id`
- `animation_id`
- `revision_id`
- `status`
- `stage`
- `progress`
- `error_code`
- `error_message`
- `created_at`
- `started_at`
- `completed_at`

### Artifact

- `id`
- `revision_id`
- `kind`
- `content_type`
- `storage_key`
- `size_bytes`
- `created_at`

## Trạng thái job

```text
queued
  -> planning
  -> generating_code
  -> validating
  -> rendering_preview
  -> rendering_video
  -> completed

Bất kỳ stage nào cũng có thể chuyển sang failed hoặc cancelled.
```

## Ranh giới MVP

MVP có thể dùng SQLite, filesystem và local job runner. Các interface storage,
job queue và LLM provider vẫn phải tách riêng để có thể thay bằng PostgreSQL,
object storage và Redis/queue trong production.
