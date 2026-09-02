# Schema là tập lệnh, không phải cái hộp

> Tài liệu tổng hợp. Nó không giao việc — nó nói **cách nghĩ** về mọi thay đổi
> SceneSpec từ nay về sau. Phiếu giao việc nằm ở `docs/RENDER-QUALITY-TASKS.md`.
>
> Viết sau khi vá 10 normalizer mà video vẫn chưa dùng được, rồi thử một góc nhìn
> khác và sửa được trong 40 dòng code.

---

## 0. Đọc mục này trước — nguyên tắc dưới đây CHƯA được chứng minh

Tài liệu này viết trước khi có phép đo nào. Ngay sau đó chúng tôi đo, và **lần áp
dụng đầu tiên của chính nguyên tắc này làm kết quả tệ đi.**

**Thí nghiệm** — 15 prompt chương trình phổ thông chưa từng xuất hiện trong dự án
(cố ý không có Pythagoras, không có hình tròn), rải toán/lý/hoá/thuật toán. Chạy một
lượt, không repair. Chấm bằng mắt trên ảnh render: *dùng được / phải sửa / vứt*.
Biến duy nhất thay đổi giữa hai lượt là `SCENE_COMPOSER_SYSTEM_PROMPT`.

| | Lượt 1 — nguyên trạng | Lượt 2 — ép dùng `anchor`/`edge` |
|---|---|---|
| Spec hợp lệ | **14**/15 | **9**/15 |
| Render được | 13 | 7 |
| **Dùng được** | **5** (33%) | **1** (7%) |
| Object dùng `anchor` | 0% | 34% |
| Object còn dùng `x`/`y` | 74% | 51% |

Hai ca **dùng được** ở lượt 1 (`a3` hệ trục Oxy, `p3` phản xạ ánh sáng) tụt xuống
"phải sửa" ở lượt 2.

**Vì sao hỏng** — 4 trong 6 spec hỏng là do chính thay đổi này:

- **3 ca** trượt luật validator *"anchor phải khai báo trước đó"*. Luật đó sai về
  nguyên tắc: mọi scene đổ vào một `construct()`, nên **thứ tự khai báo là việc của
  compiler** (sắp topo), không phải việc của model. Nó vi phạm đúng nguyên tắc §9.2
  của chính tài liệu này.
- **1 ca** vỡ vì bug trong normalizer mới.

**Bài học lớn nhất, và nó không nằm trong phần còn lại của tài liệu:**

> **Không thể chuyển vocabulary nửa vời. 34% adoption tệ hơn 0%.**
>
> Khi một nửa object neo quan hệ còn một nửa đặt tuyệt đối, hai hệ toạ độ đánh nhau
> qua `_compile_fit_to_frame`: hình bị co, nhãn neo theo, object tuyệt đối thì không.
> Muốn chuyển thì phải **bỏ hẳn `x`/`y` khỏi schema** cho loại object đó — không phải
> khuyên model đừng dùng.

**Trạng thái hiện tại:** schema và compiler vẫn hỗ trợ `anchor`/`edge` (đã chứng minh
cho ảnh sạch trên spec viết tay); system prompt đã hoàn tác về nguyên trạng. Patch
lượt 2 giữ lại để tham chiếu.

**Cách đọc phần còn lại:** nó là **bộ sinh giả thuyết**, không phải bảo đảm. Mỗi mục
trong bảng backlog §6 là một giả thuyết chưa kiểm chứng. **Đo trước và sau mỗi thay
đổi schema.** Baseline hiện tại là **5/15**; bất kỳ thay đổi nào cũng phải so với con
số đó, không phải so với số test xanh.

---

## 1. Góc nhìn cũ, và chỗ nó hết đường

Nguyên tắc nền của dự án vẫn đúng và không bàn lại:

> **LLM không viết Python. LLM điền SceneSpec; compiler biến SceneSpec thành mã một
> cách xác định.**

Nhưng kèm theo nó là một giả định ngầm chưa ai nói ra:

> *SceneSpec là một cái hộp trung tính. Model điền vào. Điền sai thì ta bắt lỗi.*

Dưới giả định đó, mỗi lần render hỏng sinh ra một normalizer. Đếm hiện tại:

```
_normalize_object_types     _normalize_action_types     _normalize_ids
_normalize_point_arrays     _normalize_derived_durations _normalize_known_geometry
_normalize_scene_lifecycle  _merge_identical_objects     _deduplicate_scene_objects
_cap_wait_actions
```

**Mười cái.** Và sau cả mười, prompt *"Hình hộp chữ nhật có chiều cao là 5 và diện
tích mặt đáy là 4"* vẫn cho ra một khung hình không đọc được: 24 object chồng lên
nhau, hộp tràn ra ngoài khung, công thức đè lên hình.

