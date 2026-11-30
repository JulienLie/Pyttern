"""MkDocs hook to stage tracked example files into docs/examples/ before building."""
from pathlib import Path
import shutil
import subprocess
from typing import Any


def stage_examples(root_dir: Path) -> None:
    examples_src = root_dir / "examples"
    examples_dst = root_dir / "docs" / "examples"

    examples_dst.mkdir(parents=True, exist_ok=True)

    if examples_src.exists():
        for file in sorted(examples_src.glob("*.md")):
            # Check whether file is ignored by git
            res = subprocess.run(
                ["git", "check-ignore", "-q", str(file)],
                cwd=root_dir,
                capture_output=True,
            )
            # returncode == 0 means ignored, returncode == 1 means not ignored
            if res.returncode == 1 or res.returncode != 0:
                shutil.copy2(file, examples_dst / file.name)


def on_pre_build(config: Any) -> None:
    root_dir = Path(__file__).resolve().parent.parent
    stage_examples(root_dir)


if __name__ == "__main__":
    root_dir = Path(__file__).resolve().parent.parent
    stage_examples(root_dir)
    print("Examples successfully staged into docs/examples/")
