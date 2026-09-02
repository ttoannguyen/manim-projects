# AGENTS.md

Entry point for coding agents (Codex, Cursor, Jules, …). Claude Code reads `CLAUDE.md`
instead; the two are kept consistent, and this file says where the canonical detail lives
rather than restating it.

**What this project is.** A user types one sentence in Vietnamese; the system returns a
Manim video (MP4) plus a preview PNG and the generated Python, in under three minutes,
without the user writing any code.

---

## Read these, in this order

| File | Canonical for |
|---|---|
| `AGENTS.md` (this file) | setup, verification, the short list of hard rules |
| `docs/SCHEMA-DESIGN.md` | **how to think about any SceneSpec change.** Read before touching the schema |
| `docs/AGENT-BRIEF.md` | architecture invariants, pitfalls already paid for, measured numbers |
| `CLAUDE.md` | layer-by-layer map of the code as it exists today |
| `docs/RENDER-QUALITY-TASKS.md` | **the active work order** (T8–T12) |
| `docs/INTAKE-PLUGIN.md` | design spec for the Intake feature (T0–T7, shipped) |

Do not start editing before reading `docs/AGENT-BRIEF.md` §1 and §3. Section 3 is a list
of bugs that cost real debugging time; rediscovering them is pure waste.

---

## Setup

A fresh clone has no `.venv`, no `node_modules`, no `data/` — all are gitignored.

```bash
python -m venv .venv
.venv/bin/pip install -e .
```

Runtime dependencies are `cryptography`, `fastapi`, `httpx`, `jsonschema`, `uvicorn` —
small and wheel-installable on common platforms. `cryptography` ships native code, so an
offline sandbox without a matching wheel will need one pre-seeded; the other four are pure
Python.

**Manim is optional and you almost certainly do not need it.** It lives behind the
`render` extra and pulls in ffmpeg, cairo and LaTeX. **The entire test suite runs without
it** — renderers and LLM providers are faked. Install it only if a task explicitly says to
render and look at an image.

```bash
.venv/bin/pip install -e ".[render]"    # only when a task demands a real render
```

Frontend (only when touching `frontend/`):

```bash
cd frontend && npm install
```

---

## Verification

These are the only checks that count. Run them before reporting anything done.

```bash
.venv/bin/python -m unittest discover -s tests     # must end in OK
cd frontend && npm run typecheck                    # the only frontend check
```

Run one module or one test while iterating:

```bash
.venv/bin/python -m unittest tests.unit.test_pipeline -v
.venv/bin/python -m unittest tests.unit.test_pipeline.PipelineTests.test_build_creates_canonical_revision_artifacts
```

**Record the test count before you touch anything, and never let it drop.** Do not trust a
number written in a document — the suite grows, and a hard-coded figure goes stale within
days. New behaviour needs a new test, and that test must still run without Manim installed.

---

## Hard rules

