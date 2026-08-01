# Intake Plugin — Work order cho coding agent

> Phiếu giao việc. Mỗi mục T0–T7 là **một phiên agent độc lập**: đủ bối cảnh để làm
> mà không cần đọc lại toàn repo, đủ ràng buộc để không lan ra ngoài phạm vi.
>
> - **Thiết kế** (cái gì, vì sao): `docs/INTAKE-PLUGIN.md`
> - **Bối cảnh repo** (bất biến, cạm bẫy): `docs/AGENT-BRIEF.md` + `CLAUDE.md`
> - **Phiếu giao việc** (làm gì, tới đâu là xong): file này

---

## Cách dùng

**Một agent làm đúng một task.** Đừng giao T1+T2 cùng lúc — mỗi task có một điều
kiện nghiệm thu riêng, gộp lại thì mất điểm dừng an toàn để rollback.

Prompt mở đầu, dán nguyên văn, chỉ đổi mã task:

```
Đọc theo thứ tự: CLAUDE.md, docs/AGENT-BRIEF.md, docs/INTAKE-TASKS.md.
Thực hiện đúng task T1 trong docs/INTAKE-TASKS.md, không làm gì thêm.
Đặc tả chi tiết ở docs/INTAKE-PLUGIN.md, mục được ghi trong task.

Trước khi sửa file đầu tiên, tóm tắt lại cho tôi: phạm vi bạn hiểu, danh sách
file bạn sẽ sửa, và lệnh nghiệm thu bạn sẽ chạy. Chờ tôi xác nhận.

Khi xong, chạy lệnh nghiệm thu và dán output thật vào báo cáo. Nếu đỏ thì nói
rõ đỏ ở đâu, không tự nới điều kiện nghiệm thu.
```

Xong task nào thì tick vào checkbox ở tiêu đề task đó — file này là chỗ ghi tiến độ
giữa các phiên.

---

## Luật chung — áp dụng cho mọi task

1. **Chỉ sửa file trong mục "Được sửa".** File nằm trong "Cấm đụng" thì không sửa,
   không format lại, không thêm import. Cần sửa một file bị cấm nghĩa là task đã
   được đặc tả sai → **dừng và báo cáo**, đừng tự quyết.
2. **Không mở rộng phạm vi.** Thấy bug nằm ngoài task thì ghi vào báo cáo, không sửa.
3. **Không gọi API LLM thật** trừ khi task nói rõ. Test fake provider (xem
   `tests/unit/test_llm_providers.py` để lấy mẫu).
4. **Test phải chạy không cần cài Manim.** Renderer và provider đều được fake.
5. **Không sửa test cũ** trừ khi task cho phép tường minh. Test cũ là lưới an toàn;
   sửa test để nó xanh là cách nhanh nhất phá dự án.
6. **Bốn bất biến kiến trúc ở `docs/AGENT-BRIEF.md` §1 cao hơn mọi task ở đây.**
   Task nào có vẻ đòi phá một bất biến thì task đó sai → dừng và báo cáo.
7. **Báo cáo trung thực.** Test đỏ thì nói kèm output. Làm được 3/4 phần thì nói rõ
   phần nào chưa và vì sao. Không tuyên bố "đã xong" khi mới xong một nửa.
8. Docstring và định danh **tiếng Anh**; chuỗi hiển thị cho người dùng, thông báo lỗi
   và toàn bộ `docs/` **tiếng Việt**.

### Baseline hiện tại — mọi task phải giữ hoặc tăng

```bash
.venv/bin/python -m unittest discover -s tests     # Ran 93 tests — OK
cd frontend && npm run typecheck                    # sạch
```

Không task nào được làm giảm con số 93.

### Sơ đồ phụ thuộc

```
T0 ──▶ T1 ──▶ T2 ──▶ T3 ──▶ T4 ──▶ T5
                            └──▶ T6
T7 độc lập, làm được bất cứ lúc nào sau T0
```

Mốc dừng an toàn: **sau T1** repo đã tốt hơn hiện tại mà chưa có tính năng mới.
**Sau T3** package `intake/` đã nhúng sang hệ thống khác được, kể cả khi T4–T6 chưa làm.

---

## [x] T0 — Commit baseline

