#!/usr/bin/env bash

set -Eeuo pipefail

PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${PROJECT_DIR}/.venv"
FRONTEND_DIR="${PROJECT_DIR}/frontend"

require_command() {
  local command_name="$1"
  local install_hint="$2"

  if ! command -v "${command_name}" >/dev/null 2>&1; then
    echo "Lỗi: Không tìm thấy ${command_name}." >&2
    echo "${install_hint}" >&2
    exit 2
  fi
}

require_command python3 "Hãy cài Python 3.11 trở lên và package python3-venv."
require_command node "Hãy cài Node.js 20.19 trở lên."
require_command npm "Hãy cài npm."

if [[ ! -d "${VENV_DIR}" ]]; then
  echo "→ Tạo Python virtual environment..."
  python3 -m venv "${VENV_DIR}"
fi

if [[ ! -x "${VENV_DIR}/bin/python" ]]; then
  echo "Lỗi: Virtual environment không hợp lệ: ${VENV_DIR}" >&2
  exit 2
fi

if ! "${VENV_DIR}/bin/python" -m pip --version >/dev/null 2>&1; then
  echo "Lỗi: Virtual environment chưa có pip." >&2
  echo "Hãy cài python3-venv, xóa .venv và chạy lại script." >&2
  exit 2
fi

install_debian_render_dependencies() {
  local packages=(
    build-essential
    pkg-config
    python3-dev
    libcairo2-dev
    libpango1.0-dev
    ffmpeg
    dvisvgm
    texlive-latex-base
    texlive-latex-extra
    texlive-fonts-recommended
    texlive-science
  )
  local missing=()
  local package_name

  for package_name in "${packages[@]}"; do
    if ! dpkg-query -W -f='${db:Status-Status}' "${package_name}" \
      2>/dev/null | grep -qx installed; then
      missing+=("${package_name}")
    fi
  done

  if (( ${#missing[@]} == 0 )); then
    return
  fi

  echo "→ Cần cài thư viện hệ thống để render Manim:"
  echo "  ${missing[*]}"
  echo "  sudo có thể yêu cầu mật khẩu của bạn."
  sudo apt-get update
  sudo apt-get install -y "${missing[@]}"
}

ensure_render_dependencies() {
  if [[ "${AI_MANIM_SKIP_RENDER_SETUP:-0}" == "1" ]]; then
    echo "→ Bỏ qua cài renderer (AI_MANIM_SKIP_RENDER_SETUP=1)."
    return
  fi

  if [[ -f /etc/debian_version ]] && command -v apt-get >/dev/null 2>&1; then
    install_debian_render_dependencies
  elif ! command -v ffmpeg >/dev/null 2>&1; then
    echo "Lỗi: Thiếu ffmpeg và hệ điều hành này không dùng apt." >&2
    echo "Hãy cài ffmpeg, Cairo, Pango và LaTeX theo tài liệu Manim." >&2
    exit 2
  fi

  if ! "${VENV_DIR}/bin/python" -c "import manim" >/dev/null 2>&1; then
    echo "→ Cài Manim vào virtual environment..."
    "${VENV_DIR}/bin/python" -m pip install -e "${PROJECT_DIR}[render]"
  fi
}

if ! "${VENV_DIR}/bin/python" -c "import ai_manim_studio, fastapi, cryptography" >/dev/null 2>&1; then
  echo "→ Cài backend dependencies..."
  "${VENV_DIR}/bin/python" -m pip install -e "${PROJECT_DIR}"
fi

ensure_render_dependencies

if [[ ! -f "${FRONTEND_DIR}/package.json" ]]; then
  echo "Lỗi: Không tìm thấy frontend/package.json." >&2
  exit 2
fi

if [[ ! -d "${FRONTEND_DIR}/node_modules" ]]; then
  echo "→ Cài frontend dependencies..."
  npm --prefix "${FRONTEND_DIR}" install
fi

echo "→ Khởi động AI Manim Studio..."
cd "${PROJECT_DIR}"
exec "${VENV_DIR}/bin/ai-manim" dev "$@"
