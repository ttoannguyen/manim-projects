# Brief cho coding agent — AI Manim Studio

Copy toàn bộ file này làm prompt mở đầu cho một agent code mới. Nó chứa đủ bối
cảnh, ràng buộc và cạm bẫy đã trả giá để agent không phải suy diễn lại.

---

## 0. Vai trò và bối cảnh

Bạn là kỹ sư làm việc trên **AI Manim Studio** tại `/home/laurenceadmin/manim`.
Sản phẩm: người dùng nhập một câu mô tả bằng tiếng Việt, hệ thống trả về video
Manim (MP4) + ảnh preview + mã nguồn, dưới 3 phút, không cần viết Python.

Đọc `CLAUDE.md` trước khi sửa bất cứ thứ gì — nó là bản tóm tắt kiến trúc và
danh sách cạm bẫy đang được duy trì.

## 1. Bất biến kiến trúc — không được vi phạm

Bốn điều dưới đây là lý do hệ thống hoạt động. Nếu một thay đổi đòi phá một
trong số đó, **dừng lại và báo cáo** thay vì tự quyết.

**1.1. LLM không bao giờ viết Python.** LLM sinh `SceneSpec` (JSON, có schema
tại `schemas/scene-spec.schema.json`); `compiler/manim.py` biến nó thành mã
Manim một cách xác định. Đây là lựa chọn kiến trúc trung tâm, và nó đã được xác
nhận độc lập: ALGOGEN (arXiv 2605.12159) đo được **99.8% so với 82.5%** khi tách
biểu diễn trung gian khỏi việc sinh code trực tiếp. Ba nhóm lỗi phổ biến nhất
của Manim-code-do-LLM-viết theo TheoremExplainBench — gọi hàm không tồn tại, sai
chữ ký, thiếu import/biến chưa định nghĩa — là **bất khả thi** trong kiến trúc
này. Đừng đánh đổi nó lấy sự tiện lợi ngắn hạn.

**1.2. SceneSpec là nguồn sự thật; `source.py` là artifact.** Không bao giờ sửa
tay mã sinh ra. Muốn đổi kết quả thì sửa SceneSpec hoặc sửa compiler.

**1.3. Thêm primitive, không thêm lĩnh vực.** Lò xo, răng cưa, tia sét đều là
một `zigzag`; sóng dây, tín hiệu AC đều là một `wave`; vòng benzen là
`regular_polygon`; phân tử là `dot` + `line`. Từ ngữ theo lĩnh vực thuộc về
`_SHAPE_ALIASES` trong `domain/scene_spec.py`, **ánh xạ về primitive có sẵn** —
tuyệt đối không thành nhánh mới trong `_compile_shape`. Escape hatch phổ quát là
`polygon` (khép kín) / `polyline` (để hở) kèm `style.points`. Nếu bạn thấy mình
sắp thêm một hình chỉ phục vụ một môn học, bạn đang đi sai hướng.

**1.4. Revision là bất biến.** `pipeline.prepare` gọi `mkdir()` không
`exist_ok`; dùng lại một id là lỗi. Mỗi lần sửa animation tạo revision mới.

## 2. Trạng thái hiện tại

- 93 unit test pass: `.venv/bin/python -m unittest discover -s tests -v`
- Frontend typecheck sạch: `cd frontend && npm run typecheck`
- Chạy app: `./run.sh` (Studio ở `:5173`, backend `:8000`, admin `/admin`)
- Ví dụ theo lĩnh vực trong `examples/`: toán (`do-thi-ham-so`, `pythagoras`),
  hóa (`benzen-va-phan-tu-nuoc`), lý (`con-lac-lo-xo`, `song-va-con-lac-don`).
  `ExampleCoverageTests` validate + compile **toàn bộ** thư mục này.

Hỗ trợ hiện có: 16 shape primitive, `plot` (đồ thị hàm số, biểu thức được duyệt
AST theo whitelist), `axes` có `x_range`/`y_range`, action `move` (direction +
distance hoặc dx/dy), `oscillate` (cycles), quay quanh `pivot` bằng
`parameters.angle`.

## 3. Cạm bẫy đã trả giá — đừng khám phá lại

**3.1. Mảng optional phải dùng `anyOf`, không dùng `{"type": ["array","null"]}`.**
OpenAI trả `HTTP 400 Invalid schema for response_format` **không nêu tên
property nào**, và `Draft202012Validator.check_schema` vẫn báo hợp lệ — nên lỗi
này cực tốn thời gian nếu đoán mò. Scalar và object thì type union vẫn chạy.
Xem `_make_nullable` và test `test_nullable_arrays_use_anyof_not_a_type_union`.
**Khi một thay đổi schema gây 400, hãy bisect thẳng vào endpoint thật** — request
bị từ chối ở khâu validate schema nên không tốn token.