**Vì sao trước tiên:** `git log` hiện báo *"does not have any commits yet"* — toàn bộ
mã đang untracked. Không có baseline thì không có rollback, và mọi task sau đều là
thao tác một chiều.

**Được sửa:** `.gitignore`
**Cấm đụng:** mọi file source.

**Việc:**
1. Kiểm tra `.gitignore` đã loại `data/`, `.venv/`, `frontend/node_modules/`,
   `__pycache__/`, `*.egg-info/`, `.codegraph/`.
2. `git add -A && git commit` toàn bộ trạng thái hiện tại làm commit đầu tiên.
3. Tạo branch làm việc, **không commit thẳng lên `master`**.

**Nghiệm thu:**
```bash
git log --oneline | head -3        # có ít nhất 1 commit
git status --porcelain             # rỗng
du -sh .git                        # < 20MB (nếu lớn hơn: node_modules/data đã lọt vào)
```

**Xong khi:** working tree sạch, `data/` và `node_modules/` không nằm trong index.

---

## [x] T1 — `llm/stages.py`: stage thành dữ liệu

**Đặc tả:** `docs/INTAKE-PLUGIN.md` §2 (toàn bộ).

**Mục tiêu:** gỡ 5 stage đang được implement lặp trong 3 provider class thành các
`Stage` dataclass. Refactor **thuần cơ học, không đổi hành vi**.

**Đọc trước:** `src/ai_manim_studio/llm/providers.py` (toàn bộ),
`tests/unit/test_llm_providers.py` (để biết bề mặt nào đang được canh).

**Được sửa:**
- `src/ai_manim_studio/llm/stages.py` (mới)
- `src/ai_manim_studio/llm/prompts.py` (mới)
- `src/ai_manim_studio/llm/providers.py`
- `src/ai_manim_studio/llm/__init__.py`

**Cấm đụng:** `tests/**` (một dòng cũng không), `web/`, `compiler/`, `domain/`,
`pipeline.py`, `frontend/`.

**Việc:**
1. `stages.py`: `StageContext`, `Stage` (chép nguyên chữ ký ở §2.2).
2. `prompts.py`: chuyển toàn bộ hằng `_*_SYSTEM_PROMPT` sang, giữ **nguyên văn từng
   ký tự**. Đổi một dấu phẩy là đổi hành vi model.
3. Định nghĩa 5 stage: `MATH_PLAN`, `VISUAL_STORYBOARD`, `SCENE_SPEC`,
   `PREVIEW_REVIEW`, `SCENE_SPEC_REPAIR`. `SCENE_SPEC` giữ
   `strict_attempts=(False, False, True)`; các stage khác `(True,)`.
4. Mọi hàm `_normalize_*` hiện gọi rải rác trong `create_scene_spec` gom vào
   `SCENE_SPEC.postprocess`. Giữ đúng thứ tự gọi hiện tại.
5. `run_stage` cho cả 3 provider (§2.3).
6. `LegacyStageMethods` mixin (§2.4), cả 3 provider kế thừa.

**Bẫy đã biết:**
- Thứ tự normalizer trong `create_scene_spec` không tùy tiện —
  `_normalize_object_types` phải chạy trước `_normalize_ids`. Giữ nguyên thứ tự.
- `_normalize_ids` phải đổi cả `target_ids` qua cùng mapping (AGENT-BRIEF §3.3).
- `GeminiProvider` không có strict → luôn `(False,)`, và schema qua `_gemini_schema`.
- `event_callback` hiện chỉ có ở `OpenAICompatibleProvider`. `run_stage` gọi
  `self._emit(...)` — `_emit` phải no-op an toàn khi provider không có callback.
- `_load_artifact_schema` dùng `parents[3]`. **Đừng chép số này lần nữa** — tách
  `project_root()` dùng chung (`INTAKE-PLUGIN.md` §2.3, ghi chú).

**Nghiệm thu — điều kiện khắt khe nhất trong toàn bộ work order:**
```bash
git diff --stat -- tests/          # PHẢI rỗng: không sửa một dòng test nào
.venv/bin/python -m unittest discover -s tests    # Ran 93 tests — OK
wc -l src/ai_manim_studio/llm/providers.py        # < 800 (từ 1649)
```

**Xong khi:** 93/93 xanh mà `git diff -- tests/` rỗng. Nếu phải sửa test để xanh →
refactor sai, hoàn tác và làm lại.

