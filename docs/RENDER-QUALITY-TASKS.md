# Chất lượng render — Work order T8–T12

> Tiếp nối `docs/INTAKE-TASKS.md` (T0–T7 đã xong). Cùng định dạng, cùng luật chung —
> **đọc `docs/INTAKE-TASKS.md` mục "Luật chung" trước, nó áp dụng nguyên vẹn ở đây.**
>
> Khác biệt duy nhất: các task này đụng vào hình học và bố cục, nên
> `docs/AGENT-BRIEF.md` §3.4 có hiệu lực — **phải render thật và NHÌN ảnh**, không
> chỉ chạy test.

---

## Ca lỗi gốc

Prompt: *"Hình hộp chữ nhật có chiều cao là 5 và diện tích mặt đáy là 4"*

Intake chạy đúng, người dùng chọn concept hợp lý. Pipeline sinh ra một video mà
frame cuối là 24 object chồng lên nhau, không đọc được gì.

Fixture đã lưu (đọc trước khi làm bất cứ task nào):

```
tests/fixtures/regression/box-overlap.scene-spec.json      ← spec thật, 24 object
tests/fixtures/regression/box-overlap.preview-review.json  ← review thật, 8 defect
```

> Bản gốc nằm ở `data/artifacts/rev_2026-08-01_22-27-53_0c2c76ec_v1/`, nhưng `data/`
> bị gitignore và bị `rmtree` sau mỗi revision — nên fixture đã được sao vào `tests/`.
> **Đừng trỏ test vào `data/`.**

Số đo của fixture, dùng làm mốc nghiệm thu:

| | |
|---|---|
| Tổng object | **24** trên 7 scene |
| Lệnh `create` / `fade_out` | **7 / 1** |
| Đa giác **cùng geometry, khác màu** | **5** (`box`, `box_layers`, `box_volume`, `box_colored`, `box_final`) — xem hộp cảnh báo ở T9, đây **không** phải ca merge |
| Cặp thứ hai, cũng khác màu | `base_yellow` (`#fffacd`) / `base_yellow_highlight` (`#ffff99`) |
| Peak object hiển thị đồng thời | **24** — sau lifecycle đo được **5** |
| Object tràn khung | `box` có points tới `y=6`, khung là `y=[-4,4]` |
| Thời lượng đứng yên | 23s `wait` trên tổng 37s |
| Thời gian chạy | 139s, trong đó **61s repair thất bại** |

### Bốn nguyên nhân độc lập

| # | Nguyên nhân | Task |
|---|---|---|
| 1 | Model tự viết points cho hình 3D → sai, và lặp lại cái sai 6 lần | **T8** |
| 2 | Không có vòng đời object; `_compile_fit_to_frame` scale theo từng scene nên cùng một hình ra hai cỡ | **T9** |
| 3 | `SCENE_SPEC_REPAIR` sinh lại toàn bộ spec, một lần, hỏng là chết | **T10** |
| 4 | Reviewer đòi thứ compiler không dựng được, và giao 8 việc cho một lượt repair | **T11** |

`T12` là latency, độc lập với bốn cái trên.

### Baseline

```bash
.venv/bin/python -m unittest discover -s tests     # phải kết thúc bằng OK
cd frontend && npm run typecheck                    # sạch
```

**Ghi lại số test trước khi động vào bất cứ thứ gì, và không được để nó giảm.** Đừng tin
con số viết trong tài liệu — suite đang lớn lên (93 → 135 → 153 trong hai ngày), một con
số hard-code sẽ cũ trong vài ngày.

### Phụ thuộc

```
T8 ──▶ T9 ──▶ T11
T10 độc lập
T12 độc lập
```

T8 và T9 phải theo thứ tự: T9 đếm object và toạ độ trên fixture, mà T8 đổi cách hình
khối được biểu diễn.

