"""Apply reviewed Chinese wording without changing stable component/save hashes."""
import json


def apply_component_translations(catalog):
    path = catalog.root / "rules/translations/components.zh-CN.json"
    if not path.is_file():
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1:
        raise ValueError("组件精校译文格式无效")
    manifest = catalog.read("rules/base_data_manifest.json")
    hashes = {entry["path"]: entry["sha256"] for entry in manifest["catalogs"]}
    for source, digest in data["base_sources"].items():
        if hashes.get(source) != digest:
            raise ValueError(f"组件精校译文对应的原始目录已改变：{source}")
    for collection, records in data["overrides"].items():
        if collection not in ("cards", "rooms"):
            raise ValueError("组件精校译文包含未知类别")
        index = getattr(catalog, collection)
        for identifier, fields in records.items():
            if identifier not in index:
                raise ValueError(f"组件精校译文引用未知对象：{identifier}")
            for field_path, value in fields.items():
                keys = field_path.split(".")
                if not keys[-1].endswith("_zh") or not isinstance(value, str) or not value.strip():
                    raise ValueError(f"组件精校只允许修改中文文字：{identifier}.{field_path}")
                node = index[identifier]
                try:
                    for key in keys[:-1]:
                        node = node[int(key)] if isinstance(node, list) else node[key]
                    if not isinstance(node, dict) or (keys[-1] not in node and keys != ["notes_zh"]):
                        raise KeyError(field_path)
                    if keys[-1] in node and not isinstance(node[keys[-1]], str):
                        raise ValueError("中文目标不是文字")
                    node[keys[-1]] = value
                except (KeyError, IndexError, TypeError, ValueError) as exc:
                    raise ValueError(f"组件精校字段路径无效：{identifier}.{field_path}") from exc
    from rules.event_narratives import apply_event_narratives
    apply_event_narratives(catalog)
    return data