**Rollback:** `git checkout -- src/ai_manim_studio/llm/`

---

## [x] T2 — Stage Creative Brief

**Đặc tả:** `docs/INTAKE-PLUGIN.md` §3 (toàn bộ), §4.3–4.4.

**Phụ thuộc:** T1 xong.

**Được sửa:**
- `schemas/creative-brief.schema.json` (mới)
- `src/ai_manim_studio/llm/stages.py`, `prompts.py`
- `src/ai_manim_studio/intake/defaults.py` (mới), `intake/brief.py` (mới),
  `intake/__init__.py` (mới)
- `tests/unit/test_creative_brief.py` (mới)

**Cấm đụng:** `web/`, `compiler/`, `domain/`, `pipeline.py`, `frontend/`,
mọi file test cũ.

**Việc:**
1. Schema — chép §3.1, giữ nguyên `additionalProperties: false` mọi cấp.
2. `CREATIVE_BRIEF_SYSTEM_PROMPT` — chép §3.2 nguyên văn.
3. `normalize_brief` (§4.3) trong `intake/brief.py`.
4. `passthrough_brief`, `triage_brief`, `_neutral_concept` (§4.4) trong
   `intake/defaults.py`.
5. Đăng ký `CREATIVE_BRIEF` stage (§3.3), `fallback=passthrough_brief`.
6. `DemoProvider` trả một brief tĩnh có đúng 1 câu hỏi 2 lựa chọn — để UI ở T5 dev
   được mà không cần API key.

**Bẫy đã biết — đọc kỹ, đây là chỗ tốn nhiều thời gian nhất nếu đoán mò:**
- **Mảng optional phải dùng `anyOf`, không dùng `{"type":["array","null"]}`.** OpenAI
  trả `HTTP 400 Invalid schema for response_format` **không nêu tên property nào**,
  trong khi `Draft202012Validator.check_schema` vẫn báo hợp lệ. Xem `_make_nullable`
  và `test_nullable_arrays_use_anyof_not_a_type_union`. Nếu gặp 400 thì **bisect
  thẳng vào endpoint thật** — request bị từ chối ở khâu validate schema nên **không
  tốn token**.
- Giữ system prompt **topic-neutral**. `PromptNeutralityTests` đang canh. Không nhắc
  Pythagoras, tam giác, hay bất kỳ chủ đề nào trong prompt intake.

**Nghiệm thu:**
```bash
.venv/bin/python -m unittest discover -s tests     # ≥ 93 + test mới, OK
.venv/bin/python -c "
from ai_manim_studio.llm.providers import _strict_response_schema
from ai_manim_studio.llm.stages import CREATIVE_BRIEF, load_stage_schema
from jsonschema import Draft202012Validator
s = _strict_response_schema(load_stage_schema(CREATIVE_BRIEF))
Draft202012Validator.check_schema(s); print('schema ok')"
```

Test bắt buộc trong `test_creative_brief.py`:

| Test | Kiểm |
|---|---|
| `test_strict_schema_is_valid` | qua `check_schema` sau `_strict_response_schema` |
| `test_no_bare_array_null_union` | không có `{"type":["array","null"]}` ở bất kỳ đâu |
| `test_default_option_always_exists` | `normalize_brief` sửa default trỏ sai |
| `test_duplicate_ids_are_dropped` | trùng id câu hỏi/option |
| `test_paraphrased_implication_drops_question` | `_has_real_implications` |
| `test_empty_concepts_gets_neutral_concept` | concepts rỗng |
| `test_unknown_verdict_becomes_ambiguous` | verdict lạ |
| `test_passthrough_brief_is_schema_valid` | fallback hợp lệ theo schema |
| `test_brief_prompt_is_topic_neutral` | không chứa tên chủ đề cụ thể |

**Xong khi:** toàn bộ bảng trên xanh, 93 test cũ vẫn xanh.

**Gọi API thật:** cho phép **tối đa 3 lần**, chỉ để xác nhận schema không bị 400.
Nói trước khi chạy.

---

## [x] T3 — Package `intake/`: chống đầu-vào-sai

**Đặc tả:** `docs/INTAKE-PLUGIN.md` §4 (toàn bộ), §8.1.

**Phụ thuộc:** T2 xong.

**Mục tiêu:** `run_intake()` **không bao giờ raise**, với bất kỳ đầu vào nào.