Vá xong lifecycle thì lỗi không biến mất — nó **dời chỗ**: hết chồng, nhưng khung
cuối trắng trơn và chữ vẫn đè lên hình.

Đó là dấu hiệu của chẩn đoán sai tầng. Mười cái vá không hội tụ.

## 2. Góc nhìn mới

> **Schema không phải cái hộp. Schema là tập lệnh của model.**
>
> **Model chỉ sai được ở những chỗ schema cho phép nó nói. Mỗi trường là một cơ hội
> sai. Mỗi trường bỏ đi là một lớp bug trở nên bất khả thi.**

Hệ quả trực tiếp:

> **Đừng kiểm tra đầu ra của model. Hãy thu hẹp thứ nó được phép nói.**

Và một công cụ chẩn đoán dùng được ngay:

> **Mỗi normalizer là bằng chứng của một khuyết tật schema.**
>
> Normalizer tồn tại vì schema hỏi model một thứ model không tính đúng được. Viết
> thêm normalizer là chấp nhận khuyết tật đó vĩnh viễn.

## 3. Phép thử một trường có nguy hiểm không

Hỏi đúng một câu:

> **Model có thể điền sai trường này theo cách vẫn qua được validate không?**

| Trường | Điền sai vẫn hợp lệ? | |
|---|---|---|
| `x: 3` | ✅ luôn hợp lệ | **nguy hiểm** |
| `points: [[-2, 6]]` | ✅ luôn hợp lệ, dù tràn khung | **nguy hiểm** |
| `duration_seconds: 42` | ✅ hợp lệ tới khi cộng lại mới lệch | **nguy hiểm** |
| `font_size: 48` | ✅ luôn hợp lệ, dù chữ tràn | **nguy hiểm** |
| `anchor: "hop"` | ❌ object phải tồn tại **và** khai báo trước | an toàn |
| `content: "hình hộp chữ nhật"` | ❌ phải khớp `CANONICAL_SHAPES` | an toàn |

Trường an toàn là trường mà **sai thì hỏng ngay lúc validate**, không phải lúc nhìn ảnh.

Đây chính là bài học `AGENT-BRIEF.md` §3.4 đã ghi — *"spec hợp lệ, Python hợp lệ,
render thành công, ảnh sai"* — nhưng ghi như một cạm bẫy phải cẩn thận, chứ chưa ghi
như một **tiêu chí thiết kế schema**.

## 4. Ba nước đi đã làm — hoá ra là một

Dự án đã đi đúng hướng này ba lần, mỗi lần sau một sự cố, và chưa lần nào gọi tên nó.
Nên chưa lần nào tổng quát hoá được.

| | Model từng phải viết | Đổi thành | Lớp bug biến mất |
|---|---|---|---|
| `zigzag` / `wave` | danh sách đỉnh | 2 điểm neo + số chu kỳ + biên độ | vertex list sai |
| `box3d` *(T8)* | 9 điểm của phép chiếu | `width` / `height` / `depth` | hình khối méo, tự cắt |
| `anchor` / `edge` *(vừa xong)* | `x` / `y` tuyệt đối | "bên phải hộp, cách 0.5" | chữ đè hình, tràn khung |

Docstring của `_compile_path_generator` đã phát biểu nguyên tắc từ lâu:

> *"the spec states intent — endpoints, period count, amplitude — and the compiler
> does the trigonometry"*

Nó đúng cho mọi trường, không riêng đường tuần hoàn. **Cả ba nước đi là cùng một
nước: lấy lại phần tính toán từ model, giao cho compiler.**

### Bằng chứng của nước đi thứ ba

Cùng một yêu cầu, spec viết tay **không có một toạ độ nào**:

```json
{"id": "nhan_cao",  "content": "h = 5",
 "style": {"anchor": "hop", "anchor_position": "right", "anchor_gap": 0.5}}
{"id": "tieu_de", "content": "Hình hộp chữ nhật", "style": {"edge": "UP"}}
```

compile thành:

```python
nhan_cao.next_to(hop, RIGHT, buff=0.5)
tieu_de.to_edge(UP)
```

Manim giải vị trí bằng bounding box thật lúc render — thứ model viết spec không nhìn
thấy. **Nhãn đặt bằng `next_to` không thể đè lên hình nó chú thích.** Không còn là
lỗi được normalizer bắt; là lỗi không tồn tại.

Giá: **~40 dòng** schema + compiler + validator. So với 10 normalizer đã viết.

> **Cảnh báo — đây là n=1 và do chính người muốn nó thành công viết ra.** Spec trên
> là tôi viết tay. Nó chứng minh **compiler** dựng được cảnh sạch; nó **không** chứng
> minh **pipeline** làm được. Khi đem ra đo thật (§0), tỉ lệ dùng được tụt từ 5/15
> xuống 1/15. Đúng cùng một kiểu fit cứng mà `AGENT-BRIEF.md` §4.1 cảnh báo — 5
> example đều do dự án tự viết — chỉ khác là lần này tôi mắc phải trong lúc đang đi
> chỉ ra nó ở người khác.

