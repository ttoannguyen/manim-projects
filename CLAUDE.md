# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.
Other agents (Codex, Cursor, …) read `AGENTS.md`; keep the two consistent when changing invariants.

**Work in progress.** `docs/INTAKE-TASKS.md` (T0–T7, Intake Plugin) is **done** —
design spec in `docs/INTAKE-PLUGIN.md`. The active work order is now
`docs/RENDER-QUALITY-TASKS.md` (T8–T12: 3D primitives, object lifecycle, patch-based
repair, latency), driven by the regression fixture in `tests/fixtures/regression/`.
Nothing in T8–T12 is implemented yet; the rest of this file describes today's code.

## Commands

```bash
./run.sh                      # bootstrap .venv + system render deps, then run backend + frontend
AI_MANIM_SKIP_RENDER_SETUP=1 ./run.sh   # skip Manim/ffmpeg/LaTeX install (no rendering)

.venv/bin/ai-manim dev        # FastAPI (:8000) + Vite (:5173) with hot reload
.venv/bin/ai-manim web        # FastAPI only, serving the prebuilt bundle at :8000

.venv/bin/ai-manim validate examples/pythagoras.scene-spec.json
.venv/bin/ai-manim compile <spec.json> -o out.py
.venv/bin/ai-manim build <spec.json> --revision-id rev_demo   # full revision: spec+source+png+mp4+log
.venv/bin/ai-manim render <spec.json> --still                 # ad-hoc render, no revision

# Tests (no Manim install required — renderers are faked)
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m unittest tests.unit.test_pipeline -v                    # one module
.venv/bin/python -m unittest tests.unit.test_pipeline.PipelineTests.test_build_creates_canonical_revision_artifacts   # one test

cd frontend && npm run typecheck    # tsc -b, the only frontend check
cd frontend && npm run build        # writes into src/ai_manim_studio/web/static/
```

## Architecture

**SceneSpec is the source of truth; Python is a generated artifact.** Never hand-edit generated
`source.py` — change the SceneSpec or the compiler.

### Generation pipeline

`web/app.py:build_generation_result` orchestrates the whole flow; read it first when tracing behavior.
It runs four LLM stages, each validated against a JSON Schema in `schemas/`:

```
prompt → create_math_plan → create_visual_storyboard → create_scene_spec → validate
       → ManimCompiler.compile → pipeline.prepare (revision dir created)
       → render_review_evidence  ← the ONLY Manim pass; yields draft mp4,
                                    preview.png (last frame via ffmpeg) and,
                                    when the provider has vision, a contact sheet
       → review_preview (LLM looks at the actual rendered frames)
       → if needs_repair and first attempt: repair_scene_spec_from_review, retry once with a new revision
       → render_video → promotes the draft at preview quality → artifact URLs
```

Do not reintroduce a separate still render before the draft: `-s` still runs the whole
`construct()` and recompiles every formula, and the PNG it writes gets overwritten by the frame
extracted from the draft anyway. `render_preview` survives only as the fallback for hosts without
ffmpeg, and as the CLI `build()` path.

The visual review loop is capped at **two attempts**; a failed or timed-out repair publishes the
already-reviewed draft rather than erroring. Each attempt gets its own immutable revision dir
(`..._v1`, `..._v2`).

### Layers

- `domain/scene_spec.py` — JSON Schema validation plus cross-field semantics the schema can't express:
  total duration must equal the sum of scene durations, which must equal the sum of action durations;
  ids unique; action targets must exist; `transform` takes exactly two targets. It also owns the
  **shape vocabulary**: `CANONICAL_SHAPES`, `normalize_shape_name` (free-form content → canonical
  shape, diacritics folded, Vietnamese and Manim-class spellings aliased, side count carried for
  `hexagon`/`ngũ giác`…) and `detect_shape_in_text` (find a shape named inside a sentence). The
  validator and the compiler both go through it, so a new shape is added in exactly one place.
