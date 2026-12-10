"""Choose a fresh research output directory without writing inside a code checkout."""

from pathlib import Path

VAULT = Path(__file__).resolve().parents[3]
PRIVATE_D071 = VAULT / "Data" / "Research_Private" / "D071"


def new_private_output(path: Path, area: str) -> Path:
    out = path.resolve()
    if out.exists():
        raise ValueError(f"output directory already exists: {out}")
    if out.is_relative_to(VAULT):
        if not out.is_relative_to(PRIVATE_D071 / area) or out == PRIVATE_D071 / area:
            raise ValueError(f"choose a new directory under Data/Research_Private/D071/{area}/ or outside the vault")
    elif any((parent / ".git").exists() for parent in out.parents):
        raise ValueError("output directory must be outside Git")
    return out