**T13 (chưa mở):** action đổi style cho object đã tồn tại. Cần thiết nếu muốn gộp thật
5 hộp khác màu thành 1 — schema hiện không có action nào làm được. Xem hộp cảnh báo
đầu T9.

---

## [ ] T8 — Primitive 3D bằng phép chiếu

**Mục tiêu:** để compiler sinh hình khối, thay vì để LLM viết danh sách đỉnh.

**Vì sao:** docstring của `_compile_path_generator` (`compiler/manim.py:270`) đã viết
sẵn nguyên tắc — *"These are the periodic paths an LLM cannot reliably spell out as a
vertex list, so the spec states intent … and the compiler does the trigonometry."*
Hình hộp 3D là **chính xác** cùng bài toán, và fixture là bằng chứng: model viết tay
9 điểm, sai (tràn `y=6`), rồi lặp lại cái sai đó 5 lần.

**KHÔNG dùng `ThreeDScene`.** Lý do, đừng phải hỏi lại:
- Toàn bộ scene phải đổi sang `ThreeDScene`; không trộn được 2D/3D trong cùng
  `construct()` như kiến trúc hiện tại.
- `Text`/`MathTex` xoay theo camera thành không đọc được, phải bọc
  `add_fixed_in_frame_mobjects` — mà nhãn công thức là **nội dung chính** của video
  giáo dục.
- Render chậm hơn nhiều lần. Draft hiện chỉ mất 6s, đó là tài sản.
- Sách giáo khoa vẽ hình hộp bằng phép chiếu 2D. Đó là thứ người dùng kỳ vọng.

`ThreeDScene` chỉ đáng cân nhắc khi cần **xoay camera để lộ cấu trúc** — quyết định
riêng, phạm vi riêng, không thuộc task này.

**Được sửa:**
- `src/ai_manim_studio/compiler/manim.py`
- `src/ai_manim_studio/domain/scene_spec.py`
- `src/ai_manim_studio/schemas/scene-spec.schema.json`
- `src/ai_manim_studio/llm/prompts.py`
- `examples/hinh-hoc-khong-gian.scene-spec.json` **và**
  `src/ai_manim_studio/examples/hinh-hoc-khong-gian.scene-spec.json` (mới, xem bẫy dưới)
- `tests/unit/test_manim_compiler.py`, `tests/unit/test_scene_spec.py`

**Cấm đụng:** `llm/providers.py`, `llm/stages.py`, `intake/`, `web/`, `pipeline.py`,
`frontend/`.

### Việc

**1. Schema:** thêm `depth` vào `$defs/style/properties` (number, > 0, ≤ 20).
`style.additionalProperties` là `false` nên **không thêm là schema từ chối ngay**.

**2. Phép chiếu cabinet** — một hàm dùng chung, không lặp lại cho từng primitive:

```
θ = 45°, k = 0.5          (k=1.0 làm chiều sâu lấn át, hình đọc như khối vuông)
(x, y, z)  →  (x + z·k·cosθ,  y + z·k·sinθ)
offset o   =  d · k · cos45°  ≈  0.3536 · d       (bằng nhau cho cả hai trục)
```

**3. `box3d`** — tham số `width` (w), `height` (h), `depth` (d). Bốn đỉnh mặt trước:

```
FL_B=(-w/2,-h/2)   FR_B=(w/2,-h/2)   FR_T=(w/2,h/2)   FL_T=(-w/2,h/2)
mặt sau = mặt trước + (o, o)
```

Nhìn từ trước-trên-phải: **đỉnh khuất là đáy-sau-trái** `BL_B = (-w/2+o, -h/2+o)`.
Ba cạnh chạm đỉnh đó vẽ nét đứt, phần còn lại nét liền:

```python
VGroup(
    VMobject(**kw).set_points_as_corners([FL_B, FR_B, FR_T, FL_T, FL_B]),   # mặt trước
    VMobject(**kw).set_points_as_corners([FL_T, FR_T, BR_T, BL_T, FL_T]),   # mặt trên
    VMobject(**kw).set_points_as_corners([FR_B, BR_B, BR_T, FR_T, FR_B]),   # mặt phải
    DashedLine(BL_B, BR_B, **kw),
    DashedLine(BL_B, BL_T, **kw),
    DashedLine(BL_B, FL_B, **kw),
)
```

