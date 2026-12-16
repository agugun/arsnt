"""Where a version's QC output is (#379): <kind>_<model>_v<N>_id<version id>, a folder and a report beside it."""
from pathlib import Path


def qc(cfg, stem: str, suffix: str = "") -> Path:
    """The one QC folder (suffix '') or report (suffix '.html') of stem, '<kind>_<model>_v<N>', whatever its id."""
    found = sorted((Path(cfg.file_store) / "qc").glob(f"{stem}_id*{suffix}"))
    found = [p for p in found if p.is_dir() != bool(suffix)]
    assert len(found) == 1, (stem, found)
    return found[0]
