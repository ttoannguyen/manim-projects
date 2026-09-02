# Định hướng phát triển — học từ PAM

> Tài liệu định hướng. Không giao việc cụ thể (phiếu việc ở `docs/RENDER-QUALITY-TASKS.md`);
> nó nói **hướng đi và vì sao**, rút ra từ dự án PAM (agent creative của GreenSM,
> `D:\inter_vsf`) và đối chiếu với kiến trúc hiện tại của AI Manim Studio.

---

## 0. Một câu tóm tắt

PAM và AI Manim Studio **cùng một kiến trúc, khác chất liệu**: một JSON canonical là nguồn
sự thật → compile thành code → render → **review loop nhìn frame thật rồi sửa**. PAM chỉ
đang trưởng thành hơn một bậc. Nên phần lớn "giải pháp" không phải đổi kiến trúc, mà là đi
tiếp con đường PAM đã đi.

| Nguyên tắc | PAM | Manim (đã có) |
|---|---|---|
| Spec canonical → code sinh ra | `video-plan.json` → Remotion TSX | `SceneSpec` → `compiler/manim.py` |
| Review loop nhìn frame thật | "Never claim MP4 rendered when only preview exists" | `render_review_evidence` → `review_preview` |
| Core trung tính + hint theo domain | "ask only when it changes core message" | `_domain_hints()` + `PromptNeutralityTests` |
| Object sống xuyên scene | lock identity/props giữa shot | `_deduplicate_scene_objects` |

---

## 1. Đặt đúng mục tiêu: 3Blue1Brown, KHÔNG phải film PAM

PAM "không cần asset vẫn ra short-film" vì renderer của nó **là diffusion model** — đã chứa
sẵn texture/ánh sáng/khuôn mặt. Manim là renderer **vector/toán học tất định**; nó sẽ không
bao giờ ra ảnh photoreal, và không nên cố.

- ❌ Mục tiêu "film quảng cáo kiểu PAM" → Manim là sai công cụ.
- ✅ Mục tiêu **video giải thích toán/lý/hoá (kiểu 3Blue1Brown)** → Manim là đúng công cụ.

Kết quả hiện tại "chưa có visualization" **không phải sai công cụ, mà thiếu chất lượng**.
Khoảng cách tới 3B1B lấp được bằng ba thứ ở dưới: **A** (bớt việc cho LLM), **B** (critic
tất định), **kit** (thư viện dựng sẵn).

---

## 2. Hướng lõi: A + B (thay vì agent-hoá)

Bản năng "cho LLM nhiều tool hơn / biến thành agent" giải quyết sai nút thắt. Ca lỗi gốc
`box-overlap` hỏng vì **LLM tự viết points cho hình 3D**; thêm tool chỉ cho nó *thử lại cái
sai nhanh hơn*. Hai đòn bẩy đúng:

### A. Lấy hình học/motion ra khỏi tay LLM

LLM là **engine hình học tồi**. Càng nhiều toạ độ/keyframe do model viết, càng nhiều lỗi.
Manim đã làm đúng ở `zigzag`/`wave` (compiler tự tính lượng giác từ 2 anchor + params) và ở
`_projected_box_expression` / `_compile_projected_solid` (hộp/trụ/nón/chóp tính trong Python).

> **Nguyên tắc:** LLM chỉ nêu **ý định + tham số ngữ nghĩa** (`prism height=5 base_area=4`,
> `oscillate cycles=3`); compiler tính mọi toạ độ và keyframe. Đổi câu hỏi từ *"cho agent
> tool gì để giỏi hơn"* sang *"làm sao thu việc của LLM nhỏ đến mức không thể sai"*.

Điều này áp cho **cả motion**: motion cũng là "tham số, không phải keyframe". `MOTION_VOCABULARY`
+ `_compile_action` (distance, dx/dy, angle+pivot, oscillate) là đúng hướng — chỉ cần mở rộng.

### B. Critic tất định (không phải generator thông minh hơn)

Thứ khan hiếm là **phán xét "dùng được / phải sửa / vứt"**. Phần lớn defect của `box-overlap`
**đo được bằng hàm**, không cần LLM:

- diện tích chồng lấn giữa object > ngưỡng
- object tràn khung (fixture: `y=6` ngoài `[-4,4]`)
- peak object đồng thời (fixture: 24)
- thời lượng tĩnh (fixture: 23s/37s) — "object có thật sự chuyển động không"
- contrast chữ/nền

Một critic tất định: **nhanh, rẻ, tái lập, không cache** — bắt được lỗi mà unit test xanh vẫn
để lọt (đúng thứ `docs/SCHEMA-DESIGN.md` phải làm thủ công bằng mắt). Nó là "cái phanh" mà một
agent loop (đắt, biến thiên, no-sandbox) không cho.

**Nghịch lý đẹp:** khi A + B đủ mạnh, generator ít khi sai, và khi sai thì critic chỉ *chính
xác* patch cần áp — vòng lặp tự co còn ~1 bước, **gần như không cần agent.**

---

## 3. Visual kit chuẩn bị trước — đòn bẩy lớn nhất cho "visualization"