Nét đứt ở cạnh khuất là thứ khiến mắt đọc ra 3D — bỏ nó đi thì hình thành một mớ
đường thẳng.

**4. Bốn primitive còn lại**, cùng phép chiếu:

| Tên | Tham số | Ghi chú dựng hình |
|---|---|---|
| `prism` | `sides`, `radius`, `height` | hai đa giác đều chồng, nối các đỉnh; cạnh sau nét đứt |
| `cylinder3d` | `radius`, `height` | ellipse trên đầy đủ; ellipse dưới: cung trước liền, cung sau đứt; hai đoạn thẳng bên |
| `cone3d` | `radius`, `height` | ellipse đáy (nửa sau đứt) + hai đoạn từ đỉnh |
| `pyramid` | `sides`, `radius`, `height` | đa giác đáy + các cạnh bên; cạnh sau đứt |

**Làm `box3d` trước, render thật, nhìn ảnh, rồi mới làm bốn cái còn lại.** Nếu phép
chiếu sai thì sai cả năm — phát hiện trên một cái rẻ hơn trên năm cái.

**5. Alias tiếng Việt** vào `_SHAPE_ALIASES`: `hình hộp chữ nhật`, `hình lập phương`
(→ `box3d`, `depth=width=height`), `khối hộp`, `hình trụ`, `hình nón`, `hình chóp`,
`lăng trụ`, cùng tên class Manim (`Cube`, `Prism`, `Cylinder`, `Cone`).

**6. Một dòng vào `_SHAPE_VOCABULARY`** để composer biết là có: *"Hình khối không
gian dùng `box3d` / `prism` / `cylinder3d` / `cone3d` / `pyramid` với `width`,
`height`, `depth`; **không tự viết `style.points` cho hình khối**."*

**7. Example mới** `hinh-hoc-khong-gian.scene-spec.json`, đặt vào **cả hai** thư mục
`examples/` (để `ExampleCoverageTests` validate và compile) **và**
`src/ai_manim_studio/examples/` (để runtime đọc được) — xem bẫy bên dưới.

### Bẫy đã biết

- **Thêm primitive, không thêm lĩnh vực** (`AGENT-BRIEF.md` §1.3). Năm cái trên đều
  là phép chiếu của một khối lồi — chúng dùng chung một hàm chiếu. Nếu bạn thấy mình
  viết nhánh thứ sáu trong `_compile_shape` cho "hình hộp có nắp mở", bạn đang đi sai.
- `_compile_shape` trả **một chuỗi biểu thức**, và `VGroup(...)` là một biểu thức hợp
  lệ — không cần đổi chữ ký hàm.
- Đơn vị góc trong `style` là **độ**, compiler nhân `* DEGREES`. Giữ đúng quy ước.
- Object 3D **không** được mang `style.points`, nên nó **không** bị loại khỏi
  `_compile_fallback_layout` — kiểm tra xem fallback layout có kéo nó đi đâu không.
- **`schemas/` và `examples/` tồn tại hai bản, và chúng phục vụ hai mục đích khác nhau.**
  Runtime đọc bản trong `src/ai_manim_studio/`; còn `ExampleCoverageTests`
  (`tests/unit/test_scene_spec.py:92`) quét bản ở **root**. Thêm example chỉ vào một bên
  ⇒ hoặc được test mà không bao giờ chạy, hoặc chạy mà không ai test. Đây là nợ do T7
  để lại. **Trong task này: thêm vào cả hai.** Việc gộp hai bản làm một là quyết định
  riêng, đừng tự làm ở đây.

### Nghiệm thu

