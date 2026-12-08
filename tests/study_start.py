"""Starting a study in a test, as the engineer does with `arsnt study init`: the agents don't start studies (#256)."""
from arsnt.core import db, studies


def start_study(cfg, name: str, requirement: str, **kw) -> dict:
    """The engineer's `arsnt study init`, the result shaped as a tool's ({"ok": True, "study": ..., ...})."""
    return {"ok": True, **studies.init_study(db.connect(cfg.database), cfg.studies_dir, name, requirement,
                                             actor="engineer", **kw)}
