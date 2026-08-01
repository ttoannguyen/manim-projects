# AI Manim Studio

AI Manim Studio biến mô tả bằng ngôn ngữ tự nhiên thành storyboard có cấu
trúc, mã Manim, ảnh preview và video.

> Mục tiêu MVP: từ một prompt, người dùng nhận được video Manim có thể sử dụng
> trong dưới 3 phút mà không cần tự viết Python.

## Trạng thái

Milestone 0 đã hoàn tất. Vertical slice cục bộ hiện có thể validate
`SceneSpec`, sinh mã Manim xác định và tạo một revision artifact bất biến gồm
`scene-spec.json`, `source.py`, `preview.png`, `video.mp4` và log dạng
`render-YYYY-MM-DD_HH-MM-SS.log`. Revision mặc định dùng tên
`rev_YYYY-MM-DD_HH-MM-SS_<mã-ngắn>` để dễ sắp xếp theo thời gian.
Renderer hiện tại chỉ dành cho development; sandbox vẫn là yêu cầu trước khi
đưa vào production.

Web MVP dùng React, TypeScript và Tailwind CSS. Studio cho phép nhập prompt,
xem `SceneSpec`/mã Manim và yêu cầu render; trang `/admin` quản lý nhiều LLM
provider trong SQLite mà không cần đặt từng API key trong biến môi trường.
Mỗi lần generate chạy dưới dạng job có progress theo stage và log được lưu
trong SQLite, bao gồm retry/repair, validation, compile và render.

Một revision ở chất lượng preview chỉ chạy Manim **một lần**: ảnh preview lấy từ
frame cuối của draft bằng ffmpeg, và chính draft đó được publish thành video.
Cache LaTeX dùng chung tại `data/artifacts/_tex-cache/` nên các revision sau
không phải biên dịch lại cùng một công thức.

## Primitive, không phải template theo môn

Hệ thống không có hình riêng cho từng lĩnh vực. Nó có một bộ primitive nhỏ và
mọi lĩnh vực đều dựng từ đó — lò xo, răng cưa và tia sét đều là `zigzag`; vòng
benzen là `regular_polygon`; phân tử là `dot` và `line`.

**Object:** `text`, `latex`, `shape`, `arrow`, `axes`, `plot`.

**Shape:** `circle`, `ellipse`, `square`, `rectangle`, `triangle`,
`right_triangle`, `regular_polygon`, `polygon`, `polyline`, `star`, `annulus`,
`arc`, `line`, `dot`, `zigzag`, `wave`. Tên tiếng Việt (`hình tròn`, `lục giác`,
`lò xo`, `sóng`, `đoạn thẳng`…) và tên class Manim đều được nhận.

**Escape hatch:** hình nào không có tên riêng thì dựng bằng `polygon` (khép kín)
hoặc `polyline` (để hở) kèm `style.points` — mạch điện, sơ đồ khối, mặt phẳng
nghiêng, phân tử đều biểu diễn được. `style.points` là danh sách điểm `[x, y]`.

`zigzag` và `wave` chỉ cần hai đầu cùng `sides` (số chu kỳ) và `width` (bề rộng);
phần dao động do compiler dựng. `type: arrow` nhận hai điểm để chỉ đúng hướng.

**Đồ thị hàm số:** `type: plot` với `content` là biểu thức theo `x`
(`sin(x)`, `x**2 - 3`), cần một `type: axes` khai báo trước nó trong cùng scene
với `style.x_range` / `style.y_range`. Biểu thức được duyệt AST theo whitelist
(chỉ số học và các hàm toán trong danh sách) trước khi vào mã sinh ra.

## Chuyển động

Ngoài `create`/`write`/`transform`/`fade_in`/`fade_out`/`highlight`/`wait`:

- `move` nhận `parameters.direction` kèm `parameters.distance`, hoặc
  `parameters.dx`/`dy` để dịch tự do.
- `oscillate` nhận `parameters.cycles` cho mọi chuyển động tuần hoàn và luôn trả
  vật về đúng vị trí ban đầu sau mỗi chu kỳ.
- Thêm `parameters.angle` kèm `parameters.pivot` để quay thay vì tịnh tiến — con
  lắc đơn, kim đồng hồ, vector quay.

## Ví dụ theo lĩnh vực

- Toán: [`do-thi-ham-so`](examples/do-thi-ham-so.scene-spec.json),
  [`pythagoras`](examples/pythagoras.scene-spec.json)
- Hóa: [`benzen-va-phan-tu-nuoc`](examples/benzen-va-phan-tu-nuoc.scene-spec.json)
- Lý: [`con-lac-lo-xo`](examples/con-lac-lo-xo.scene-spec.json),
  [`song-va-con-lac-don`](examples/song-va-con-lac-don.scene-spec.json)

## Luồng chính

```text
Prompt
  -> LLM tạo SceneSpec
  -> LLM/compiler tạo mã Manim
  -> kiểm tra mã
  -> render preview trong sandbox
  -> render video
  -> trả source + PNG + MP4
  -> nhận yêu cầu chỉnh sửa và tạo revision mới
```