```bash
.venv/bin/python -m unittest discover -s tests          # baseline + test mới, OK
.venv/bin/ai-manim validate examples/hinh-hoc-khong-gian.scene-spec.json
.venv/bin/ai-manim render examples/hinh-hoc-khong-gian.scene-spec.json --still
```

| Test | Kiểm |
|---|---|
| `test_box3d_emits_three_solid_faces_and_three_dashed_edges` | cấu trúc VGroup |
| `test_cube_alias_sets_equal_dimensions` | `hình lập phương` ⇒ w=h=d |
| `test_box3d_fits_declared_bounds` | mọi đỉnh chiếu nằm trong `x=[-7,7]`, `y=[-4,4]` với tham số hợp lý |
| `test_depth_rejected_without_schema_change` | bỏ `depth` khỏi schema ⇒ validate fail (canh `additionalProperties`) |
| `test_vietnamese_solid_aliases_resolve` | 7 alias ở mục 5 |
| `ExampleCoverageTests` | example mới compile được |

**Xong khi:** đã chạy `--still` và **đã nhìn ảnh** — hình hộp phải đọc ra là hình
hộp, ba cạnh khuất nét đứt, nằm trong khung. Đính ảnh vào báo cáo.

**Rollback:** `git checkout -- src/ai_manim_studio/compiler/ src/ai_manim_studio/domain/ src/ai_manim_studio/schemas/`

---

## [ ] T9 — Vòng đời object và scale toàn cục

**Phụ thuộc:** T8 xong.

**Mục tiêu:** hết chồng hình. Các sửa đổi xác định, **không tốn một token nào**.

> **Đọc trước khi làm — kết quả đo trên fixture, không phải phỏng đoán.**
>
> 5 đa giác `box`, `box_layers`, `box_volume`, `box_colored`, `box_final` có
> `style.points` **giống hệt từng byte**, nhưng **màu khác nhau**:
>
> ```
> box            fill=#ffffcc  stroke=2  color=#000000
> box_layers     fill=#ddffaa  stroke=2  color=#006600
> box_volume     fill=#ccddff  stroke=2  color=#0033cc
> box_colored    fill=#aaffaa  stroke=2  color=#006600  opacity=0.5
> box_final      fill=#eeeeff  stroke=2  color=#000080
> ```
>
> Ý đồ của model là **cùng một cái hộp, mỗi beat đổi màu để nhấn một ý khác**. Nên:
>
> - **Merge KHÔNG phải là cách sửa ca này.** Với điều kiện đúng đắn (style phải giống
>   hệt), merge bắt được **0** object trên fixture. Gộp theo geometry mà bỏ qua màu sẽ
>   **xoá mất tiến trình màu** — mất thông tin, không phải sửa lỗi.
> - **Lifecycle một mình đã đủ**: đo được **peak 24 → 5** object hiển thị đồng thời,
>   và **7 lệnh `fade_out`** được chèn. Đây là đường tới hạn của task.
>
> Muốn thật sự gộp 5 hộp thành 1 thì cần một action đổi style cho object đã tồn tại —
> schema hiện **không có** (`create`/`write`/`transform`/`move`/`oscillate`/`highlight`/
> `fade_in`/`fade_out`/`wait`). Đó là thêm action type mới, phạm vi riêng → **T13**,
> không thuộc T9.

**Được sửa:**
- `src/ai_manim_studio/llm/legacy_helpers.py` (nơi các `_normalize_*` đang ở)
- `src/ai_manim_studio/llm/stages.py` (đăng ký vào `SCENE_SPEC.postprocess`)
- `src/ai_manim_studio/llm/prompts.py`
- `src/ai_manim_studio/compiler/manim.py` (chỉ `_compile_fit_to_frame`)
- `tests/unit/test_render_quality.py` (mới)

**Cấm đụng:** `intake/`, `drafts.py`, `web/`, `pipeline.py`, `frontend/`,
`domain/scene_spec.py`.

### Việc

