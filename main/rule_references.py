"""Explicit public-rule references attached to the currently authorized chapter."""
from copy import deepcopy
import hashlib
import json
import re
from threading import Lock

from .errors import require

REFERENCE_PAGES = {
    "hidden_traitor": ([17, 18], [9, 10]),
    "traitor_powers": ([17], [9]),
    "monsters": ([18], [10]),
    "special_attacks": ([13], [7]),
}


def reference_ids(chapter, identity):
    """Mentions of another side's secrets do not authorize that side's chapter."""
    result = []
    if chapter["number"] in (34, 43):
        result.append("hidden_traitor")
    if identity == "traitor" or chapter["number"] in (34, 43):
        result.extend(("traitor_powers", "monsters"))
    if any(re.search(r"page\s+13\s+of the rulebook", p["source"], re.I) for p in chapter["paragraphs"]):
        result.append("special_attacks")
    return result


class RuleReferences:
    def __init__(self, catalog):
        self.catalog = catalog
        self.path = catalog.root / "rules/translations/common_references.json"
        self.lock = Lock()
        self.signature = None
        self.cache = {}

    def get(self, reference_id):
        require(reference_id in REFERENCE_PAGES, "当前没有获准的引用通则", 403)
        with self.lock:
            require(self.path.is_file(), "引用通则文件缺失，请核对本地规则资料", 503)
            source_path = "rules/规则书.pdf"
            source = self.catalog.source_path(source_path)
            stat, source_stat = self.path.stat(), source.stat()
            signature = (stat.st_mtime_ns, stat.st_size, source_stat.st_mtime_ns, source_stat.st_size)
            if signature != self.signature:
                expected = self.catalog.sources[source_path]["sha256"]
                require(hashlib.sha256(source.read_bytes()).hexdigest() == expected, "基础规则书摘要已改变", 500)
                data = json.loads(self.path.read_text(encoding="utf-8"))
                require(data.get("schema_version") == 1 and set(data.get("references", {})) == set(REFERENCE_PAGES),
                        "引用通则索引不完整", 500)
                checked = {}
                for key, spec in data["references"].items():
                    printed, pdf = REFERENCE_PAGES[key]
                    require(spec.get("id") == key and spec.get("source_path") == source_path
                            and spec.get("source_sha256") == expected and spec.get("printed_pages") == printed
                            and spec.get("pdf_pages") == pdf, "引用通则来源不匹配", 500)
                    parts = spec.get("paragraphs")
                    require(isinstance(parts, list) and parts
                            and all(isinstance(p, dict) and isinstance(p.get("zh"), str) and p["zh"].strip()
                                    and isinstance(p.get("source"), str) and p["source"].strip()
                                    and p.get("pdf_page") in pdf for p in parts)
                            and {p["pdf_page"] for p in parts} == set(pdf), "引用通则内容不完整", 500)
                    checked[key] = {field: deepcopy(spec[field]) for field in
                                    ("id", "title_zh", "printed_pages", "pdf_pages", "translation_method", "paragraphs")}
                self.cache, self.signature = checked, signature
            return deepcopy(self.cache[reference_id])