Dịch cấu trúc PAM (playbook + brand kit + ref) sang Manim. "Asset chuẩn bị trước" **không phải
kho PNG**, mà là một **bộ kit 4 tầng**:

| Tầng | Là gì | Tương đương PAM |
|---|---|---|
| **Components** | Hàm dựng `VGroup` tham-số-hoá, *đã đẹp sẵn* | layered production |
| **Motion presets** | Animation đặt tên tái dùng | springs/eased curves |
| **Theme kit** | palette, font XanhDisplay, spacing, contrast — một chỗ | `src/theme.ts` |
| **Static assets (ít)** | SVG/icon/logo import qua `SVGMobject`/`ImageMobject` | brand assets |

**Vì sao mạnh:** chất lượng hình ảnh chuyển từ **LLM** (dở thẩm mỹ) sang **component do người
thiết kế** (đẹp sẵn). Sửa một component → **toàn bộ video đẹp lên**.

**Agent dùng kit thế nào:** không viết geometry thô nữa; **ghép component + motion preset có
tên** (một DSL cao hơn). Đây là *"Add primitives, not domains"* của CLAUDE.md nâng lên một bậc:
*"Add composed components, not raw geometry"*. Nó thu surface lỗi LLM xuống gần 0 (đúng **A**),
và bật được **retrieval**: thư viện component là kho "khối đã chạy được" để truy hồi thay vì
author from scratch.

### Catalog hạt giống (bắt đầu nhỏ)

- **Components v0 (~8, phủ ~80%):** `title_card` · `bullet_steps` · `number_line` ·
  `coordinate_plane` · `formula_reveal` · `callout` · `compare_two` · `labeled_shape`.
- **Motion presets v0:** `write_on` · `fade_cascade` · `emphasize` · `count_up` ·
  `slide_transition` · `draw_then_label`.
- **Theme:** palette + XanhDisplay + cỡ chữ mặc định + contrast rule (gộp phần correction
  đang rải trong compiler).

**Cảnh báo:** đừng nhồi cả thư viện vào prompt — LLM sẽ dùng sai. Mitigate bằng **retrieval**
(chỉ chèn component liên quan) và giữ component **trực giao, ghép được**.

---

## 4. Orchestrator: giữ là một hàm tất định, KHÔNG framework, KHÔNG để LLM điều phối

Bạn **đã có** orchestrator: `build_generation_result` / `generate_draft` trong `web/app.py`.
Trong hướng A+B, trí tuệ nằm ở **compiler** (hình) và **critic** (đo), không ở orchestrator.
Việc của nó chỉ là cơ khí:

```
generate → compile → CRITIC (đo) → [patch nếu fail, cap N lượt] → render → publish
```

Node *mới* duy nhất so với hôm nay là **critic**. Không thêm LangGraph/framework cho một luồng
tuyến tính. Một orchestrator câm, tất định là **ưu điểm** — test được, tái lập được.

Phân biệt: nếu chọn "agent + tools", LLM *trở thành* orchestrator. Trộn LLM-điều-phối +
critic-tất-định là mâu thuẫn. A+B thì orchestration ở lại trong code.

---

## 5. Chuyện chi phí: Manim đã ở phía miễn phí

- **Remotion**: miễn phí cho cá nhân/công ty nhỏ, **công ty lớn phải mua Company License**.
- **Manim: MIT — miễn phí hoàn toàn, kể cả thương mại.**

Manim *chính là* thứ Remotion làm cho PAM ("timeline khai báo → mp4"), native cho toán và free.
Không cần đi tìm engine motion khác; hướng đi là **mở rộng `MOTION_VOCABULARY` tham-số-hoá**.

---

## 6. Thứ tự đề xuất

```
Bây giờ  → T8–T9 (3D primitives + object lifecycle). Lấy Theme kit làm nền cho T9.
Song song→ Critic tất định (B) — thể chế hoá thí nghiệm chấm-bằng-mắt của SCHEMA-DESIGN.md.
Kế       → Visual kit v0 (§3): 8 component + 6 motion preset, mỗi cái duyệt bằng mắt một lần.
Kế       → T10–T11 patch-based repair — critic chỉ ra patch, orchestrator áp (đã có
           scene-spec-patch.schema.json).
Trung hạn→ Retrieval: examples/ + spec đã-duyệt thành corpus để agent *sửa* thay vì *viết*.
           Đa định dạng đầu ra (16:9 / 9:16) từ một spec.
Khi ổn   → Cân nhắc "skill hoá" pipeline (đóng gói SKILL.md kiểu PAM) — làm SAU khi kit +
           critic ổn định, đừng đóng gói một quy trình còn đang đổi.
```

## 7. Một bài học PAM đáng giữ

**Thà fail sạch còn hơn giao hàng hỏng.** PAM từ chối bịa chữ Lào / bịa offer. Manim đã có
"never claim rendered"; nên mở rộng để **reviewer/critic nói thẳng khi compiler không dựng
được** thay vì giao frame 24 object chồng nhau (đúng nguyên nhân #4 của ca lỗi gốc, T11).
