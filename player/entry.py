"""Absolute-path entry for agents whose working directory is the ASPIRE checkout."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from player.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