**3.2. Strict Structured Outputs đắt gấp 5 lần về latency.** Strict bắt mọi
property optional phải xuất hiện, nên model dành phần lớn output để in `null`.
Đo thật trên `gpt-4.1-mini`, cùng một context: **strict 30.4s / 1020 output
token** so với **non-strict 6.2s / 533 token**; phần null chiếm ~180–214% so với
nội dung thật. Vì vậy `_SCENE_SPEC_ATTEMPTS = (False, False, True)` — hai lần
non-strict nhanh trước, strict là lưới an toàn cuối.

**3.3. Lỗi của non-strict có hệ thống, hãy normalize thay vì gọi lại LLM.** Đã
quan sát từ model thật, mỗi lỗi nay có một normalizer xác định:

| Model viết | Đúng phải là | Normalizer |
|---|---|---|
| `{"type": "rectangle"}` | `{"type":"shape","content":"rectangle"}` | `_normalize_object_types` |
| `points: [0,3,0,1]`, `[[0,3,0],[0,1,0]]`, `[0,3,[0,1]]` | `[[0,3],[0,1]]` | `_normalize_point_arrays` |
| `{"type": "draw"}` | `create` | `_normalize_action_types` |
| `id: "Oxy"`, `"angleArrow1"` | `oxy`, `angle_arrow1` | `_normalize_ids` |

Đo được trên ba prompt thật (toán / hóa / lý), trước và sau khi có bộ normalizer:

| | trước | sau |
|---|---|---|
| toán | 94.5s, **thất bại** | 32.7s, 0 repair |
| hóa | 226.9s, 2 repair | 37.3s, 0 repair |
| lý | 41.5s, 0 repair | 55.9s, 1 repair |
| | **2/3** | **3/3** |

Khi gặp lỗi non-strict mới **và ý định là rõ ràng**, thêm normalizer xác định —
đừng tốn một vòng round-trip. Hai ràng buộc khi viết normalizer:
`_normalize_ids` phải đổi cả `target_ids` qua cùng một mapping, nếu không spec
mất tính tự tham chiếu; và normalizer chỉ được sửa khi ý định **không nhập
nhằng** — `points: [0,3,1]` có thể là bất cứ thứ gì, hãy để vòng repair lo.

**3.4. Hai bug chỉ lộ ra khi render, không unit test nào bắt được.** Cả hai đều
"spec hợp lệ, Python hợp lệ, render thành công" nhưng ảnh sai:
- Object định vị bằng `style.points` bị `_compile_fallback_layout` xếp lại lên
  lưới, xé nát cấu trúc (lò xo rời khỏi trần, mũi tên lực bay sang góc phải).
- `plot` vẽ tràn ngoài `y_range` (x² tại x=4 là 15) làm bounding box phình lên,
  `scale_to_fit_height` co méo toàn cảnh. Nay bọc `np.clip`.

→ **Bài học bắt buộc áp dụng: mọi thay đổi ảnh hưởng tới hình học hoặc bố cục
phải được kiểm chứng bằng cách render thật rồi NHÌN ảnh, không chỉ chạy test.**

**3.4b. Object sống xuyên scene.** Mọi scene được sinh vào cùng một thân
`construct()`, và `_deduplicate_scene_objects` chủ động xoá khai báo lặp ở scene
sau. Vì vậy một `axes` khai báo ở scene 1 vẫn dùng được cho `plot` ở scene 5.
Bug thật đã gặp: kiểm tra `has_axes` theo từng scene làm hỏng toàn bộ domain
toán. Bất kỳ ràng buộc "phải khai báo trước khi dùng" nào cũng phải tính trên
**toàn spec**, không phải trong phạm vi một scene.

**3.5. Chưa có sandbox.** `rendering/local.py` chạy Python sinh ra bằng
`subprocess` ngay trên host, không container, không giới hạn CPU/RAM, chỉ có
timeout. `GOAL.md` và `docs/SECURITY.md` yêu cầu cô lập. **Đừng mô tả renderer
là an toàn.** Rủi ro hiện thấp vì LLM không viết code, nhưng lỗ hổng là thật.

**3.6. Tài liệu lệch code.** `docs/API.md` mô tả `/v1/*` không tồn tại (thực tế
là `/api/*`); `docs/ROADMAP.md` chưa tick các mục đã làm xong. Coi chúng là ý
định, không phải mô tả.

**3.7. Repo chưa có commit nào.** `git log` báo "does not have any commits yet";
toàn bộ mã đang untracked. Xử lý sớm.

## 4. Việc cần làm

### 4.0. Đang triển khai — Intake Plugin

Công việc hiện tại **không** nằm trong file này. Xem:

- `docs/INTAKE-TASKS.md` — phiếu giao việc T0–T7, mỗi task là một phiên agent
- `docs/INTAKE-PLUGIN.md` — đặc tả thiết kế

