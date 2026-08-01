"""Command-line interface for the local vertical slice."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from ai_manim_studio.compiler import ManimCompiler, ManimCompilerError
from ai_manim_studio.domain.scene_spec import (
    SceneSpecValidationError,
    load_scene_spec,
    validate_scene_spec,
)
from ai_manim_studio.pipeline import (
    LocalRevisionPipeline,
    PipelineError,
    timestamped_revision_id,
)
from ai_manim_studio.rendering import LocalManimRenderer, RenderError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ai-manim")
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate_parser = subparsers.add_parser(
        "validate",
        help="Validate a SceneSpec JSON file.",
    )
    validate_parser.add_argument("scene_spec", type=Path)

    compile_parser = subparsers.add_parser(
        "compile",
        help="Compile SceneSpec into deterministic Manim source.",
    )
    compile_parser.add_argument("scene_spec", type=Path)
    compile_parser.add_argument("-o", "--output", type=Path, required=True)
    compile_parser.add_argument("--class-name", default="GeneratedScene")

    render_parser = subparsers.add_parser(
        "render",
        help="Compile and render using the local development renderer.",
    )
    render_parser.add_argument("scene_spec", type=Path)
    render_parser.add_argument("--work-dir", type=Path, default=Path("data/render"))
    render_parser.add_argument("--class-name", default="GeneratedScene")
    render_parser.add_argument(
        "--quality",
        choices=("preview", "final"),
        default="preview",
    )
    render_parser.add_argument(
        "--still",
        action="store_true",
        help="Save the last frame instead of an MP4.",
    )

    build_parser = subparsers.add_parser(
        "build",
        help="Create an immutable revision with source, PNG and MP4 artifacts.",
    )
    build_parser.add_argument("scene_spec", type=Path)
    build_parser.add_argument(
        "--artifact-root",
        type=Path,
        default=Path("data/artifacts"),
    )
    build_parser.add_argument(
        "--revision-id",
        default=None,
        help="Opaque revision ID; generated automatically when omitted.",
    )
    build_parser.add_argument("--class-name", default="GeneratedScene")
    build_parser.add_argument(
        "--quality",
        choices=("preview", "final"),
        default="preview",
        help="Video quality. The PNG preview always uses preview quality.",
    )

    web_parser = subparsers.add_parser(
        "web",
        help="Run the local Studio and LLM admin web application.",
    )
    web_parser.add_argument("--host", default="127.0.0.1")
    web_parser.add_argument("--port", type=int, default=8000)
    web_parser.add_argument("--database", type=Path, default=Path("data/app.db"))
    web_parser.add_argument(
        "--artifact-root",
        type=Path,
        default=Path("data/artifacts"),
    )
    web_parser.add_argument(
        "--secret-key-file",
        type=Path,
        default=Path("data/.secrets/llm-config.key"),
    )

    dev_parser = subparsers.add_parser(
        "dev",
        help="Run FastAPI and the Vite React frontend together.",
    )
    dev_parser.add_argument("--backend-port", type=int, default=8000)
    dev_parser.add_argument("--frontend-port", type=int, default=5173)
    dev_parser.add_argument("--database", type=Path, default=Path("data/app.db"))
    dev_parser.add_argument(
        "--artifact-root",
        type=Path,
        default=Path("data/artifacts"),
    )
    dev_parser.add_argument(
        "--secret-key-file",
        type=Path,
        default=Path("data/.secrets/llm-config.key"),
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "dev":
            return run_development_servers(args)

        if args.command == "web":
            import uvicorn

            from ai_manim_studio.web import create_app

            app = create_app(
                database_path=args.database,
                artifact_root=args.artifact_root,
                secret_key_path=args.secret_key_file,
            )
            uvicorn.run(app, host=args.host, port=args.port)
            return 0

        scene_spec = load_scene_spec(args.scene_spec)

        if args.command == "validate":
            validate_scene_spec(scene_spec)
            print(f"SceneSpec hợp lệ: {args.scene_spec}")
            return 0

        compiler = ManimCompiler()
        source = compiler.compile(scene_spec, class_name=args.class_name)

        if args.command == "compile":
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(source, encoding="utf-8")
            print(f"Đã tạo mã Manim: {args.output}")
            return 0

        if args.command == "build":
            revision_id = args.revision_id or timestamped_revision_id()
            pipeline = LocalRevisionPipeline(
                args.artifact_root,
                LocalManimRenderer(),
                compiler=compiler,
            )
            artifacts = pipeline.build(
                scene_spec,
                revision_id,
                class_name=args.class_name,
                video_quality=args.quality,
            )
            print(f"Revision hoàn tất: {artifacts.revision_id}")
            print(f"SceneSpec: {artifacts.scene_spec}")
            print(f"Mã nguồn: {artifacts.source}")
            print(f"Preview: {artifacts.preview}")
            print(f"Video: {artifacts.video}")
            return 0

        args.work_dir.mkdir(parents=True, exist_ok=True)
        source_path = args.work_dir / "generated_scene.py"
        source_path.write_text(source, encoding="utf-8")
        renderer = LocalManimRenderer()
        result = renderer.render(
            source_path,
            args.class_name,
            args.work_dir / "media",
            quality=args.quality,
            still=args.still,
        )
        print(f"Render hoàn tất: {result.media_dir}")
        return 0

    except (
        SceneSpecValidationError,
        ManimCompilerError,
        PipelineError,
        RenderError,
    ) as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 2


def run_development_servers(args: argparse.Namespace) -> int:
    """Run backend and frontend child processes as one development command."""

    npm = shutil.which("npm")
    if npm is None:
        print("Lỗi: Không tìm thấy npm trong PATH.", file=sys.stderr)
        return 2

    project_root = Path(__file__).resolve().parents[2]
    frontend_dir = project_root / "frontend"
    if not (frontend_dir / "package.json").is_file():
        print(f"Lỗi: Không tìm thấy frontend tại {frontend_dir}.", file=sys.stderr)
        return 2
    if not (frontend_dir / "node_modules").is_dir():
        print(
            "Lỗi: Chưa cài frontend dependencies. Chạy: npm --prefix frontend install",
            file=sys.stderr,
        )
        return 2

    backend_command = [
        sys.executable,
        "-m",
        "ai_manim_studio",
        "web",
        "--host",
        "127.0.0.1",
        "--port",
        str(args.backend_port),
        "--database",
        str(args.database),
        "--artifact-root",
        str(args.artifact_root),
        "--secret-key-file",
        str(args.secret_key_file),
    ]
    frontend_command = [
        npm,
        "run",
        "dev",
        "--",
        "--host",
        "127.0.0.1",
        "--port",
        str(args.frontend_port),
    ]
    frontend_environment = os.environ.copy()
    frontend_environment["AI_MANIM_BACKEND_URL"] = (
        f"http://127.0.0.1:{args.backend_port}"
    )

    print(
        f"Studio: http://127.0.0.1:{args.frontend_port}\n"
        f"Backend: http://127.0.0.1:{args.backend_port}\n"
        "Nhấn Ctrl+C để dừng cả hai."
    )
    processes: list[subprocess.Popen[bytes]] = []
    try:
        processes.append(subprocess.Popen(backend_command))
        processes.append(
            subprocess.Popen(
                frontend_command,
                cwd=frontend_dir,
                env=frontend_environment,
            )
        )
        while True:
            for process in processes:
                return_code = process.poll()
                if return_code is not None:
                    return return_code
            time.sleep(0.25)
    except KeyboardInterrupt:
        return 130
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            if process.poll() is None:
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()


if __name__ == "__main__":
    raise SystemExit(main())