## Quyết định cho MVP

- Backend dự kiến dùng Python.
- Public API dùng REST và job bất đồng bộ.
- `SceneSpec` là nguồn dữ liệu chính; mã Python là artifact được sinh ra.
- LLM đầu tiên là Groq `openai/gpt-oss-120b`.
- Có abstraction để thay Groq bằng Gemini hoặc provider khác.
- Mọi mã Manim do AI sinh phải chạy trong renderer cô lập.
- MVP chỉ tập trung vào animation giáo dục và kỹ thuật.

## Tài liệu

- [Mục tiêu](GOAL.md)
- [Kiến trúc](docs/ARCHITECTURE.md)
- [Hợp đồng API](docs/API.md)
- [Chiến lược LLM](docs/LLM.md)
- [Yêu cầu bảo mật](docs/SECURITY.md)
- [Lộ trình](docs/ROADMAP.md)
- [Các quyết định nền tảng](docs/DECISIONS.md)
- [JSON Schema của SceneSpec](schemas/scene-spec.schema.json)
- [SceneSpec mẫu](examples/pythagoras.scene-spec.json)

## Cấu trúc dự kiến

```text
.
├── docs/
├── examples/
├── schemas/
├── src/
│   └── ai_manim_studio/
│       ├── api/
│       ├── domain/
│       ├── llm/
│       ├── rendering/
│       └── workers/
├── tests/
├── .env.example
├── GOAL.md
└── README.md
```

## Chạy vertical slice

Cách nhanh nhất:

```bash
./run.sh
```

Script tự kiểm tra môi trường, tạo `.venv` và cài dependencies còn thiếu, sau
đó chạy đồng thời FastAPI và Vite. Có thể truyền tùy chọn port:

```bash
./run.sh --backend-port 8080 --frontend-port 3000
```

Cài thủ công:

```bash
python -m venv .venv
.venv/bin/pip install -e .
cd frontend
npm ci
npm run build
cd ..
.venv/bin/ai-manim dev
```

Mở:

- Studio: `http://127.0.0.1:5173/`
- LLM admin: `http://127.0.0.1:5173/admin`
- OpenAPI: `http://127.0.0.1:8000/docs`

Provider `Demo local` được tạo và active ở lần chạy đầu, nên có thể test tạo
`SceneSpec` ngay mà không cần API key. `run.sh` cũng cài Manim, ffmpeg,
Cairo/Pango và bộ LaTeX cần cho PNG/MP4. Trên Debian/Ubuntu, lần chạy đầu có
thể hỏi mật khẩu `sudo`. Nếu chỉ cần Studio không render, có thể bỏ qua bước
này bằng `AI_MANIM_SKIP_RENDER_SETUP=1 ./run.sh`.

Lệnh `dev` chạy đồng thời FastAPI và Vite với hot reload. Nhấn `Ctrl+C` sẽ
dừng cả hai process.

Chạy bundle production không cần Vite:

```bash
.venv/bin/ai-manim web
```

Khi đó FastAPI phục vụ bundle đã build tại `http://127.0.0.1:8000`.

## Quản lý LLM API key

- Thêm Groq, Gemini hoặc endpoint OpenAI-compatible tại `/admin`.
- Cấu hình active được Studio dùng mặc định.
- API key được mã hóa bằng Fernet trước khi lưu `data/app.db`.
- Master key local tự sinh tại `data/.secrets/llm-config.key` với quyền `0600`.
- API chỉ trả `has_api_key` và fingerprint; không trả plaintext key.
- Khi deploy có thể cấp một master key qua `AI_MANIM_CONFIG_KEY`; từng provider
  key vẫn được quản lý trong admin.

Admin API hiện chỉ chấp nhận request từ loopback. Cần bổ sung authentication
và CSRF protection trước khi mở ra network.

CLI cục bộ vẫn dùng được:

```bash
.venv/bin/ai-manim validate examples/pythagoras.scene-spec.json
.venv/bin/ai-manim build examples/pythagoras.scene-spec.json \
  --revision-id rev_pythagoras_demo
```

Artifact được lưu mặc định tại `data/artifacts/<revision-id>/`. Một revision
đã tồn tại sẽ không bị ghi đè.

Chạy unit test (không cần cài Manim):

```bash
.venv/bin/python -m unittest discover -s tests -v
cd frontend && npm run typecheck
```

## Ba demo bắt buộc

1. Toán học: trực quan hóa định lý Pythagoras hoặc đạo hàm.
2. Thuật toán: minh họa một thuật toán sắp xếp.
3. Kỹ thuật: diagram thể hiện luồng request qua các service.

## Nguyên tắc phát triển

- Không đưa API key vào source code hoặc commit artifact chứa bí mật.
- Không chạy mã AI sinh trực tiếp trên host.
- Mỗi thay đổi animation tạo một revision mới.
- Mọi output từ LLM phải được validate trước khi dùng.
- Ưu tiên preview nhanh trước khi render chất lượng cao.
