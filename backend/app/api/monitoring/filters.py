from sqlalchemy import ColumnElement, and_, false, func
from sqlalchemy.orm import Session

from app.db.monitoring import RawEvent


def in_dataset(dataset: str, session: Session) -> ColumnElement[bool]:
    declared = RawEvent.source_snapshot["synthetic_dataset"].as_string()
    marker = RawEvent.payload["metadata"]["synthetic"]
    if session.get_bind().dialect.name == "postgresql":
        marked = and_(func.json_typeof(marker.as_json()) == "boolean", marker.as_string() == "true")
    else:
        marked = func.json_type(RawEvent.payload, "$.metadata.synthetic") == "true"
    synthetic = func.coalesce(marked, False)
    if dataset.startswith("run:"):
        return RawEvent.run_id == dataset.removeprefix("run:")
    if dataset.startswith("synthetic:"):
        return and_(RawEvent.run_id.is_(None), declared == dataset.removeprefix("synthetic:"))
    if dataset.startswith("demo-source:"):
        return and_(
            RawEvent.run_id.is_(None),
            declared.is_(None),
            synthetic,
            RawEvent.source_id == dataset.removeprefix("demo-source:"),
        )
    if dataset != "live":
        return false()
    return and_(RawEvent.run_id.is_(None), declared.is_(None), ~synthetic)