## 5. Khuyết tật lớn nhất còn lại

`visual-storyboard.schema.json`, mỗi beat có:

```jsonc
"visible_objects": ["box", "label_h"]     // KHAI BÁO: trên màn hình đang có gì
```

`scene-spec.schema.json`, mỗi scene có:

```jsonc
"objects": [...],      // MỆNH LỆNH: thêm cái gì
"actions":  [...]      //            làm gì với nó
```

**Stage Cinematographer tính ra `visible_objects` rồi stage Composer vứt đi.**

Rồi ba normalizer được viết để dựng lại, một cách tồi, đúng thông tin vừa bị vứt:

| Normalizer | Đang cố suy ra điều gì |
|---|---|
| `_normalize_scene_lifecycle` | object nào không còn cần → chèn `fade_out` |
| `_merge_identical_objects` | object nào thật ra là object cũ |
| `_deduplicate_scene_objects` | object nào đã khai báo rồi |

Ba lỗi thật đã trả giá, cả ba là cùng một khuyết tật:

- **24 object chồng nhau** — không có `fade_out` vì spec không có khái niệm "biến mất"
- **6 cái hộp trùng** — model không có cách nói "vẫn là cái hộp lúc nãy", chỉ có cách khai báo cái mới
- **Khung cuối trắng** — lifecycle fade sạch scene cuối, vì "cái gì phải còn lại" không được khai báo ở đâu cả

**Nếu scene khai báo tập object hiển thị, compiler tự suy ra create và fade.** Cả ba
lỗi biến mất cùng lúc, và ba normalizer bị xoá.

```jsonc
// thay vì kê create/fade bằng tay
"visible": ["hop", "nhan_cao", "nhan_day"]
// compiler so với scene trước: cái mới → Create, cái mất → FadeOut
```

Lỗi "quên fade_out" trở nên bất khả thi — không còn `fade_out` để mà quên.

## 6. Backlog suy ra bằng cách nhìn, không phải bằng cách chờ hỏng

Đây là điểm mạnh thật của góc nhìn mới: **không cần đợi render hỏng mới biết sửa gì.**
Soi từng normalizer, mỗi cái chỉ thẳng vào trường đã đẻ ra nó.

| Normalizer | Trường có lỗi | Đáng lẽ phải là |
|---|---|---|
| `_normalize_scene_lifecycle`<br>`_merge_identical_objects`<br>`_deduplicate_scene_objects` | `actions` mệnh lệnh | `visible` khai báo — compiler suy ra create/fade |
| `_normalize_derived_durations` | `duration_seconds` ở 3 tầng phải cộng khớp | bỏ tổng khỏi spec; compiler tự cộng |
| `_normalize_point_arrays` | `points` viết tay | primitive có tên; `points` chỉ còn là escape hatch |
| `_normalize_object_types` | `type` và `content` tách rời phản trực giác | suy `type` từ `content` |
| `_normalize_ids` | pattern snake_case bắt buộc | nhận chuỗi bất kỳ, slugify khi compile |
| `_cap_wait_actions` | model tự chọn thời lượng chờ | nhịp suy từ `visible` đổi bao nhiêu |
| `_normalize_known_geometry` | model tự tính hình học | tham số hình học có tên (đã bắt đầu ở `box3d`) |
| `_ensure_text_contrast` *(compiler)* | model tự chọn màu | vai trò (`title`/`label`/`formula`) → theme quyết màu |

Ba giả thuyết đáng thử nhất, theo thứ tự phỏng đoán — **thứ tự này chưa được đo**:

1. **`visible` thay `actions`** — xoá 3 normalizer, diệt 3 lớp bug đã trả giá
2. **Bỏ `duration_seconds` tổng** — xoá 1 normalizer, bỏ một phép tính model hay sai
3. **Màu và cỡ chữ theo vai trò** — xoá 1 normalizer, bỏ luôn `_ensure_text_contrast`

**Quy trình bắt buộc cho mỗi mục** (rút từ thất bại ở §0):

- **Chuyển hẳn, không nửa vời.** Nếu thêm `visible` mà vẫn giữ `actions`, model sẽ
  dùng lẫn lộn và kết quả tệ hơn cả hai. Bỏ hẳn trường cũ khỏi schema.
- **Đừng bắt model làm việc sắp xếp.** Ràng buộc thứ tự nào cũng phải do compiler
  giải, không phải do validator chặn.
- **Đo trước và sau, trên cùng 15 prompt.** Chi phí ~$0.30 và ~20 phút. Rẻ hơn nhiều
  so với một hướng đi sai được tài liệu hoá thành chân lý.

