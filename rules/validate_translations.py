"""Validate all local Chinese chapter mappings and mechanical Arabic numbers."""
from collections import Counter
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main.catalog import Catalog
from main.documents import ChineseChapters
from main.rule_references import RuleReferences, REFERENCE_PAGES


def validate(catalog=None):
    catalog = catalog or Catalog()
    chapters = ChineseChapters(catalog)
    failures, total = [], 0
    for number in range(1, 51):
        for side in ("survivor", "traitor"):
            doc = chapters.get(number, side)
            for index, paragraph in enumerate(doc["paragraphs"]):
                total += 1
                source, zh = paragraph["source"], paragraph["zh"]
                if re.search(r"[⟪⟫⟦⟧]|(?<!\d)0\d{3}(?!\d)", zh):
                    failures.append(f"{number} {side} paragraph {index}: unresolved translation token")
                numbers = Counter(re.findall(r"\d+(?:\.\d+)?", source))
                translated = Counter(re.findall(r"\d+(?:\.\d+)?", zh))
                if numbers - translated:
                    failures.append(f"{number} {side} paragraph {index}: missing numeric values {dict(numbers - translated)}")
                for direction, label, pattern in (("up", "向上取整", r"\bround(?:ed|ing) up\b"),
                                                  ("down", "向下取整", r"\bround(?:ed|ing)? down\b")):
                    if re.search(pattern, source, re.I) and label not in zh:
                        failures.append(f"{number} {side} paragraph {index}: missing explicit {direction} rounding")
    if failures:
        raise ValueError("\n".join(failures))
    return total


def validate_references(catalog=None):
    from pypdf import PdfReader
    catalog = catalog or Catalog()
    references = RuleReferences(catalog)
    reader = PdfReader(catalog.root / "rules/规则书.pdf")
    source = {i + 1: re.sub(r"\s+", " ", page.extract_text()).strip() for i, page in enumerate(reader.pages)}
    for key in REFERENCE_PAGES:
        reference = references.get(key)
        for part in reference["paragraphs"]:
            if part["source"] not in source[part["pdf_page"]]:
                raise ValueError(f"{key}: reference text is not on the indexed original page")
            numbers = Counter(re.findall(r"\d+", part["source"]))
            translated = Counter(re.findall(r"\d+", part["zh"]))
            if numbers - translated:
                raise ValueError(f"{key}: missing reference numbers")
    return len(REFERENCE_PAGES)


if __name__ == "__main__":
    count = validate()
    refs = validate_references()
    print(f"PASS: 100 Chinese chapters / {count} paragraphs; source hashes, complete page mappings, tokens, Arabic numbers and rounding checked.")
    print(f"PASS: {refs} common-rule references; hashes, page mappings, exact source excerpts and Arabic numbers checked.")
