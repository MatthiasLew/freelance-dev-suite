"""Test the job lifecycle in an isolated installation from wheels."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

AI_DEV_VERSION = "1.2.2"


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="freelance-wheel-") as temporary:
        dist = Path(temporary) / "dist"
        subprocess.run(
            [sys.executable, "-m", "build", "--wheel", "--outdir", str(dist), str(root)],
            check=True,
        )
        (wheel,) = dist.glob("freelance_dev_suite-*.whl")
        environment = Path(temporary) / "venv"
        venv.EnvBuilder(with_pip=True).create(environment)
        scripts = environment / ("Scripts" if os.name == "nt" else "bin")
        suffix = ".exe" if os.name == "nt" else ""
        python = scripts / f"python{suffix}"
        freelance = scripts / f"freelance{suffix}"

        env = os.environ.copy()
        for name in ("PYTHONPATH", "PYTHONHOME", "AI_DEV_EXECUTABLE", "FREELANCE_EXECUTABLE"):
            env.pop(name, None)
        path = [
            directory
            for directory in os.get_exec_path(env)
            if directory and shutil.which("ai-dev", path=directory) is None
        ]
        env["PATH"] = os.pathsep.join([str(scripts), *path])
        env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        env["PYTHONUTF8"] = "1"

        def run(*command: str) -> None:
            subprocess.run(command, cwd=temporary, env=env, check=True)

        install = [str(python), "-m", "pip", "install", "--only-binary=:all:"]
        run(*install, str(wheel), "pytest")
        run(str(freelance), "--help")
        lifecycle = [str(python), str(root / "scripts" / "test_full_lifecycle.py")]
        run(*lifecycle, "--without-ai-dev")
        run(*install, f"ai-dev-cli-tools=={AI_DEV_VERSION}")
        run(str(scripts / f"ai-dev{suffix}"), "--version")
        run(*lifecycle)


if __name__ == "__main__":
    main()
