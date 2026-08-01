"""Development-only local Manim renderer.

Production must replace this adapter with the isolated worker described in
docs/SECURITY.md.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


class RenderError(RuntimeError):
    """Raised when Manim is missing or returns a failed render."""


@dataclass(frozen=True)
class RenderResult:
    command: tuple[str, ...]
    media_dir: Path
    stdout: str
    stderr: str


class LocalManimRenderer:
    """Invoke the local Manim executable without a shell."""

    def __init__(self, timeout_seconds: int = 180) -> None:
        self.timeout_seconds = timeout_seconds

    def render(
        self,
        source_path: str | Path,
        class_name: str,
        media_dir: str | Path,
        *,
        quality: str = "preview",
        still: bool = False,
    ) -> RenderResult:
        venv_executable = Path(sys.executable).with_name("manim")
        executable = (
            str(venv_executable)
            if venv_executable.is_file()
            else shutil.which("manim")
        )
        if executable is None:
            raise RenderError(
                "Không tìm thấy Manim trong Python environment đang chạy. "
                "Chạy lại ./run.sh để cài renderer."
            )

        quality_flags = {
            "preview": "-ql",
            "final": "-qh",
        }
        try:
            quality_flag = quality_flags[quality]
        except KeyError as exc:
            raise RenderError("quality phải là preview hoặc final.") from exc

        output_dir = Path(media_dir).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        command = [
            executable,
            quality_flag,
            "--media_dir",
            str(output_dir),
        ]
        if still:
            command.append("-s")
        command.extend([str(Path(source_path).resolve()), class_name])

        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                check=False,
                text=True,
                timeout=self.timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            raise RenderError(
                f"Manim vượt quá timeout {self.timeout_seconds} giây."
            ) from exc

        if completed.returncode != 0:
            message = completed.stderr.strip() or completed.stdout.strip()
            raise RenderError(f"Manim render thất bại: {message[-4000:]}")

        return RenderResult(
            command=tuple(command),
            media_dir=output_dir,
            stdout=completed.stdout,
            stderr=completed.stderr,
        )