Nội dung: chèn một stage LLM rẻ (Creative Brief) trước `create_math_plan` để người
dùng chốt hướng dàn dựng trước khi tốn token và thời gian render, kèm một hợp đồng
chống-đầu-vào-sai (`run_intake` không bao giờ raise) và phần dọn legacy bắt buộc
(`llm/stages.py`, gỡ 5 stage đang lặp trong 3 provider class).

Các mục 4.1–4.3 dưới đây là backlog **sau** khi Intake xong.

### 4.1. Harness đo generality bằng benchmark thật

Hiện chỉ có 5 example **do chính chúng ta viết** — đó là một dạng fit cứng tinh
vi: ta chỉ chứng minh được hệ thống chạy trên những cảnh ta đã biết là chạy được.

Dùng **TheoremExplainBench**: `TIGER-Lab/TheoremExplainBench` trên HuggingFace,
giấy phép MIT, `datasets.load_dataset("TIGER-Lab/TheoremExplainBench")`. 240
định lý trên **Toán, Lý, Hóa, Khoa học máy tính**, ba mức khó, 68 phân ngành;
trường: `uid, subject, difficulty, theorem, description, subfield`.

Yêu cầu:
- Script chạy được lặp lại, lấy mẫu **phân tầng** theo `subject` × `difficulty`
  (mặc định 60 mục), có seed cố định để tái lập.
- Với mỗi mục: chạy pipeline, ghi lại **compile được hay không**, **render được
  hay không**, thời gian từng stage, token in/out, và thông điệp lỗi.
- Xuất báo cáo: tỉ lệ thành công tổng thể **và tách theo từng lĩnh vực** — con
  số theo lĩnh vực mới là thứ trả lời được câu hỏi "có fit cứng không".
- Mốc so sánh công bố: o3-mini đạt **93.8%** render thành công trên bench này.
- Không chạy toàn bộ 240 mục mặc định; mỗi lần chạy tốn tiền API thật.

Đây là thước đo cho mục tiêu "chạy được trên mọi prompt, mọi lĩnh vực".

### 4.2. Đóng vòng latency

`create_scene_spec` từng timeout 120s cho prompt phức tạp. Mục 3.2 đã xử lý phần
lớn, nhưng cần xác nhận bằng số trên tập benchmark, và cân nhắc:
- Timeout hiện tại 120s/call trong `OpenAICompatibleProvider` có còn hợp lý.
- Bốn stage LLM tuần tự (MathPlan → Storyboard → SceneSpec → review) — đo xem
  gộp hai stage đầu có đáng không.
- Model riêng cho từng stage: `LLMConfig` hiện chỉ có một trường
  `storyboard_model` dùng chung cho cả bốn stage vốn khác nhau hoàn toàn về yêu
  cầu (suy luận / cấu trúc dài / thị giác).

### 4.3. Chọn frame review thông minh hơn

Bằng chứng cho visual reviewer hiện là frame cuối + lưới 3×2 lấy mỗi 3 giây, cố
định (`pipeline.render_review_evidence`). Dự án `manim-generator` chọn frame
theo mật độ nội dung. Cùng chi phí, bằng chứng tốt hơn.

## 5. Định nghĩa "xong"

Một thay đổi chỉ được coi là xong khi:

1. `.venv/bin/python -m unittest discover -s tests` pass, và có test mới cho
   hành vi mới. Test phải chạy được **không cần cài Manim** (renderer và provider
   đều được fake).
2. `cd frontend && npm run typecheck` sạch, nếu có đụng frontend.
3. Nếu đụng hình học/bố cục/animation: **đã render thật và đã nhìn ảnh**.
4. Nếu đụng schema: đã kiểm chứng schema với endpoint thật (xem 3.1).
5. `CLAUDE.md` được cập nhật nếu phát hiện cạm bẫy mới hoặc đổi bất biến.

## 6. Quy tắc làm việc

- **Đo, đừng đoán.** Hai lần chẩn đoán sai tốn nhiều thời gian nhất trong dự án
  này đều đến từ suy luận "keyword nào trông đáng ngờ" thay vì bisect thẳng vào
  endpoint. Probe bị từ chối ở khâu validate schema không tốn token.
- **Báo cáo trung thực.** Nếu test đỏ thì nói rõ kèm output; nếu bỏ qua một phần
  thì nói rõ phần nào và vì sao. Không tuyên bố "đã xong" khi mới xong một nửa.
- Docstring và định danh bằng tiếng Anh; chuỗi hiển thị cho người dùng, thông
  báo lỗi và toàn bộ `docs/` bằng tiếng Việt.
- Lỗi được phân loại theo tầng (`SceneSpecValidationError`, `ManimCompilerError`,
  `PipelineError`, `RenderError`, `LLMProviderError`, `ConfigStoreError`) và ánh
  xạ sang HTTP trong `web/app.py`: 502 cho lỗi provider/config, 422 cho lỗi
  validate/compile/render.
- Gọi API thật thì tiêu tiền của người dùng. Dùng ít lần, có mục đích rõ, và nói
  trước khi chạy một loạt.