**1. `_normalize_scene_lifecycle`** — đây là việc chính, làm trước. Cuối mỗi scene,
chèn `fade_out` cho object mà:
- lần cuối được khai báo hoặc tham chiếu là ở scene này, **và**
- không có object nào ở scene sau phụ thuộc vào nó

Ràng buộc phụ thuộc: **`axes` phải sống nếu có `plot` ở scene sau.** Đây là bug thật
đã ghi trong `CLAUDE.md` — kiểm tra `has_axes` theo từng scene đã làm hỏng toàn bộ
domain toán trong khi mọi unit test vẫn xanh. Mọi ràng buộc "còn cần hay không" phải
tính trên **toàn spec**.

Thời lượng `fade_out` lấy từ `wait` của chính scene đó để tổng duration không đổi —
nếu đổi thì `_normalize_derived_durations` sẽ phải chạy lại sau nó.

**2. `_merge_identical_objects`** — cùng `type` + `content` + **toàn bộ `style`** ⇒ giữ
object đầu tiên, xoá các bản sau, **redirect mọi `target_ids`**.

Đây là **lưới an toàn, không phải cách sửa fixture** — nó bắt được 0 object ở đây, và
đó là kết quả đúng (xem hộp cảnh báo đầu task). Nó tồn tại để chặn trường hợp model
khai báo lại một object y hệt, kể cả màu.

> Anh em với `_deduplicate_scene_objects` hiện có nhưng khác điều kiện: cái cũ gộp
> trùng **cùng id**, cái mới gộp trùng **cùng nội dung, khác id**. Fixture không kích
> hoạt cái cũ lần nào (log không có dòng "Đã tái sử dụng object").

**3. Scale toàn cục thay cho scale từng scene.** `_compile_fit_to_frame`
(`compiler/manim.py:86`) hiện tạo `VGroup` **chỉ gồm object của scene đó**:

```python
group_name = f"_layout_{scene['id']}"
object_names = ", ".join(o["id"] for o in objects)   # ← chỉ scene này
```

Hệ quả: `box` (beat1) và `box_layers` (beat4) có points giống hệt nhau nhưng nằm
trong hai nhóm khác nhau → **hai hệ số scale khác nhau** → hai kích thước trên màn
hình. Và object của scene 1 vẫn hiển thị khi scene 4 scale nhóm của nó, nên chúng
phân kỳ dần.

Sửa: tính **một** hệ số cho toàn spec, áp một lần, hoặc bỏ scale động và để
`_normalize_frame_fit` kéo toạ độ về khung ở tầng spec. Cách sau tốt hơn — nó giữ
compiler thuần xác định và làm lỗi nhìn thấy được trong `scene-spec.json`.

**4. Một câu vào `_SCENE_COMPOSER_SYSTEM_PROMPT`:**

> *"Object đã khai báo vẫn còn trên màn hình ở mọi scene sau. Muốn dùng lại thì tham
> chiếu đúng id cũ — đừng khai báo object mới cùng nội dung. Không cần nữa thì phải
> `fade_out`."*

System prompt hiện nói id sống xuyên scene nhưng **không nói hệ quả**. Model hiểu
"được phép khai báo mới", không hiểu "cái cũ vẫn nằm đó".

**5. Cap `wait`** ở 2.5s mỗi action. Fixture có 23/37 giây đứng yên.

### Nghiệm thu — chạy trên fixture thật

```bash
.venv/bin/python -m unittest tests.unit.test_render_quality -v
.venv/bin/python -m unittest discover -s tests
```

Mốc dưới đây **đã đo thật trên fixture**, không phải ngưỡng phỏng đoán. Đúng con số,
không phải "≥" hay "≤" — ngưỡng lỏng cho phép implement nửa vời vẫn xanh.

