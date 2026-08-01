# Public API

## Quy ước

- Base path: `/v1`
- Content type: `application/json`
- Xác thực: `Authorization: Bearer <api-key>`
- Request tạo dữ liệu hỗ trợ `Idempotency-Key`.
- Thời gian dùng ISO 8601 UTC.
- ID là chuỗi opaque; client không suy luận thông tin từ ID.
- Render là job bất đồng bộ.

## Tạo animation

```http
POST /v1/animations
```

```json
{
  "prompt": "Minh họa trực quan định lý Pythagoras",
  "language": "vi",
  "output": {
    "format": "mp4",
    "quality": "preview",
    "aspect_ratio": "16:9"
  }
}
```

```json
{
  "animation_id": "anim_123",
  "revision_id": "rev_123",
  "job_id": "job_123",
  "status": "queued"
}
```

### Validation

- `prompt`: bắt buộc, không rỗng, giới hạn độ dài.
- `language`: mã ngôn ngữ được hỗ trợ.
- `format`: MVP chỉ nhận `mp4`.
- `quality`: `preview` hoặc `final`.
- `aspect_ratio`: `16:9`, `9:16` hoặc `1:1`.

## Lấy animation

```http
GET /v1/animations/{animation_id}
```

```json
{
  "id": "anim_123",
  "status": "completed",
  "current_revision": {
    "id": "rev_123",
    "scene_spec": {},
    "artifacts": {
      "source": "/v1/artifacts/art_source",
      "preview": "/v1/artifacts/art_preview",
      "video": "/v1/artifacts/art_video"
    }
  }
}
```

## Tạo revision

```http
POST /v1/animations/{animation_id}/revisions
```

```json
{
  "instruction": "Làm chuyển động chậm hơn và đổi đường chính thành màu vàng",
  "base_revision_id": "rev_123",
  "quality": "preview"
}
```

```json
{
  "revision_id": "rev_124",
  "job_id": "job_124",
  "status": "queued"
}
```

`base_revision_id` giúp tránh chỉnh sửa nhầm khi nhiều client đang thao tác trên
cùng animation.

## Lấy trạng thái job

```http
GET /v1/jobs/{job_id}
```

```json
{
  "id": "job_123",
  "status": "rendering",
  "stage": "rendering_preview",
  "progress": 70,
  "error": null
}
```

Các trạng thái:

- `queued`
- `planning`
- `generating_code`
- `validating`
- `rendering_preview`
- `rendering_video`
- `completed`
- `failed`
- `cancelled`

## Lấy artifact

```http
GET /v1/artifacts/{artifact_id}
```

Development có thể stream file trực tiếp. Production nên phản hồi redirect hoặc
signed URL có thời hạn.

## Hủy job

Endpoint này có thể thêm sau MVP:

```http
POST /v1/jobs/{job_id}/cancel
```

## Error format

```json
{
  "error": {
    "code": "RENDER_TIMEOUT",
    "message": "Preview vượt quá giới hạn render 180 giây.",
    "retryable": true,
    "request_id": "req_123"
  }
}
```

Nhóm mã lỗi:

- `INVALID_REQUEST`
- `UNAUTHORIZED`
- `RATE_LIMITED`
- `LLM_UNAVAILABLE`
- `SCENE_SPEC_INVALID`
- `SOURCE_REJECTED`
- `RENDER_FAILED`
- `RENDER_TIMEOUT`
- `ARTIFACT_NOT_FOUND`
- `INTERNAL_ERROR`

Không trả stack trace hoặc nội dung bí mật qua public API.

## Theo dõi tiến trình sau MVP

- SSE: `GET /v1/jobs/{job_id}/events`
- Webhook: gửi khi job `completed`, `failed` hoặc `cancelled`.
- Polling vẫn là cơ chế chuẩn để client đơn giản luôn hoạt động.

