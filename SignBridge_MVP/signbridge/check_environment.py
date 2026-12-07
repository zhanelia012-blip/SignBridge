"""Fast dependency check shared by the Windows and Unix launchers."""
from importlib import metadata
from pathlib import Path
import sys


def ready():
    try:
        from packaging.requirements import Requirement

        lines = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text().splitlines()
        for line in lines:
            if line.strip() and not line.lstrip().startswith("#"):
                requirement = Requirement(line)
                if metadata.version(requirement.name) not in requirement.specifier:
                    return False
        from PySide6.QtMultimedia import QCamera  # ensure Qt's native libraries load
        return True
    except (ImportError, OSError, metadata.PackageNotFoundError):
        return False


if __name__ == "__main__":
    sys.exit(0 if ready() else 1)
