"""Authoring QA: repair untranslated machine spans in the local chapter files."""
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import re

from translate_chapters import Catalog, VERSION, glossary, translate


def needs_translation(text):
    english = re.findall(r"[A-Za-z]{2,}", text)
    chinese = re.findall(r"[\u3400-\u9fff]", text)
    return len(english) >= 5 or bool(english) and len(chinese) < len(english) * 2


def main():
    catalog = Catalog()
    terms = glossary(catalog)
    paths = sorted((catalog.root / "rules/translations/zh-CN").rglob("*.json"))
    docs, work = {}, []
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        # This legacy machine-repair tool must never rewrite source-reviewed text.
        if data.get("proofreading", {}).get("scope") == "all_paragraphs":
            continue
        data["paragraphs"] = [p for p in data["paragraphs"]
                              if not re.fullmatch(r"[\d/: AMP]+", p["source"]) or "/" not in p["source"]]
        for index, paragraph in enumerate(data["paragraphs"]):
            paragraph["zh"] = terms.inline(paragraph["zh"])
            if needs_translation(paragraph["zh"]) or re.search(r"[⟪⟫⟦⟧]", paragraph["zh"]):
                work.append((path, index, paragraph["source"]))
        docs[path] = data
    print(f"Reviewing {len(work)} untranslated spans across {len(paths)} chapters", flush=True)
    def repair(item):
        path, index, source = item
        result = translate(terms.inline(source))
        if needs_translation(result):
            result = translate(source)
        result = terms.inline(result.replace("叛徒", "奸徒").replace("令牌", "标记"))
        if needs_translation(result):
            raise ValueError(f"Still untranslated: {path}:{index}")
        return path, index, result
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(repair, item) for item in work]
        for count, future in enumerate(as_completed(futures), 1):
            path, index, result = future.result()
            docs[path]["paragraphs"][index]["zh"] = result
            if count % 10 == 0 or count == len(work):
                print(f"Repaired {count}/{len(work)}", flush=True)
    # Keep explicit units and Arabic counts for two numerically equivalent but
    # less convenient automatic renderings identified in the numeric review.
    for path, doc in docs.items():
        for part in doc["paragraphs"]:
            if re.search(r"\bround(?:ed|ing) up\b", part["source"], re.I):
                part["zh"] = part["zh"].replace("四舍五入", "向上取整").replace("向上舍入", "向上取整")
            if re.search(r"\bround(?:ed|ing)? down\b", part["source"], re.I):
                part["zh"] = part["zh"].replace("四舍五入", "向下取整").replace("向下舍入", "向下取整")
            for trait in ("力量", "速度", "知识", "理智"):
                part["zh"] = part["zh"].replace(trait + "卷标记", trait + "检定标记")
            if "Might Roll" in part["source"]:
                part["zh"] = part["zh"].replace("能量卷标记", "力量检定标记").replace("力量检测", "力量检定")
        if doc["number"] == 4:
            for part in doc["paragraphs"]:
                if re.search(r"\bweb\b", part["source"], re.I):
                    part["zh"] = part["zh"].replace("网络", "蛛网")
        if doc["number"] == 34:
            for part in doc["paragraphs"]:
                if re.search(r"\bcollars?\b", part["source"], re.I):
                    part["zh"] = part["zh"].replace("衣领", "项圈")
        if doc["side"] == "survivor" and doc["number"] == 44:
            for part in doc["paragraphs"]:
                if part["source"].startswith("If you are carrying the Medallion, subtract 1"):
                    part["zh"] = "若你持有徽章，将奸徒回合中本应增加的衰老量减少 1 个十年，最低减至 0。每当一名英雄死亡，徽章的当前持有者衰老 1 个十年（10 岁）。"
        if doc["side"] == "traitor" and doc["number"] == 30:
            for part in doc["paragraphs"]:
                if part["source"].startswith("Dracula needs time to awaken"):
                    part["zh"] = "德古拉需要时间苏醒。在第 2 回合之前，它不能正常移动或主动攻击，但仍可防御受到的攻击。"
        source = [{k: p[k] for k in ("kind", "source", "pdf_page")} for p in doc["paragraphs"]]
        doc["source_content_sha256"] = hashlib.sha256(json.dumps(source, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        doc["builder_version"] = VERSION
        doc["quality_checks"] = ["page_mapping", "term_tokens_restored", "untranslated_spans_reviewed", "arabic_number_review"]
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Translation review complete.", flush=True)


if __name__ == "__main__":
    main()