**Được sửa:**
- `src/ai_manim_studio/intake/triage.py`, `resolve.py` (mới)
- `src/ai_manim_studio/intake/__init__.py`
- `tests/unit/test_intake.py` (mới)

**Cấm đụng:** `web/`, `frontend/`, `compiler/`, `domain/` (chỉ được **đọc**
`detect_shape_in_text`), `llm/providers.py`.

**Việc:** `sanitize` + `triage` (§4.2), `run_intake` (§4.5), `resolve_brief` +
`brief_context` (§4.7 và §6.3).

**Bẫy đã biết — ba cạm bẫy này đã được tránh sẵn trong đặc tả, đừng "tối ưu" mất:**

| Đừng làm | Vì sao |
|---|---|
| Loại prompt ngắn | `"vẽ hình tròn"` = 12 ký tự, hoàn toàn hợp lệ → `detect_shape_in_text` cứu **trước** mọi kiểm tra độ dài |
| Đếm tỉ lệ nguyên âm để dò rác | Tiếng Việt có dấu; `∫ f(x)dx` không có nguyên âm nào |
| Trả 4xx khi prompt quá dài | Dán nguyên một đề bài là hành vi bình thường → `sanitize` **cắt**, không từ chối |

`except Exception` trần trong `run_intake` là **cố ý và bắt buộc** (§4.5) — kèm
`logger.exception` nên không nuốt thông tin debug. Đừng thay bằng except hẹp.

**Nghiệm thu — 17 case ở `INTAKE-PLUGIN.md` §4.6, một test mỗi dòng:**

```python
# tests/unit/test_intake.py — tên test bắt buộc
test_empty_prompt_returns_ambiguous_brief                 # §4.6 #1
test_whitespace_only_prompt_does_not_crash                # #2
test_single_char_prompt_spends_no_token                   # #3  ← khẳng định provider KHÔNG được gọi
test_repeated_char_prompt_is_gibberish                    # #4
test_short_shape_prompt_passes_triage                     # #5  ← "vẽ hình tròn"
test_oversized_prompt_is_truncated_not_rejected           # #6  ← 50 000 ký tự
test_control_characters_are_stripped                      # #7
test_off_topic_prompt_yields_off_topic_verdict            # #8  ← fake provider
test_out_of_scope_prompt_suggests_alternative             # #9
test_injection_attempt_is_off_topic                       # #10
test_contradictory_prompt_produces_a_question             # #11
test_foreign_language_prompt_returns_vietnamese_brief     # #12
test_emoji_only_prompt_is_too_short                       # #13
test_empty_questions_is_valid                             # #14
test_invalid_default_option_is_repaired                   # #15
test_provider_timeout_falls_back                          # #16
test_provider_rate_limit_falls_back                       # #17

# resolve_brief — không bao giờ raise
test_unknown_option_id_falls_back_to_default
test_answers_not_a_dict_is_ignored
test_missing_answer_uses_default
test_single_kind_takes_only_first_pick
test_unknown_concept_id_uses_first_concept

# ranh giới port (§8.1)
test_intake_package_has_no_web_dependency                 # quét AST, cấm fastapi/starlette/sqlite3/pydantic
```

```bash
.venv/bin/python -m unittest tests.unit.test_intake -v    # 22/22 OK
.venv/bin/python -m unittest discover -s tests            # 93 cũ vẫn xanh
```

**Xong khi:** 22/22 xanh. Đặc biệt `test_single_char_prompt_spends_no_token` —
assert rằng provider **không được gọi** khi triage đã bắt được; đây là điều kiện
khiến người dùng gõ nhầm không làm bạn mất tiền API.

**Gọi API thật:** **không**. Toàn bộ task này dùng fake provider.

---

## [x] T4 — `drafts.py` + endpoints

**Đặc tả:** `docs/INTAKE-PLUGIN.md` §5, §6.1–6.3.

**Phụ thuộc:** T3 xong.

**Được sửa:**
- `src/ai_manim_studio/drafts.py` (mới)
- `src/ai_manim_studio/web/app.py`
- `tests/unit/test_drafts.py` (mới)

**Cấm đụng:** `jobs.py` (**tuyệt đối** — lý do ở §5.1: `fail_incomplete_jobs` đúng
cho job, sai cho phiên hội thoại đang chờ người dùng), `intake/`, `llm/`,
`compiler/`, `frontend/`.