- `compiler/manim.py` — deterministic SceneSpec → Manim source. Pure string generation, no LLM.
  Also does layout fallback and text-contrast correction. Same spec must always give the same source.
  Any shape without a dedicated name is expressible as `polygon` plus `style.points`, which is what
  keeps "draw anything the user asks for" true; angles in `style` are degrees and become `* DEGREES`.
  `style.points` is a list of `[x, y]` pairs, read through `point_pairs()` rather than indexed by hand.
  `polygon` closes its path and `polyline` does not. `zigzag` and `wave` are *generated*: the spec
  gives two anchors, `sides` (periods) and `width` (amplitude), and the compiler does the trigonometry,
  because vertex lists are exactly what an LLM gets wrong. Motion beyond a one-unit nudge lives in
  action `parameters`: `distance`, `dx`/`dy`, `angle` + `pivot` for rotation, and the `oscillate`
  action, which repeats a `there_and_back` swing `cycles` times so every target ends where it began.
- **Add primitives, not domains.** A spring, a sawtooth and a lightning bolt are one `zigzag`; an AC
  trace and a rope wave are one `wave`; a benzene ring is `regular_polygon`; a molecule is dots and
  lines. Domain words belong in `_SHAPE_ALIASES`, mapping onto an existing primitive — never as a new
  branch in `_compile_shape`. The universal escape hatch is `polygon`/`polyline` plus `style.points`,
  and the system prompt says so explicitly so the model never substitutes a different shape just
  because the one asked for has no name of its own. `examples/` keeps one scene per domain (maths,
  chemistry, physics) and `ExampleCoverageTests` compiles all of them.
- **Objects outlive their scene.** Every scene is emitted into one `construct()` body, and
  `_deduplicate_scene_objects` strips repeat declarations from later scenes on purpose — so an
  `axes` declared in scene 1 is still in scope for a `plot` in scene 5. Any "must be declared first"
  rule has to be tracked across the whole spec; scoping `has_axes` per scene broke the entire maths
  domain on live prompts while every unit test stayed green.
- `plot` draws a function onto the `axes` declared before it. Its `content` is free
  text that ends up inside generated Python, so `compile_math_expression` parses it and walks the AST
  against a whitelist — arithmetic, listed functions, and `x`. Attribute access, subscripts, calls to
  anything else and every other name are rejected. Curves are wrapped in `np.clip(..., y_min, y_max)`:
  Manim will happily plot `x**2` up to 16 and drag the whole scene's bounding box off-frame.
- **Anything carrying `style.points` is excluded from `_compile_fallback_layout`.** Those coordinates
  are usually what ties an object to its neighbours (a spring to its ceiling, an arrow to the body it
  acts on); re-positioning them onto the fallback grid tears the construction apart. This was a real
  bug, caught only by rendering a spring-pendulum scene, not by any unit test.
- `pipeline.py` — `prepare` / `render_preview` / `render_review_evidence` / `render_video` as separate
  steps so the web layer can interleave LLM review between them. `build()` is the CLI's one-shot path.
  **Revisions are immutable**: `revision_dir.mkdir()` without `exist_ok`, so a re-used id raises.
  `_link_tex_cache` symlinks each revision's `_media/Tex` at a shared `_tex-cache/` under the artifact
  root, so LaTeX survives the `rmtree` that ends every revision.
- `rendering/local.py` — dev-only: runs `manim` via `subprocess` on the host with a timeout. Prefers
  the venv's `manim` over `PATH`.
- `llm/providers.py` (largest file) — `SceneSpecProvider` protocol + `DemoProvider` (replays
  `examples/pythagoras.scene-spec.json`, no credentials), `OpenAICompatibleProvider` (Groq/Novita/
  OpenAI-compatible), `OpenRouterProvider`, `GeminiProvider`. Contains the JSON-Schema→provider-format
  translation (strict `response_format` for OpenAI-style, a stripped schema dialect for Gemini) and
  fallback plans when a stage fails.
- `config_store.py` — LLM provider configs in SQLite; API keys Fernet-encrypted via `SecretBox`.
  Key comes from `AI_MANIM_CONFIG_KEY` or an auto-generated `data/.secrets/llm-config.key` (0600).
  Only `has_api_key` + a fingerprint ever leave the API. A `demo` config is created and activated on
  first boot.
