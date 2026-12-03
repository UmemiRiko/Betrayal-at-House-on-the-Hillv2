"""Local-only helpers for source-aligned, paragraph-by-paragraph proofreading."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REVISION = "zh-CN-proofread-2026-12-03-v1"


def write_reviewed(number, side, translations, title_zh=None, notes=None):
    """Apply an explicit complete paragraph list, never an online retranslation."""
    path = ROOT / "rules/translations/zh-CN" / side / f"{number:02}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if len(translations) != len(data["paragraphs"]):
        raise ValueError(f"{number} {side}: expected {len(data['paragraphs'])} paragraphs, got {len(translations)}")
    for paragraph, translation in zip(data["paragraphs"], translations):
        if not isinstance(translation, str) or not translation.strip():
            raise ValueError(f"Empty reviewed paragraph: {number} {side}")
        paragraph["zh"] = translation
    if title_zh:
        data["title_zh"] = title_zh
    source = [{k: p[k] for k in ("kind", "source", "pdf_page")} for p in data["paragraphs"]]
    data["source_content_sha256"] = hashlib.sha256(json.dumps(source, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    data["translation_method"] = "ai_proofread_against_source"
    translation_digest = hashlib.sha256(json.dumps(dict(title_zh=data['title_zh'], paragraphs=translations), ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    data["proofreading"] = dict(revision=REVISION, scope="all_paragraphs", paragraph_count=len(translations),
                                source_content_sha256=data['source_content_sha256'], translation_content_sha256=translation_digest,
                                reviewed_at=datetime.now(timezone.utc).isoformat(), notes=notes or [])
    data["quality_checks"] = sorted(set(data.get("quality_checks", [])) | {"paragraph_semantic_review", "canonical_names", "conditions_and_quantities"})
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def export_batch(start, end):
    lines = []
    for number in range(start, end + 1):
        for side in ("survivor", "traitor"):
            path = ROOT / "rules/translations/zh-CN" / side / f"{number:02}.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            lines.append(f"\n## {number} {side} {data['title_en']} / {data['title_zh']}")
            for index, part in enumerate(data["paragraphs"]):
                lines.append(f"[{index}] EN: {part['source']}\nZH: {part['zh']}")
    return "\n".join(lines)