| Test | Mốc trên fixture |
|---|---|
| `test_lifecycle_peak_concurrent_objects` | peak hiển thị đồng thời **24 → đúng 5** |
| `test_lifecycle_inserts_fade_out_per_scene` | số lệnh `fade_out` **1 → đúng 7** |
| `test_lifecycle_keeps_axes_alive_for_later_plot` | ← bảo vệ bug đã biết ở `CLAUDE.md` |
| `test_lifecycle_preserves_total_duration` | tổng vẫn **37s** sau khi chèn fade |
| `test_merge_finds_nothing_on_fixture` | merge bắt **đúng 0** — 5 hộp khác màu, giữ nguyên |
| `test_merge_collapses_byte_identical_objects` | spec tự dựng, 2 object y hệt kể cả style → 1 |
| `test_merge_redirects_target_ids` | không `target_id` nào trỏ vào id đã bị xoá |
| `test_identical_geometry_gets_identical_scale` | ← bug scale per-scene |
| `test_all_points_within_frame` | mọi toạ độ trong `x=[-7,7]`, `y=[-4,4]`; fixture có `y=6` |
| `test_wait_is_capped` | không `wait` nào > 2.5s; fixture có 23/37s là `wait` |

**Xong khi:** cả bảng xanh **và** đã render fixture rồi nhìn ảnh — frame cuối phải
đọc được, không chồng chữ. Đính ảnh trước/sau vào báo cáo.

---

## [ ] T10 — Repair dạng patch

**Phụ thuộc:** không. Làm song song với T8/T9 được.

**Lỗi thật cần diệt:**

```
Stage scene_spec_repair thất bại: Scene beat1: action tham chiếu object
chưa tồn tại: base_area, base_area_text, height_arrow, height_text
```

`base_area_text`, `height_arrow`, `height_text` **có tồn tại** trong beat1 của spec
gốc. Repair model giữ nguyên actions nhưng bỏ mảng `objects` — nó tưởng chỉ cần trả
phần thay đổi. 61 giây LLM ném đi.

**Được sửa:** `src/ai_manim_studio/llm/stages.py`, `prompts.py`, `legacy_helpers.py`,
`src/ai_manim_studio/schemas/scene-spec-patch.schema.json` (mới), `tests/unit/test_revise.py`
**Cấm đụng:** `compiler/`, `domain/`, `intake/`, `drafts.py`, `web/`, `frontend/`.

### Việc

**1. Đổi `SCENE_SPEC_REPAIR` sang trả danh sách thao tác**, không phải cả spec:

```jsonc
{"operations": [
  {"op": "add_object",    "scene_id": "beat1", "object": {…}},
  {"op": "set_style",     "object_id": "box",  "style": {"fill_color": "#FFE9A8"}},
  {"op": "remove_object", "object_id": "box_small"},
  {"op": "set_content",   "object_id": "height_text", "content": "5"}
]}
```

Áp bằng code xác định. Hai lợi ích, cái thứ hai quan trọng hơn:
- Output ngắn hơn cả chục lần ⇒ **61s → ~8s**
- **Không còn khả năng bỏ sót khai báo object** — lỗi trên trở thành *bất khả thi về
  mặt cấu trúc*, chứ không phải được validator bắt sau khi đã tiêu 61 giây

**2. Cho stage repair có vòng lặp như composer.** Hiện `create_scene_spec` có
`strict_attempts=(False, False, True)` kèm repair turn, còn stage repair đi qua
`_structured_completion` — một lần, hỏng là chết. Sau T1 việc này chỉ là điền hai
field trên `Stage`: `strict_attempts` và `repair_hint`. **Đây là payoff của T1.**

**3. Thao tác không áp được thì bỏ qua thao tác đó, không huỷ cả patch.** Sửa được 6/8
tốt hơn sửa 0/8.

### Bẫy đã biết
- Patch áp xong vẫn phải chạy `validate_scene_spec` và toàn bộ normalizer.
- `remove_object` phải xoá luôn mọi `target_ids` trỏ tới nó, nếu không spec mất tính
  tự tham chiếu — cùng loại lỗi mà `_normalize_ids` phải xử lý (`AGENT-BRIEF.md` §3.3).