**Việc:** bảng `drafts` (§5.1), máy trạng thái với `_ALLOWED` tường minh (§5.2),
dọn draft treo > 7 ngày lúc startup (§5.3), 3 endpoint (§6.1–6.3).

**Thay đổi duy nhất ở pipeline cũ:**
```python
async def build_generation_result(payload, report, *, resolved_brief=None):
```
`brief_context(None)` trả chuỗi rỗng → **đường đi cũ không đổi một byte**. Đây vừa là
lưới an toàn vừa là cách rollback không cần revert code.

**Bẫy đã biết:**
- `GenerateRequest.prompt` hiện có `max_length=4000` → **bỏ ràng buộc này**, để
  `sanitize()` cắt ở tầng ứng dụng. Pydantic trả 422 lạnh lùng là đúng thứ §4 cấm.
- `POST /answers` phải **idempotent** — ghi đè, không append. Người dùng bấm hai lần
  hoặc mạng retry đều cho cùng kết quả.
- 409 là mã lỗi duy nhất được phép trong toàn bộ tính năng này, và chỉ cho chuyển
  trạng thái sai. Prompt xấu **không bao giờ** sinh 4xx.

**Nghiệm thu:**
```bash
.venv/bin/python -m unittest discover -s tests     # 93 cũ + T3 + T4, tất cả OK
git diff --stat -- src/ai_manim_studio/jobs.py     # PHẢI rỗng
```

Test bắt buộc:

| Test | Kiểm |
|---|---|
| `test_create_draft_returns_201_for_garbage_prompt` | prompt rác vẫn 201, không 4xx |
| `test_create_draft_returns_201_for_empty_prompt` | ← quan trọng nhất |
| `test_answers_is_idempotent` | gọi 2 lần, cùng kết quả |
| `test_answers_on_generating_draft_returns_409` | mã lỗi duy nhất được phép |
| `test_generate_without_brief_matches_legacy_result` | `resolved_brief=None` ⇒ hành vi cũ |
| `test_stale_intake_drafts_are_cleaned_on_startup` | §5.3 |

**Xong khi:** `test_generate_without_brief_matches_legacy_result` xanh — chứng minh
đường cũ không đổi.

---

## [x] T5 — Frontend 3 bước

**Đặc tả:** `docs/INTAKE-PLUGIN.md` §7 (toàn bộ).

**Phụ thuộc:** T4 xong.

**Được sửa:** `frontend/src/types.ts`, `api.ts`, `pages/StudioPage.tsx`,
`components/BriefPanel.tsx` (mới)
**Cấm đụng:** toàn bộ `src/ai_manim_studio/`, `pages/AdminPage.tsx`.

**Việc:** kiểu TS (§7.3 — `brief` và `resolved_brief` **phải nullable ở mọi chỗ**, vì
đường fallback có thật), `BriefPanel`, luồng 3 bước, 7 quy tắc UI ở §7.2.

**Bẫy đã biết:**
- `verdict != "ok"` **không phải màn hình lỗi** (§7.2 quy tắc 3). Không màu đỏ, không
  icon cảnh báo. Người dùng gõ lạc đề không phải lỗi của họ.
- `questions: []` ⇒ **bỏ qua bước 2 hoàn toàn**, tự sang bước 3.
- `ignored_answers` là dòng chữ nhỏ, không phải toast lỗi.
- `JobProgress` và `stageLabels` hiện có: **dùng lại nguyên**, đừng viết lại.

**Nghiệm thu:**
```bash
cd frontend && npm run typecheck     # sạch — đây là check duy nhất của frontend
cd frontend && npm run build         # build được
```

Kiểm tay với DemoProvider (không cần API key), chụp màn hình cả 3 bước:
1. prompt bình thường → có câu hỏi → chọn → dựng
2. prompt rỗng → hiện gợi ý thân thiện, **không phải lỗi đỏ**
3. bấm "Bỏ qua & dùng mặc định" ngay từ bước 2 → chạy thẳng tới render

**Xong khi:** typecheck sạch **và** đã chạy thật, đã nhìn cả 3 luồng trên.

---

## [x] T6 — Revise loop

**Đặc tả:** `docs/INTAKE-PLUGIN.md` §6.4.