## 7. Cái này xoá đi những gì

*Dự kiến, chưa đo.* Góc nhìn này **trừ đi** chứ không cộng thêm. Sau khi đi hết:

- 10 normalizer → còn khoảng 2-3
- `_compile_fallback_layout` — hết lý do tồn tại khi bố cục là quan hệ
- `_compile_fit_to_frame` gọn hẳn — `to_edge` và `arrange` vốn đã ở trong khung
- Ý tưởng "normalizer chống va chạm" — **không cần viết**, `next_to` không đè được
- Spec ngắn hơn → ít output token → `scene_composing` nhanh hơn (đang là 43s, chặng đắt nhất)

Cái cuối đáng chú ý: **thu hẹp schema vừa sửa được chất lượng vừa giảm được latency.**
Không phải đánh đổi. Chúng cùng một nguyên nhân — model đang phải in ra những con số
đáng lẽ nó không cần in.

## 8. Cái này *không* giải quyết

Đừng nhét mọi thứ vào một cái búa:

- **Reviewer đòi thứ không dựng được** — vấn đề prompt, không phải schema *(T11)*
- **Repair sinh lại cả spec** — vấn đề định dạng đầu ra của một stage *(T10)*
- **Renderer không sandbox** — vấn đề hạ tầng, chưa ai động tới
- **Nội dung toán sai** — thuộc MathPlan. Schema chặt đến mấy cũng không biết
  `S_đáy = 4` thì đáy phải là 2×2; chính tôi vừa viết sai trong spec mẫu.

## 9. Quy tắc để lại

Khi ai đó — người hay agent — định thêm một trường vào SceneSpec:

1. **Model có thể điền sai trường này mà vẫn qua validate không?** Nếu có, thiết kế lại.
2. **Trường này bắt model tính toán gì không?** Nếu có, chuyển phép tính sang compiler.
3. **Trường này là dữ liệu suy ra được không?** Nếu có, đừng đưa vào spec.
4. **Có định viết normalizer kèm theo không?** Nếu có, **trường đó sai** — normalizer
   là dấu hiệu, không phải giải pháp.

Và ngược lại, khi định viết một normalizer mới: dừng lại, tìm trường đã đẻ ra nó, sửa
trường đó. Normalizer chỉ chính đáng cho lỗi *hình thức* mà ý định vẫn rõ ràng — như
`_normalize_action_types` quy `draw` về `create`. Không chính đáng cho lỗi *nội dung*
như toạ độ chồng nhau hay thời lượng lệch.

5. **Đã đo chưa?** Không có phép đo thì mọi thứ trên đây chỉ là giả thuyết hợp lý.
   §0 là ví dụ về một giả thuyết rất hợp lý làm kết quả tệ đi ba lần.

---

## 10. Nhật ký thí nghiệm

Ghi mọi lần đo, kể cả — nhất là — lần thất bại. Một nguyên tắc thiết kế không có
nhật ký sẽ biến thành tín điều trong vòng một tháng.

| Ngày | Thay đổi | Baseline | Kết quả | Kết luận |
|---|---|---|---|---|
| 2026-08-02 | *(không có — đo nguyên trạng)* | — | **5/15** dùng được | Mốc đầu tiên của dự án. 7/9 ca hỏng là bài toán toạ độ. |
| 2026-08-02 | Ép composer dùng `anchor`/`edge` qua system prompt | 5/15 | **1/15** | **Hoàn tác.** Adoption 34% → hai hệ toạ độ đánh nhau. Validator "anchor phải khai báo trước" đánh trượt 3 spec. |

**Chạy lại phép đo:**

```bash
.venv/bin/python scripts/measure_generality.py <ten-lan-chay>   # ~$0.30, ~10 phút
# rồi render tất cả và NHÌN — chấm bằng mắt, không có metric tự động nào thay được
cd data/probe/<ten-lan-chay> && for f in *.py; do
  .venv/bin/manim -ql -s --format=png -o "${f%.py}" "$f" GeneratedScene
done
```

Render tuần tự, đừng chạy song song — 14 tiến trình Manim cùng lúc sẽ timeout và
trông y hệt lỗi thật.

**Bộ prompt đo** (giữ nguyên để mọi lần đo so được với nhau):
`m1` tam giác + đường cao · `m2` đồ thị bậc hai · `m3` hình thang vs bình hành ·
`m4` Ta-lét · `m5` hình chóp tam giác đều · `p1` định luật Ohm · `p2` ném ngang ·
`p3` phản xạ ánh sáng · `p4` mặt phẳng nghiêng · `h1` nguyên tử carbon ·
`h2` trung hoà axit-bazơ · `h3` methane CH4 · `a1` tìm kiếm nhị phân ·
`a2` sơ đồ khối while · `a3` hệ trục Oxy + vector
