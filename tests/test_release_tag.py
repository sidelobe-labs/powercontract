import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check-release-tag.sh"


@pytest.mark.skipif(not shutil.which("bash") or not shutil.which("git"), reason="requires Bash and Git")
def test_release_requires_a_confirmed_missing_tag(tmp_path):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    def check():
        return subprocess.run(
            ["bash", str(SCRIPT), "v1.0.0"], cwd=tmp_path, capture_output=True, text=True,
        )

    git("init")
    git("remote", "add", "origin", ".")
    assert check().returncode == 0

    git("-c", "user.name=Test", "-c", "user.email=test@example.com",
        "-c", "commit.gpgSign=false", "commit", "--allow-empty", "-m", "fixture")
    git("-c", "tag.gpgSign=false", "tag", "v1.0.0")
    existing = check()
    assert existing.returncode != 0
    assert "already exists" in existing.stderr

    git("remote", "set-url", "origin", str(tmp_path / "missing.git"))
    failed = check()
    assert failed.returncode != 0
    assert "could not check tag" in failed.stderr