**Phụ thuộc:** T4 xong (không cần T5).

**Được sửa:** `llm/stages.py`, `prompts.py`, `web/app.py`, `drafts.py`,
`tests/unit/test_revise.py` (mới)
**Cấm đụng:** `intake/`, `compiler/`, `domain/`, `jobs.py`, `pipeline.py`.

**Việc:** stage `SCENE_SPEC_REVISE` (biến thể của `SCENE_SPEC_REPAIR`, thay `review`
bằng `instruction`), endpoint `POST /api/drafts/{id}/revise`. Dùng lại
`scene_spec_json` đã lưu, **bỏ qua `math_plan` và `storyboard`**.

**Bẫy đã biết:**
- `instruction` phải qua `sanitize()` và phải bọc delimiter như §3.3. Đây là kênh
  người-dùng-nhập thứ hai, đừng quên nó.
- Spec sửa ra không validate được ⇒ **giữ nguyên spec cũ**, báo người dùng, không ném
  lỗi, không tạo revision mới.
- Revision là bất biến (AGENT-BRIEF §1.4): mỗi lần revise tạo revision id mới.

**Nghiệm thu:**
```bash
.venv/bin/python -m unittest tests.unit.test_revise -v
.venv/bin/python -m unittest discover -s tests
```

| Test | Kiểm |
|---|---|
| `test_revise_calls_exactly_one_llm_stage` | fake provider đếm call = 1 |
| `test_revise_reuses_stored_scene_spec` | không gọi lại math_plan/storyboard |
| `test_invalid_revision_keeps_previous_spec` | spec hỏng ⇒ giữ bản cũ, không raise |
| `test_revise_creates_new_revision_id` | bất biến revision |

**Xong khi:** `test_revise_calls_exactly_one_llm_stage` xanh — đó là toàn bộ lý do
tồn tại của task này (chi phí ~1/3 so với chạy lại từ đầu).

---

## [x] T7 — Đóng gói: bỏ `parents[3]`

**Đặc tả:** `docs/INTAKE-PLUGIN.md` §8.3.

**Phụ thuộc:** T0. Độc lập với T1–T6, làm được bất cứ lúc nào.

**Vì sao:** `_load_artifact_schema` resolve theo `Path(__file__).parents[3]` (repo
root), nên **package đã cài chỉ chạy được từ source checkout**. Cả `schemas/` lẫn
`examples/` đều dính — `DemoProvider` đọc `examples/pythagoras.scene-spec.json`.
Đây là việc **phải làm trước khi nhúng vào hệ thống khác**, không phải sau.

**Được sửa:** `pyproject.toml`, `llm/providers.py`, `llm/stages.py`,
`domain/scene_spec.py`, `web/app.py`, `tests/unit/test_packaging.py` (mới)
**Cấm đụng:** `compiler/`, `frontend/`, `intake/`.

**Việc:** chuyển `schemas/` và `examples/` thành package data, đọc bằng
`importlib.resources.files()`. Xoá mọi `parents[3]` còn lại.

**Nghiệm thu — phải chạy từ ngoài checkout, đây là điểm mấu chốt:**
```bash
grep -rn "parents\[3\]" src/            # rỗng
.venv/bin/python -m unittest discover -s tests

python -m venv /tmp/probe && /tmp/probe/bin/pip install -q .
cd /tmp && /tmp/probe/bin/python -c "
from ai_manim_studio.domain.scene_spec import load_schema
print('schema ok', len(load_schema()['properties']))"
```

**Xong khi:** lệnh cuối chạy được từ `/tmp`, tức là ngoài repo.

---

## Mẫu báo cáo — dùng cho mọi task

```markdown
## T{n} — {tên}

**Trạng thái:** xong | xong một phần | bị chặn

**File đã sửa:**
- path — mô tả một dòng

**Nghiệm thu:**
$ {lệnh}
{output THẬT, dán nguyên, không tóm tắt}

**Ngoài phạm vi đã phát hiện:** (không sửa, chỉ ghi lại)
- …

**Bất biến bị đụng:** không | có → {cái nào, vì sao dừng}
```

Nếu một task bị chặn: **dừng, báo cáo, không tự nới phạm vi.** Task bị chặn nghĩa là
đặc tả sai — sửa đặc tả rẻ hơn nhiều so với sửa code đã đi sai hướng.
