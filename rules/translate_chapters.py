"""Build local Chinese chapters from the user-supplied public English PDFs.

Authoring tool only: uses installed PyMuPDF and an online translation endpoint.
The game runtime serves local files and never calls the translation service.
No game saves, player IDs, faction assignments or other game secrets are read.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main.catalog import Catalog

VERSION = 5
MARKER = re.compile(r"⟦\s*(\d+)\s*⟧")


def normalize(value):
    value = unicodedata.normalize("NFKC", value)
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "", value)
    return re.sub(r"\s+", " ", value).strip()


def extract_page(page):
    """Read the left column then right, preserving headings, bullets and numbers."""
    records, dropcaps = [], []
    for block_index, block in enumerate(page.get_text("dict")["blocks"]):
        for line in block.get("lines", []):
            spans = []
            has_bullet = any(s["text"].strip() in {"•", "♦", "♦ ♦", "▪"} for s in line["spans"])
            for span in line["spans"]:
                raw, size = span["text"].strip(), span["size"]
                if not raw:
                    continue
                if size >= 24:
                    if len(raw) == 1 and raw.isalpha():
                        dropcaps.append((span["bbox"], raw))
                    continue  # Decorative initial, chapter title, or huge page number.
                spans.append(span)
            if not spans:
                continue
            text = normalize("".join(span["text"] for span in spans))
            if not text or ".indd" in text or text.upper() == "HAUNT":
                continue
            x, y, _, _ = line["bbox"]
            if y > page.rect.height - 20:
                continue  # Printing timestamps below the actual chapter.
            column = 1 if x >= page.rect.width / 2 - 3 else 0
            size = max(s["size"] for s in spans)
            kind = "heading" if size >= 10 else "paragraph"
            if re.fullmatch(r"[•♦▪●\s]+", text):
                kind = "bullet"
            elif has_bullet:
                text = "• " + text.lstrip("•♦▪● ")
            if len(re.findall(r"\b(?:Speed|Might|Sanity|Knowledge)\s+\d", text)) >= 2:
                kind = "stats"
            records.append(dict(column=column, x=x, y=y, block=block_index, kind=kind, text=text))
    # PDFs often place the large initial at the end of the text stream.
    for bbox, letter in dropcaps:
        candidates = [r for r in records if abs(r["y"] - bbox[1]) < 12 and r["kind"] == "paragraph"
                      and r["x"] >= bbox[0] and r["x"] < bbox[0] + 80]
        if candidates:
            first = min(candidates, key=lambda r: (abs(r["y"] - bbox[1]), r["x"]))
            first["text"] = letter + first["text"]
    records.sort(key=lambda r: (r["column"], round(r["y"], 1), r["x"]))
    paragraphs = []
    last = None
    for record in records:
        if record["kind"] == "bullet":
            last = None
            continue
        bullet = bool(re.match(r"^[•♦▪●]|^\d+[.)]\s", record["text"]))
        same = (last and record["column"] == last["column"]
                and (record["block"] == last["block"] or paragraphs[-1]["source"][-1] not in ".!?;:。！？；：")
                and record["kind"] == last["kind"] == "paragraph" and not bullet
                and 0 <= record["y"] - last["y"] < 16)
        if same:
            previous = paragraphs[-1]["source"]
            if previous.endswith("-") and record["text"][0].islower() and previous[-2:-1].isalpha():
                paragraphs[-1]["source"] = previous[:-1] + record["text"]
            else:
                paragraphs[-1]["source"] += " " + record["text"]
        else:
            paragraphs.append(dict(kind=record["kind"], source=record["text"]))
        last = record
    return paragraphs


def glossary(catalog):
    values = {"traitor": "奸徒", "traitors": "奸徒", "haunt": "作祟", "haunts": "作祟",
              "hero": "英雄", "heroes": "英雄", "explorer": "探索者", "explorers": "探索者",
              "monster": "怪物", "monsters": "怪物", "omen": "预兆", "omens": "预兆",
              "Might": "力量", "Speed": "速度", "Knowledge": "知识", "Sanity": "理智",
              "Right Now": "立即设置", "You Win When": "你的获胜条件", "If You Win": "胜利结局",
              "Special Attack Rules": "特殊攻击规则", "Secrets of Survival": "好人规则书",
              "What You Know About the Bad Guys": "对敌方的了解", "What You Know About the Heroes": "对英雄的了解",
              "Special Movement Rules": "特殊移动规则", "Knowledge Roll": "知识检定", "Knowledge roll": "知识检定",
              "Might roll": "力量检定", "Sanity roll": "理智检定", "Speed roll": "速度检定",
              "trait roll": "属性检定", "physical damage": "身体伤害", "mental damage": "精神伤害",
              "in play": "在场", "item token": "物品标记", "monster token": "怪物标记",
              "Roll tokens": "检定标记", "roll tokens": "检定标记", "tokens": "标记", "token": "标记",
              "discard": "弃掉", "bonuses": "加成", "bonus": "加成",
              "Mummy": "木乃伊", "Sarcophagus": "石棺", "stunned": "眩晕", "Banshee": "女妖", "Die Roll": "掷骰结果",
              "Traitor’s Tome": "奸徒规则书", "Traitor's Tome": "奸徒规则书"}
    for collection in (catalog.characters, catalog.rooms, catalog.cards):
        for item in collection.values():
            values[item["name_en"]] = item["name_zh"]
    tokens = {en: f"⟪{i:04d}⟫" for i, en in enumerate(values)}
    restorations = {tokens[en]: zh for en, zh in values.items()}
    patterns = [(re.compile(r"(?<![A-Za-z])" + re.escape(en) + r"(?![A-Za-z])"), tokens[en])
                for en, zh in sorted(values.items(), key=lambda pair: -len(pair[0]))]
    # Capitalized trait names are intentional: lowercase "might" may mean "may".
    lower = [(re.compile(r"\b" + word + r"\b", re.I), tokens[word])
             for word in ("traitor", "traitors", "haunt", "haunts", "hero", "heroes", "explorer", "explorers", "monster", "monsters", "omen", "omens")]
    def apply(value):
        # The source PDF sometimes retains both a written-out number and its
        # replacement digit ("five 5") in the text layer. Preserve the digit once.
        number_words = {word: str(i) for i, word in enumerate(("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"))}
        value = re.sub(r"\b(" + "|".join(number_words) + r")\s+(\d+)\b",
                       lambda m: m[2] if number_words[m[1].lower()] == m[2] else m[0], value, flags=re.I)
        for regex, translation in patterns:
            value = regex.sub(translation, value)
        for regex, translation in lower:
            value = regex.sub(translation, value)
        return value
    def restore(value):
        by_number = {token[1:-1]: zh for token, zh in restorations.items()}
        value = re.sub(r"[⟪《〈«<\[]\s*(\d{4})\s*[⟫》〉»>\]]",
                       lambda m: by_number.get(m[1], m[0]), value)
        value = re.sub(r"(?<!\d)(0\d{3})(?!\d)", lambda m: by_number.get(m[1], m[0]), value)
        value = value.replace("绘制", "抽取")
        return value
    apply.restore = restore
    apply.inline = lambda value: restore(apply(value))
    return apply


def translate(text):
    params = urllib.parse.urlencode(dict(client="gtx", sl="en", tl="zh-CN", dt="t", q=text))
    url = "https://translate.googleapis.com/translate_a/single?" + params
    error = None
    for attempt in range(5):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=45) as response:
                data = json.load(response)
            result = "".join(segment[0] for segment in data[0] if segment[0])
            if not result.strip():
                raise ValueError("Empty translation")
            return result
        except Exception as exc:
            error = exc
            if attempt < 4:
                time.sleep(min(2 ** attempt * 2, 20))
    raise RuntimeError(f"Translation request failed: {error}")


def translate_paragraphs(paragraphs, terms):
    for begin in range(0, len(paragraphs), 1000):
        batch, length = [], 0
        # Actual chunks are limited by text size, not the page or paragraph count.
        for index in range(begin, min(begin + 1000, len(paragraphs))):
            if paragraphs[index].get("zh"):
                continue
            source = terms.inline(paragraphs[index]["source"])
            if batch and length + len(source) > 3500:
                yield batch
                batch, length = [], 0
            batch.append((index, source))
            length += len(source) + 20
        if batch:
            yield batch


def build(catalog, number, side, terms, output):
    import pymupdf
    definition = catalog.haunts[number]
    spec = definition["documents"][side]
    path = catalog.root / spec["path"]
    source_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    if source_hash != catalog.sources[spec["path"]]["sha256"]:
        raise ValueError("Source PDF changed")
    destination = output / side / f"{number:02}.json"
    if destination.exists():
        reviewed = json.loads(destination.read_text(encoding="utf-8"))
        if reviewed.get("proofreading", {}).get("scope") == "all_paragraphs":
            if reviewed.get("source_sha256") != source_hash or reviewed.get("pdf_pages") != spec["pdf_pages"]:
                raise ValueError("Proofread chapter source changed; source-aligned proofreading is required")
            return "proofread (protected)"
    with pymupdf.open(path) as doc:
        paragraphs = []
        for page_no in spec["pdf_pages"]:
            paragraphs.extend(dict(p, pdf_page=page_no) for p in extract_page(doc[page_no - 1]))
    # These card symbols are vector artwork absent from the PDF text layer.
    # Their meanings were checked against the rendered original pages.
    for part in paragraphs:
        if number == 26 and side == "traitor":
            part["source"] = part["source"].replace("with a symbol or .", "with an event or omen symbol.")
        elif number == 50 and side == "survivor":
            part["source"] = part["source"].replace("has a symbol .", "has an event, item, or omen symbol.")
        elif number == 25 and side == "survivor":
            part["source"] = part["source"].replace("room with a symbol .", "room with an event, item, or omen symbol.")
    source_content_hash = hashlib.sha256(json.dumps(paragraphs, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if destination.exists():
        old = json.loads(destination.read_text(encoding="utf-8"))
        if old.get("builder_version") == VERSION and old.get("source_content_sha256") == source_content_hash:
            return "cached"
        prior = {(p["source"], p["pdf_page"]): p["zh"] for p in old["paragraphs"]}
        for part in paragraphs:
            if (part["source"], part["pdf_page"]) in prior:
                part["zh"] = prior[part["source"], part["pdf_page"]]
    else:
        old = {}
    title_zh = old.get("title_zh") or translate(definition["title_en"])
    for batch in translate_paragraphs(paragraphs, terms):
        text = "\n\n".join(f"⟦{index:04d}⟧\n{source}" for index, source in batch)
        result = translate(text)
        matches = list(MARKER.finditer(result))
        translated = {int(match.group(1)): result[match.end():matches[i + 1].start() if i + 1 < len(matches) else None].strip()
                      for i, match in enumerate(matches)}
        for index, source in batch:
            zh = translated.get(index) or translate(source)
            paragraphs[index]["zh"] = terms.restore(zh)
            canonical = re.sub(r"[^A-Za-z ]", "", paragraphs[index]["source"]).strip().lower()
            for english, chinese in (("you win when", "获胜条件"), ("if you win", "胜利结局"),
                                      ("if you lose", "失败结局"), ("right now", "立即设置")):
                if canonical == english:
                    paragraphs[index]["zh"] = chinese
        time.sleep(.2)
    data = dict(schema_version=1, builder_version=VERSION, number=number, side=side,
                title_en=definition["title_en"], title_zh=title_zh, source_path=spec["path"],
                source_sha256=source_hash, source_content_sha256=source_content_hash, pdf_pages=spec["pdf_pages"],
                translation_method="automatic_translation_with_game_glossary", translation_provider="Google Translate",
                generated_at=datetime.now(timezone.utc).isoformat(), paragraphs=paragraphs)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(destination)
    return f"{len(paragraphs)} paragraphs"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    catalog = Catalog()
    terms = glossary(catalog)
    output = catalog.root / "rules" / "translations" / "zh-CN"
    jobs = [(n, side) for n in range(1, 51) for side in ("survivor", "traitor")]
    if args.limit:
        jobs = jobs[:args.limit]
    errors = []
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(build, catalog, n, side, terms, output): (n, side) for n, side in jobs}
        for index, future in enumerate(as_completed(futures), 1):
            n, side = futures[future]
            try:
                print(f"[{index}/{len(jobs)}] {n:02} {side}: {future.result()}", flush=True)
            except Exception as error:
                errors.append((n, side, str(error)))
                print(f"ERROR {n:02} {side}: {error}", flush=True)
    if errors:
        return 1
    print("Translation build complete.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