- `jobs.py` — job + log rows in the same SQLite file. On startup `fail_incomplete_jobs` marks jobs
  orphaned by a restart as failed. Jobs run as `asyncio` tasks in-process; blocking render calls go
  through `run_in_threadpool`.

### Frontend

React 19 + Tailwind v4, two pages (`StudioPage`, `AdminPage`). Vite dev server proxies `/api` and
`/artifacts` to `AI_MANIM_BACKEND_URL`. `npm run build` writes into the Python package's `static/`
dir with `base: "/static/"`, which is how `ai-manim web` serves a single-origin app. Studio polls
`GET /api/jobs/{id}` for stage/progress/logs.

## Gotchas

- **Schemas and examples exist in two places, used by different things.** Runtime loads
  `src/ai_manim_studio/schemas/` and `src/ai_manim_studio/examples/`; `ExampleCoverageTests`
  (`tests/unit/test_scene_spec.py:92`) scans the **root** `examples/`. Editing only the root copy
  changes no behaviour and looks like a caching bug; adding an example only under `src/` means
  nothing validates it. Write to both until the duplication is resolved. Leftover from T7.
- **`.env.example` is aspirational.** The only environment variable actually read by the code is
  `AI_MANIM_CONFIG_KEY` (plus `AI_MANIM_BACKEND_URL` for Vite and `AI_MANIM_SKIP_RENDER_SETUP` for
  `run.sh`). Paths, timeouts and quality settings are constructor arguments to `create_app` /
  `LocalManimRenderer`, not env vars.
- **`docs/API.md` describes a `/v1/*` REST surface that does not exist.** The real endpoints are
  `/api/health`, `/api/generate`, `/api/jobs`, `/api/jobs/{id}`, `/api/llm-configs/*`.
  `docs/ROADMAP.md` is likewise behind the code (Milestone 2 is implemented but unchecked).
  Treat both as intent, not description.
- **No sandbox.** AI-generated code runs directly on the host despite `GOAL.md`/`docs/SECURITY.md`
  requiring isolation. There is no AST validation or import allowlist anywhere. Don't describe the
  renderer as safe.
- **Admin is loopback-IP-only**, no authentication or CSRF (`require_local_admin`).
- **An optional array must become `anyOf`, never `{"type": ["array", "null"]}`.** OpenAI rejects the
  type union for arrays with a bare `HTTP 400 Invalid schema for response_format` that names no
  property, even though the document passes `Draft202012Validator.check_schema` — so the error tells
  you nothing about where to look. Scalars and objects may keep the compact union (`parameters` and
  `narration` have always used it). `_make_nullable` special-cases arrays;
  `StrictResponseSchemaTests.test_nullable_arrays_use_anyof_not_a_type_union` guards it. Nested
  arrays are fine. When a schema change draws a 400, bisect it against the live endpoint rather than
  reasoning about which keyword looks suspicious: a schema-rejected request costs no tokens.
- **Keep system prompts topic-neutral.** Domain knowledge belongs in `_domain_hints(prompt)`, which
  only fires on matching keywords and lives in the user turn (a constant system prompt also keeps the
  provider's prefix cache warm). An unconditional Pythagoras block in the composer prompt used to
  make every unrelated request — "vẽ hình tròn tâm O" included — come back as Pythagoras;
  `PromptNeutralityTests` guards against the regression.
- `data/` is gitignored and holds the SQLite DB, the encryption key and all revision artifacts.

## Conventions

- Docstrings and identifiers in English; user-facing strings, errors and all `docs/` in Vietnamese.
- Errors are typed per layer (`SceneSpecValidationError`, `ManimCompilerError`, `PipelineError`,
  `RenderError`, `LLMProviderError`, `ConfigStoreError`) and mapped to HTTP codes in `web/app.py` —
  502 for provider/config failures, 422 for validation/compile/render failures.
- Tests use `unittest` and fake the renderer/provider; they must stay runnable without Manim installed.