1. **The LLM never writes Python.** It emits a `SceneSpec` (JSON, schema-validated);
   `compiler/manim.py` turns that into Manim source deterministically. This is the central
   architectural choice — the three most common failure modes of LLM-written Manim
   (calling functions that don't exist, wrong signatures, undefined names) are *impossible*
   here. Never trade it for short-term convenience.
2. **SceneSpec is the source of truth; `source.py` is an artifact.** Never hand-edit
   generated code. Change the SceneSpec or change the compiler.
3. **Add primitives, not domains.** A spring, a sawtooth and a lightning bolt are one
   `zigzag`; a benzene ring is `regular_polygon`. Domain words belong in `_SHAPE_ALIASES`
   mapping onto an existing primitive — never a new branch in `_compile_shape`.
4. **Revisions are immutable.** `pipeline.prepare` calls `mkdir()` without `exist_ok`;
   reusing an id is an error.

If a task appears to require breaking one of these, **the task is wrong — stop and report**
instead of deciding on your own.

## Working rules

- **Stay in scope.** The active work order assigns each task an explicit list of files you
  may edit and files you must not touch. Found a bug outside your task? Write it in the
  report; do not fix it.
- **Do not modify existing tests** to make them pass. They are the safety net.
- **Do not call real LLM APIs** unless a task says so explicitly — it spends the user's
  money. Fake the provider; see `tests/unit/test_llm_providers.py` for the pattern.
- **Measure, don't guess.** The two most expensive misdiagnoses in this project both came
  from reasoning about which keyword looked suspicious instead of bisecting against the
  live endpoint. A schema-rejected request costs zero tokens.
- **Report honestly.** Red tests: say so, with the output. Did three of four parts: say
  which one is missing and why. Never claim done at half done.
- **Anything touching geometry or layout must be verified by rendering and *looking at the
  image*.** Two real bugs shipped as "valid spec, valid Python, successful render, wrong
  picture" and no unit test caught either. See `docs/AGENT-BRIEF.md` §3.4.

## Language convention

Docstrings, identifiers, commit messages: **English**.
User-facing strings, error messages, everything in `docs/`: **Vietnamese**.

This is not negotiable — the product's users are Vietnamese teachers. A helpful English
error message is a bug.

---

## Gotchas that bite in the first hour

**Schemas and examples exist in two places, and the two are used by different things.**
Runtime loads `src/ai_manim_studio/schemas/` and `src/ai_manim_studio/examples/`. But
`ExampleCoverageTests` (`tests/unit/test_scene_spec.py:92`) scans the **root** `examples/`.
So editing only the root copy changes no behaviour and looks like a caching bug, while
adding an example only under `src/` means nothing ever validates it. Until the duplication
is resolved, **write to both**. Leftover from the packaging migration (T7).

**An optional array must use `anyOf`, never `{"type": ["array", "null"]}`.** OpenAI rejects
the type union for arrays with a bare `HTTP 400 Invalid schema for response_format` naming
no property at all, while `Draft202012Validator.check_schema` says the document is fine —
so the error tells you nothing. Scalars and objects may keep the compact union. Guarded by
`StrictResponseSchemaTests.test_nullable_arrays_use_anyof_not_a_type_union`.

**Strict Structured Outputs is ~5× slower.** Strict mode requires every optional property
to be present, so the model spends most of its output writing `null`. Measured on
`gpt-4.1-mini`, same context: strict 30.4s / 1020 output tokens vs non-strict 6.2s / 533.
Hence `SCENE_SPEC` uses `strict_attempts=(False, False, True)` — two fast attempts first,
strict as the guaranteed-shape fallback.

**Non-strict failures are systematic — normalize them, don't re-prompt.** Every observed
malformation has a deterministic fixer in `llm/legacy_helpers.py` (`_normalize_object_types`,
`_normalize_point_arrays`, `_normalize_action_types`, `_normalize_ids`). Adding a round-trip
where a normalizer would do costs seconds and tokens for nothing. Two constraints: a
normalizer may only fix *unambiguous* intent, and `_normalize_ids` must rewrite `target_ids`
through the same mapping or the spec loses self-consistency.

**Objects outlive their scene.** Every scene is emitted into one `construct()` body and
`_deduplicate_scene_objects` deliberately strips repeat declarations from later scenes — so
an `axes` declared in scene 1 is still in scope for a `plot` in scene 5. Any "must be
declared first" rule has to be computed across the whole spec. Scoping `has_axes` per scene
once broke the entire maths domain while every unit test stayed green.

**Keep system prompts topic-neutral.** Domain knowledge goes in `_domain_hints(prompt)`,
which fires on keywords and lives in the user turn. An unconditional Pythagoras block in the
composer prompt once made every unrelated request come back as Pythagoras.
`PromptNeutralityTests` guards this.

**The renderer is not sandboxed.** `rendering/local.py` runs generated Python via
`subprocess` on the host: no container, no CPU/RAM limit, only a timeout. Risk is currently
low because the LLM never writes Python, but the hole is real. Never describe the renderer
as safe.

**`docs/API.md` documents an API that does not exist.** It describes `/v1/*`; the real
surface is `/api/health`, `/api/generate`, `/api/jobs`, `/api/jobs/{id}`,
`/api/llm-configs/*`, `/api/drafts/*`. `docs/ROADMAP.md` is likewise behind the code. Treat
both as intent, not description.

---

## Finding your way around

There is no code-intelligence MCP server here for non-Claude agents; use ripgrep. The map:

```
src/ai_manim_studio/
├── domain/scene_spec.py    schema validation + cross-field semantics + shape vocabulary
├── compiler/manim.py       SceneSpec → Manim source. Pure string generation, no LLM.
├── llm/
│   ├── stages.py           every LLM stage as data (schema + prompt + user-turn builder)
│   ├── prompts.py          system prompts
│   ├── providers.py        Demo / OpenAI-compatible / OpenRouter / Gemini adapters
│   └── legacy_helpers.py   the deterministic normalizers
├── intake/                 Creative Brief: triage, brief repair, answer resolution.
│                           Portable: must not import fastapi/starlette/sqlite3/pydantic.
├── pipeline.py             prepare / render_review_evidence / render_video, revision dirs
├── drafts.py, jobs.py      SQLite state
└── web/app.py              FastAPI. `build_generation_result` orchestrates everything —
                            read it first when tracing behaviour.
```

`data/` holds the SQLite DB, the encryption key and all render artifacts. It is gitignored
and gets `rmtree`d — never point a test at it. Durable regression inputs live in
`tests/fixtures/`.

---

## Reporting

```markdown
## T{n} — {name}

**Status:** done | partial | blocked

**Files changed:**
- path — one line

**Verification:**
$ {command}
{real output, pasted, not summarised}

**Out of scope, found but not fixed:**
- …

**Invariants touched:** none | yes → {which, why you stopped}
```

For any task touching geometry or layout, add the rendered image paths and one line on what
you saw when you looked at them.
