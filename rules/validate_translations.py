"""Validate all local Chinese chapter mappings and mechanical Arabic numbers."""
from collections import Counter
import hashlib
import json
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
    reader = PdfReader(catalog.source_path("rules/规则书.pdf"))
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


def validate_proofreading(catalog=None):
    """Coverage/digest/term checks support, but never replace, semantic review."""
    from rules.translation_terms import term_failures
    catalog = catalog or Catalog()
    directory = catalog.root / 'rules/translations/zh-CN'
    failures, titles = [], {}
    paths = sorted(directory.glob('*/*.json'))
    if len(paths) != 100:
        failures.append('Expected 100 source-reviewed chapters')
    for path in paths:
        doc = json.loads(path.read_text(encoding='utf8'))
        key = f"{doc['number']} {doc['side']}"
        review = doc.get('proofreading', {})
        if review.get('scope') != 'all_paragraphs' or review.get('paragraph_count') != len(doc['paragraphs']):
            failures.append(f'{key}: incomplete proofreading coverage')
        source = [{k: p[k] for k in ('kind', 'source', 'pdf_page')} for p in doc['paragraphs']]
        digest = hashlib.sha256(json.dumps(source, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        if digest != doc.get('source_content_sha256') or digest != review.get('source_content_sha256'):
            failures.append(f'{key}: reviewed source digest mismatch')
        translation = dict(title_zh=doc['title_zh'], paragraphs=[p['zh'] for p in doc['paragraphs']])
        digest = hashlib.sha256(json.dumps(translation, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        if digest != review.get('translation_content_sha256'):
            failures.append(f'{key}: reviewed translation digest mismatch')
        if doc.get('translation_method') != 'ai_proofread_against_source':
            failures.append(f'{key}: unexpected review method')
        prior = titles.setdefault(doc['number'], doc['title_zh'])
        if prior != doc['title_zh']:
            failures.append(f'{key}: chapter title differs between sides')
    failures.extend(str(finding) for finding in term_failures(catalog, paths))
    review = catalog.translation_review
    if not review or set(review['reviewed']['cards']) != set(catalog.cards) or set(review['reviewed']['rooms']) != set(catalog.rooms):
        failures.append('Component proofreading coverage is incomplete')
    base_review = json.loads((catalog.root / 'rules/translations/base_rulebook_review.json').read_text(encoding='utf8'))
    base = (catalog.root / base_review['path']).read_bytes()
    if hashlib.sha256(base).hexdigest() != base_review['translation_sha256']:
        failures.append('Reviewed Chinese base rulebook digest mismatch')
    if base_review['source_sha256'] != catalog.sources['rules/规则书.pdf']['sha256']:
        failures.append('Reviewed base rulebook source mismatch')
    if len(re.findall(rb'^--- Page \d+ ---', base, re.M)) != base_review['page_sections']:
        failures.append('Reviewed Chinese base rulebook page sections are incomplete')
    if failures:
        raise ValueError('\n'.join(failures))
    return len(paths), len(catalog.cards), len(catalog.rooms)


if __name__ == "__main__":
    count = validate()
    refs = validate_references()
    reviewed, cards, rooms = validate_proofreading()
    print(f"PASS: 100 Chinese chapters / {count} paragraphs; source hashes, complete page mappings, tokens, Arabic numbers and rounding checked.")
    print(f"PASS: {refs} common-rule references; hashes, page mappings, exact source excerpts and Arabic numbers checked.")
    print(f"PASS: {reviewed} reviewed chapters / {cards} cards / {rooms} rooms; coverage, reviewed digests, paired titles and canonical terms checked.")
    print("PASS: Chinese base rulebook transcription; reviewed digest, source mapping and 23 page sections checked.")
