import datetime
from typing import Any, Dict


def _get_value_by_path(data: dict, path: str) -> Any:
    current = data
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def _format_date(value: Any, fmt: str) -> Any:
    if value is None:
        return None
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.strftime(fmt)
    if isinstance(value, str):
        candidate = value.replace("Z", "+00:00")
        try:
            parsed = datetime.datetime.fromisoformat(candidate)
            return parsed.strftime(fmt)
        except ValueError:
            return value
    return value


def apply_mapping(extracted: dict, mapping_json: Dict[str, Any]) -> Dict[str, Any]:
    fields = mapping_json.get("fields") if isinstance(mapping_json, dict) else None
    if not fields:
        fields = mapping_json if isinstance(mapping_json, dict) else {}

    output: Dict[str, Any] = {}
    for output_key, spec in fields.items():
        if isinstance(spec, str):
            value = _get_value_by_path(extracted, spec)
            output[output_key] = value
            continue

        if isinstance(spec, dict):
            if "value" in spec:
                value = spec.get("value")
            else:
                path = spec.get("path") or ""
                value = _get_value_by_path(extracted, path) if path else None

            if value is None and "default" in spec:
                value = spec.get("default")

            if value is not None and "round" in spec:
                try:
                    value = round(float(value), int(spec.get("round", 0)))
                except (ValueError, TypeError):
                    pass

            if value is not None and "date_format" in spec:
                value = _format_date(value, spec.get("date_format"))

            output[output_key] = value
            continue

        output[output_key] = spec

    return output
