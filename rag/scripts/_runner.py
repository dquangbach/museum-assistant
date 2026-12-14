"""Shared runner utilities for rag/scripts/* (works seamlessly on host Mac or inside Docker)."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def is_in_docker() -> bool:
    return Path("/.dockerenv").exists() or os.environ.get("RAG_IN_DOCKER") == "1"


def run_rag_cli(cli_args: list[str], *, storage: str | None = None, direct: bool = False) -> int:
    """Run `rag.src.cli` directly inside Docker/local mode, or via `docker compose exec rag` from host."""
    full_args: list[str] = []
    if storage:
        full_args.extend(["--storage", storage])
    full_args.extend(cli_args)

    if direct or is_in_docker() or storage == "local":
        from rag.src import cli

        try:
            cli.main(full_args)
            return 0
        except SystemExit as exc:
            code = exc.code
            if code is None:
                return 0
            if isinstance(code, int):
                return code
            print(code, file=sys.stderr)
            return 1

    if shutil.which("docker") is None:
        print(
            "Không tìm thấy lệnh `docker`. Hãy cài Docker/OrbStack hoặc chạy kèm `--direct` nếu DB chạy trực tiếp trên máy.",
            file=sys.stderr,
        )
        return 1

    cmd = ["docker", "compose", "exec", "-T", "rag", "python", "-m", "rag.src.cli", *full_args]
    print(f"[host -> docker] {' '.join(cmd)}")
    proc = subprocess.run(cmd, cwd=REPO_ROOT)
    if proc.returncode != 0:
        print(
            "Gợi ý: đảm bảo Docker stack đang chạy (`docker compose up -d`) trước khi chạy script này.",
            file=sys.stderr,
        )
    return proc.returncode