- Patch rỗng là hợp lệ (reviewer approve) — không được coi là lỗi.

### Nghiệm thu

```bash
.venv/bin/python -m unittest tests.unit.test_revise -v
.venv/bin/python -m unittest discover -s tests
```

| Test | Kiểm |
|---|---|
| `test_patch_cannot_drop_object_declarations` | ← tái hiện đúng lỗi gốc, phải không xảy ra được |
| `test_unapplicable_operation_is_skipped_not_fatal` | 6/8 vẫn hơn 0/8 |
| `test_remove_object_clears_dangling_targets` | |
| `test_empty_patch_is_valid` | |
| `test_repair_stage_retries_on_invalid_patch` | `strict_attempts` có hiệu lực |

**Xong khi:** `test_patch_cannot_drop_object_declarations` xanh.

---

## [ ] T11 — Reviewer biết giới hạn của compiler

**Phụ thuộc:** T8 xong (reviewer cần biết đã có primitive 3D).

**Vấn đề:** `box-overlap.preview-review.json` trả **8 defect và 8 repair_instruction**
trong một lượt, gồm những thứ compiler không dựng được:

- *"hình hộp chữ nhật 3D rõ ràng"* — trước T8 hệ thống chỉ có primitive 2D
- *"phân lớp hình hộp thành các lớp cao 1 đơn vị"*
- *"bảng so sánh diện tích đáy / toàn phần / thể tích"*

Reviewer không biết khả năng thật của compiler nên đòi cái không thể. Rồi giao 8 việc
cho một lượt repair — kể cả repair không hỏng thì cũng không làm nổi 8 thứ.

**Được sửa:** `src/ai_manim_studio/llm/prompts.py`,
`src/ai_manim_studio/schemas/preview-review.schema.json`, `tests/unit/test_llm_providers.py`
**Cấm đụng:** mọi thứ khác.

**Việc:**
1. Bơm **capability envelope** vào system prompt của reviewer: danh sách primitive có
   thật (sinh từ `CANONICAL_SHAPES`, đừng chép tay — chép tay là lệch), danh sách
   action có thật, và câu *"không được yêu cầu thứ nằm ngoài danh sách này"*.
2. `maxItems: 3` cho `defects` và `repair_instructions` trong schema, sắp theo mức
   nghiêm trọng giảm dần.
3. Prompt nói rõ: *"chỉ báo lỗi cản trở việc đọc hiểu — chữ chồng, object bị cắt, sai
   toán học, thiếu hẳn thứ người dùng yêu cầu. Không đòi thêm animation, chứng minh
   hay chi tiết trang trí mà người dùng không hỏi."* (Bản hiện tại đã có ý này nhưng
   không có trần số lượng nên nó bị pha loãng.)

**Bẫy:** giữ prompt reviewer **trung tính về chủ đề** — `PromptNeutralityTests` đang
canh. Danh sách primitive là năng lực hệ thống, không phải kiến thức miền, nên được
phép nằm trong system prompt.

**Nghiệm thu:**

```bash
.venv/bin/python -m unittest discover -s tests
```

| Test | Kiểm |
|---|---|
| `test_review_defects_capped_at_three` | schema từ chối 4 defect |
| `test_reviewer_prompt_lists_only_real_primitives` | sinh từ `CANONICAL_SHAPES`, không hard-code |
| `test_reviewer_prompt_stays_topic_neutral` | `PromptNeutralityTests` |

**Gọi API thật:** tối đa **2 lần**, để xác nhận schema mới không bị 400. Nói trước.

---

## [ ] T12 — Latency

**Phụ thuộc:** không.

**Số đo thật từ ca lỗi gốc — tổng 139s:**

```
math_planning       6s
storyboarding      11s
scene_composing    43s   ← lớn nhất
render draft        6s
review             12s
repair             61s   ← thất bại, ném đi
```

