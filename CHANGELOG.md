# Changelog

Mọi thay đổi đáng kể của AI Manim Studio được ghi tại đây.

Định dạng theo [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); phiên bản
theo [Semantic Versioning](https://semver.org/lang/vi/).

**Dành cho ai nhúng dự án này vào hệ thống khác:** đọc mục
[Giới hạn đã biết](#giới-hạn-đã-biết) trước khi tích hợp. Những giới hạn ở đó không
phải bug chờ sửa mà là ranh giới thiết kế hiện tại — biết trước rẻ hơn phát hiện sau.

---

## [Chưa phát hành]

### Đã thêm — Intake Plugin (T0–T7 xong, chưa gắn tag)

- **Creative Brief** — một stage LLM đặt trước `create_math_plan`, cho người dùng chốt
  hướng dàn dựng trước khi tốn token và thời gian render. Thiết kế:
  `docs/INTAKE-PLUGIN.md`.
- `intake/` — package portable, không phụ thuộc web/db, có test AST canh ranh giới.
  `run_intake` không bao giờ raise: prompt rỗng, rác, lạc đề hay injection đều trả một
  brief hợp lệ. Đầu vào bị lớp triage bắt **không tốn một token nào**.
- `llm/stages.py` — 5 stage trước đây được implement lặp trong 3 provider class nay là
  dataclass `Stage`. Refactor không đổi hành vi.
- `POST /api/drafts`, `/answers`, `/generate`, `/revise` — nhóm endpoint mới. Các
  endpoint hiện có **không đổi**; `resolved_brief=None` cho hành vi giống hệt trước.
- Vòng revise: sửa animation bằng câu lệnh tiếng Việt, dùng lại SceneSpec đã lưu, bỏ
  qua MathPlan và Storyboard.
- `schemas/` và `examples/` chuyển sang package data — chạy được ngoài source checkout.
- 93 → 135 unit test.

### Đang triển khai — chất lượng render (T8–T12)

`docs/RENDER-QUALITY-TASKS.md`. Chưa có phần nào được implement.

- Primitive hình khối (`box3d`, `prism`, `cylinder3d`, `cone3d`, `pyramid`) sinh bằng
  phép chiếu trong compiler, thay vì để LLM tự viết `style.points`.
- Vòng đời object: gộp object trùng nội dung, tự chèn `fade_out` cho object không còn
  được tham chiếu, scale một lần trên toàn spec thay vì theo từng scene.
- Repair trả danh sách thao tác thay vì sinh lại toàn bộ SceneSpec.
- Reviewer biết giới hạn của compiler; `defects` giới hạn 3 mục.
- Model cấu hình riêng cho từng stage; prefetch MathPlan trong lúc người dùng trả lời
  brief.

---

## [0.1.0] — chưa gắn tag

> Repo chưa có commit nào tại thời điểm lập CHANGELOG (`git log` báo *"does not have
> any commits yet"*). Mục này mô tả trạng thái mã hiện tại để làm mốc so sánh cho các
> phiên bản sau, không phải một bản phát hành đã đóng gói.

### Đã có

**Lõi — SceneSpec và compiler**

- `SceneSpec` là nguồn sự thật, `source.py` là artifact sinh ra. LLM không bao giờ
  viết Python.
- Validate hai tầng: JSON Schema (`schemas/scene-spec.schema.json`) cộng ngữ nghĩa
  liên trường mà schema không diễn đạt được — tổng duration phải bằng tổng duration
  các scene và bằng tổng duration các action, id không trùng, `target_id` phải trỏ
  tới object đã khai báo, `transform` phải có đúng hai target.
- Compiler xác định: cùng một spec luôn cho cùng một source.
- 16 shape primitive, cộng `polygon`/`polyline` với `style.points` làm escape hatch
  phổ quát. `zigzag` và `wave` được sinh bằng lượng giác từ hai điểm neo, `sides` và
  `width` — danh sách đỉnh là thứ LLM hay viết sai nhất.
- Từ vựng hình tập trung ở `domain/scene_spec.py`: `CANONICAL_SHAPES`,
  `normalize_shape_name` (bỏ dấu, nhận cách viết tiếng Việt và tên class Manim),
  `detect_shape_in_text`. Thêm một hình mới chỉ phải sửa đúng một chỗ.
- `plot` vẽ hàm số lên `axes` đã khai báo trước đó. Biểu thức được duyệt AST theo
  whitelist (số học, danh sách hàm cho phép, biến `x`); truy cập thuộc tính, subscript
  và mọi tên khác đều bị từ chối. Đường cong bọc trong `np.clip` theo `y_range`.
- Layout fallback và tự sửa tương phản chữ. Object có `style.points` được loại khỏi
  fallback layout — toạ độ của chúng là thứ nối object với hàng xóm.

**Pipeline sinh video**

- Bốn stage LLM, mỗi stage validate theo JSON Schema riêng: MathPlan →
  VisualStoryboard → SceneSpec → visual review.
- Một lượt Manim duy nhất (`render_review_evidence`) tạo cùng lúc draft MP4,
  `preview.png` (frame cuối trích bằng ffmpeg) và contact sheet cho reviewer.
- Vòng review thị giác có trần **hai lần**. Repair hỏng hoặc quá 90 giây thì xuất bản
  bản draft đã review thay vì báo lỗi. Mỗi lần thử là một revision riêng (`_v1`, `_v2`).
- Revision bất biến: `revision_dir.mkdir()` không `exist_ok`, dùng lại id là lỗi.
  `_link_tex_cache` symlink `_media/Tex` sang cache dùng chung nên LaTeX sống sót qua
  `rmtree` cuối mỗi revision.
- Artifact mỗi revision: `scene-spec.json`, `source.py`, `preview.png`, `video.mp4`,
  `math-plan.json`, `visual-storyboard.json`, `preview-review.json`, `contact-sheet.png`,
  `render-*.log`.

**Nhà cung cấp LLM**

- `DemoProvider` — chạy được ngay, không cần API key, phát lại
  `examples/pythagoras.scene-spec.json`.
- `OpenAICompatibleProvider` (Groq, Novita, endpoint OpenAI-compatible),
  `OpenRouterProvider`, `GeminiProvider`.
- Dịch JSON Schema sang định dạng từng provider: `response_format` strict cho
  OpenAI-style, phương ngữ rút gọn cho Gemini. Mảng optional dùng `anyOf`, không dùng
  type union — OpenAI từ chối type union cho mảng bằng một HTTP 400 không nêu tên
  property nào.
- `_SCENE_SPEC_ATTEMPTS = (False, False, True)`: hai lần non-strict nhanh trước, strict
  là lưới an toàn cuối. Strict bắt mọi property optional phải xuất hiện nên model dành
  phần lớn output để in `null` — đo được gấp ~2 lần token và ~5 lần latency.
- Bộ normalizer xác định cho các lỗi có hệ thống của non-strict: kiểu object viết vào
  `type` thay vì `content`, mảng toạ độ phẳng, tên action, id không phải snake_case,
  khai báo object lặp giữa các scene, duration lệch, ràng buộc hình học đã biết. Sửa
  tại chỗ thay vì tốn thêm một vòng gọi LLM.
- `_domain_hints(prompt)` chạy theo keyword và nằm trong lượt user, không nằm trong
  system prompt — giữ system prompt trung tính về chủ đề và giữ ấm prefix cache.

**Web và lưu trữ**

- FastAPI: `/api/health`, `/api/generate`, `/api/jobs`, `/api/jobs/{id}`,
  `/api/llm-configs/*`.
- Job chạy bằng `asyncio` trong tiến trình, lời gọi render chặn đi qua
  `run_in_threadpool`. Job và log lưu SQLite; `fail_incomplete_jobs` đánh dấu job mồ côi
  sau restart là thất bại. Log giữ tối đa 200 dòng mỗi job.
- Cấu hình LLM lưu SQLite, API key mã hoá Fernet qua `SecretBox`. Khoá lấy từ
  `AI_MANIM_CONFIG_KEY` hoặc tự sinh vào `data/.secrets/llm-config.key` (0600). API chỉ
  trả `has_api_key` và một fingerprint. Cấu hình `demo` được tạo và kích hoạt ở lần
  chạy đầu.
- Frontend React 19 + Tailwind v4, hai trang: Studio và Admin. Studio poll
  `GET /api/jobs/{id}` để lấy stage, tiến độ và log.

**CLI**

`ai-manim dev` · `web` · `validate` · `compile` · `build` · `render`

**Kiểm thử**

- 93 unit test, chạy được **không cần cài Manim** — renderer và provider đều được fake.
- 5 example theo lĩnh vực: toán (`pythagoras`, `do-thi-ham-so`), hoá
  (`benzen-va-phan-tu-nuoc`), lý (`con-lac-lo-xo`, `song-va-con-lac-don`).
  `ExampleCoverageTests` validate và compile toàn bộ thư mục.

---

## Giới hạn đã biết

Áp dụng cho 0.1.0. Đọc mục này trước khi nhúng vào hệ thống khác.

| Giới hạn | Ảnh hưởng | Ghi ở |
|---|---|---|
| **Không có sandbox** | `rendering/local.py` chạy Python sinh ra bằng `subprocess` ngay trên host: không container, không giới hạn CPU/RAM, chỉ có timeout. Rủi ro hiện thấp vì LLM không viết Python, nhưng lỗ hổng là thật. **Đừng mô tả renderer là an toàn.** | `docs/SECURITY.md`, `GOAL.md` |
| **Chỉ chạy từ source checkout** | `schemas/` và `examples/` được resolve bằng `Path(__file__).parents[3]`. Package đã `pip install` sẽ không tìm thấy chúng khi chạy ngoài repo. | `docs/INTAKE-TASKS.md` T7 |
| **Admin không có xác thực** | `require_local_admin` chỉ kiểm tra IP loopback. Không auth, không CSRF. | `web/app.py` |
| **Không rate limit, không hạn ngạch** | Không có gì chặn một client tạo hàng nghìn job. | — |
| **Artifact chỉ tăng** | `data/artifacts/` không bao giờ được dọn. | — |
| **`docs/API.md` mô tả API không tồn tại** | Tài liệu ghi `/v1/*`, thực tế là `/api/*`. `docs/ROADMAP.md` chưa tick các mục đã xong. Coi cả hai là ý định, không phải mô tả. | `CLAUDE.md` |
| **Chỉ một biến môi trường được đọc** | `AI_MANIM_CONFIG_KEY` (thêm `AI_MANIM_BACKEND_URL` cho Vite, `AI_MANIM_SKIP_RENDER_SETUP` cho `run.sh`). Đường dẫn, timeout và chất lượng render là tham số constructor của `create_app` / `LocalManimRenderer`, không phải env var. `.env.example` là mong muốn, chưa phải hiện thực. | `CLAUDE.md` |
| **Một model dùng cho cả bốn stage** | `LLMConfig` chỉ có `storyboard_model`, trong khi bốn stage khác hẳn nhau về yêu cầu (suy luận / cấu trúc dài / thị giác). | `docs/AGENT-BRIEF.md` §4.2 |
| **Generality chưa được đo** | 5 example đều do chính dự án viết ra. Chưa có benchmark độc lập nào xác nhận hệ thống chạy được ngoài những cảnh đã biết là chạy được. | `docs/AGENT-BRIEF.md` §4.1 |

---

## Quy ước ghi CHANGELOG

- Nhóm theo: `Đã thêm` · `Đã đổi` · `Đã bỏ` · `Đã xoá` · `Đã sửa` · `Bảo mật`.
- Mỗi mục viết theo góc nhìn **người dùng hệ thống này**, không phải góc nhìn commit.
  "Thêm endpoint `POST /api/drafts`" chứ không phải "refactor app.py".
- **Thay đổi phá vỡ tương thích** đánh dấu `**PHÁ VỠ:**` ở đầu dòng, kèm cách di trú.
  Đây là thứ quan trọng nhất với người đã nhúng dự án vào hệ thống của họ.
- Mục nào phát sinh giới hạn mới thì cập nhật luôn bảng
  [Giới hạn đã biết](#giới-hạn-đã-biết) — bảng đó phải luôn mô tả phiên bản mới nhất.
