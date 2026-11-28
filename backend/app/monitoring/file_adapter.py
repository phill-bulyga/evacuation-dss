import csv
import io
import json
from collections.abc import Iterable
from typing import Literal

from app.monitoring.ingestion import invalid_constant, unique_keys

ImportFormat = Literal["json", "csv", "geojson"]


class ImportFormatError(ValueError):
    pass


def decode_json(value: str) -> object:
    return json.loads(value, parse_constant=invalid_constant, object_pairs_hook=unique_keys)


def csv_records(text: str, limit: int) -> Iterable[bytes]:
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    columns = reader.fieldnames
    if not columns or len(set(columns)) != len(columns) or "event_id" not in columns:
        raise ImportFormatError("CSV must have distinct named columns including event_id")
    for number, row in enumerate(reader, 1):
        if number > limit:
            raise ImportFormatError("Import contains too many rows")
        if None in row:
            raise ImportFormatError("CSV record has more fields than the header")
        record: dict[str, object] = {}
        for key, value in row.items():
            if not value:
                continue
            if key in {"location", "measurements", "metadata", "speed"}:
                try:
                    record[key] = decode_json(value)
                except (ValueError, RecursionError):
                    # Preserve the bad cell as a string so normal validation records its rejection.
                    record[key] = value
            else:
                record[key] = value
        yield encode(record)


def encode(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode()


def geojson_record(feature: object) -> bytes:
    if not isinstance(feature, dict) or feature.get("type") != "Feature":
        return encode(feature)
    props = feature.get("properties")
    if not isinstance(props, dict):
        return encode(feature)
    return encode({**props, "location": feature.get("geometry"), "modality": "geospatial"})


def adapt(content: bytes, format: ImportFormat, limit: int) -> list[bytes]:
    try:
        text = content.decode("utf-8-sig")
        if format == "csv":
            return list(csv_records(text, limit))
        value = decode_json(text)
        if format == "geojson":
            if isinstance(value, dict) and value.get("type") == "FeatureCollection":
                entries = value.get("features")
            elif isinstance(value, dict) and value.get("type") == "Feature":
                entries = [value]
            else:
                raise ImportFormatError("Expected a GeoJSON Feature or FeatureCollection")
        else:
            entries = value if isinstance(value, list) else [value]
        if not isinstance(entries, list) or len(entries) > limit:
            raise ImportFormatError("Invalid or oversized collection")
        # Preserve bytes for a single JSON submission. The full file is kept for every format.
        if (
            format == "json"
            and not isinstance(value, list)
            and not content.startswith(b"\xef\xbb\xbf")
        ):
            return [content]
        convert = geojson_record if format == "geojson" else encode
        return [convert(entry) for entry in entries]
    except ImportFormatError:
        raise
    except (ValueError, RecursionError, csv.Error) as exc:
        raise ImportFormatError("File cannot be parsed as the selected format") from exc