**LLM chiếm 133/139s. Render chỉ 6s.** Tối ưu render là tối ưu nhầm chỗ.

**Được sửa:** `src/ai_manim_studio/config_store.py`, `web/app.py`, `drafts.py`,
`llm/providers.py`, `llm/stages.py`, `frontend/src/pages/AdminPage.tsx`,
`src/ai_manim_studio/schemas/`, test tương ứng
**Cấm đụng:** `compiler/`, `domain/`, `intake/triage.py`, `intake/resolve.py`.

### Việc

**1. Prefetch MathPlan trong lúc người dùng trả lời brief** — 6s → 0s cảm nhận.

MathPlan chỉ phụ thuộc `prompt`. Người dùng đang đọc câu hỏi ở bước 2 thì nó chạy nền,
kết quả cất vào `drafts.math_plan_json`.

> **Đổi thiết kế, phải cập nhật `docs/INTAKE-PLUGIN.md` §6.3:** bản hiện tại bơm
> `resolved_brief` vào **cả bốn** stage. Để prefetch hợp lệ, **MathPlan không được
> nhận `resolved_brief`** — brief chỉ tác động từ Storyboard trở đi. Hợp lý về ngữ
> nghĩa: sự thật toán học không đổi theo đối tượng người xem, chỉ cách trình bày đổi.

Prefetch hỏng thì im lặng bỏ qua, chạy lại bình thường ở bước generate.

**2. Model riêng cho từng stage** — 17s → ~5s.

`LLMConfig` hiện chỉ có **một** trường `storyboard_model` dùng chung cho bốn stage
khác hẳn nhau về yêu cầu (suy luận / cấu trúc dài / thị giác). MathPlan và Storyboard
output ngắn, model nhanh làm trong 1-2s; chỉ SceneSpec cần model mạnh.

Thêm các trường **optional**, rỗng thì rơi về `storyboard_model` — cấu hình cũ không
được vỡ. Cần migration cho bảng SQLite hiện có.

**3. Cap beats ở 5** trong `visual-storyboard.schema.json` (hiện `maxItems: 12`,
fixture dùng 7). Ít beat ⇒ ít object ⇒ ít output token ⇒ `scene_composing` nhanh hơn.
T9 đã bỏ được 5 object thừa; cái này chặn từ tầng trên.

### Nghiệm thu

```bash
.venv/bin/python -m unittest discover -s tests
cd frontend && npm run typecheck
```

| Test | Kiểm |
|---|---|
| `test_math_plan_ignores_resolved_brief` | điều kiện để prefetch hợp lệ |
| `test_prefetch_failure_is_silent` | prefetch hỏng ⇒ generate vẫn chạy |
| `test_stage_models_fall_back_to_storyboard_model` | config cũ không vỡ |
| `test_config_migration_adds_nullable_columns` | DB hiện có nâng cấp được |
| `test_storyboard_schema_caps_beats` | |

**Xong khi:** chạy thật một prompt end-to-end, dán log có mốc thời gian vào báo cáo.
Mục tiêu **< 60s** cho đường thuận lợi (từ 78s).

---

## Đích đến chung

| | Trước | Sau T8–T12 |
|---|---|---|
| Object trong spec | 24 | ~12 |
| Đa giác trùng lặp | 5 | 0 |
| `fade_out` | 1 | ≥ 4 |
| Object tràn khung | có | 0 |
| Đường thuận lợi | 78s | ~45s |
| Có 1 lần repair | 139s | ~53s |
| Repair thất bại | 61s ném đi | bất khả thi về cấu trúc |

**Mẫu báo cáo:** dùng nguyên mẫu ở cuối `docs/INTAKE-TASKS.md`, thêm một mục bắt buộc
cho T8 và T9:

```markdown
**Ảnh render:** (bắt buộc với task đụng hình học — AGENT-BRIEF §3.4)
- trước: {đường dẫn}
- sau:   {đường dẫn}
- nhận xét khi nhìn ảnh: …
```
