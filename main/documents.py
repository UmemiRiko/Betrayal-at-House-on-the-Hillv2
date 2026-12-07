import hashlib
import json
from copy import deepcopy
from io import BytesIO
from threading import Lock
from .errors import require


class Chapters:
    def __init__(self, catalog):
        self.catalog = catalog
        self.cache = {}
        self.lock = Lock()

    def extract(self, relative_path, pages):
        from pypdf import PdfReader, PdfWriter
        # Paths and page lists come exclusively from the checked server catalog.
        with self.lock:
            raw = self.catalog.source_path(relative_path).read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            require(digest == self.catalog.sources[relative_path]["sha256"], "规则 PDF 摘要已改变，请核对章节索引", 500)
            key = (digest, tuple(pages))
            if key not in self.cache:
                reader, writer = PdfReader(BytesIO(raw)), PdfWriter()
                require(all(type(p) is int and 1 <= p <= len(reader.pages) for p in pages), "章节页码无效", 500)
                for page in pages:
                    writer.add_page(reader.pages[page - 1], excluded_keys=("/Annots", "/AA", "/B", "/PresSteps"))
                buffer = BytesIO()
                writer.write(buffer)
                result = buffer.getvalue()
                check = PdfReader(BytesIO(result))
                require(len(check.pages) == len(pages), "章节裁切校验失败", 500)
                require(not check.attachments and not check.outline, "章节包含意外附件或目录", 500)
                self.cache[key] = result
            return self.cache[key]


class ChineseChapters:
    """Private local translations. Authorization must precede every read/cache hit."""
    def __init__(self, catalog):
        self.catalog = catalog
        self.directory = catalog.root / "rules" / "translations" / "zh-CN"
        self.cache = {}
        self.source_hashes = {}
        self.lock = Lock()

    def get(self, number, side):
        require(number in self.catalog.haunts and side in ("survivor", "traitor"), "当前章节无效", 403)
        spec = self.catalog.haunts[number]["documents"][side]
        path = self.directory / side / f"{number:02}.json"
        with self.lock:
            require(path.is_file(), "当前中文章节尚不可用，请核对本地译文文件", 503)
            source = self.catalog.source_path(spec["path"])
            source_stat = source.stat()
            signature = (source_stat.st_mtime_ns, source_stat.st_size)
            if self.source_hashes.get(spec["path"], (None,))[0] != signature:
                actual = hashlib.sha256(source.read_bytes()).hexdigest()
                require(actual == self.catalog.sources[spec["path"]]["sha256"], "规则原书已改变，请重新核对中文章节", 500)
                self.source_hashes[spec["path"]] = (signature, actual)
            stat = path.stat()
            key = (number, side, stat.st_mtime_ns, stat.st_size)
            if key not in self.cache:
                data = json.loads(path.read_text(encoding="utf-8"))
                require(data.get("schema_version") == 1 and data.get("number") == number and data.get("side") == side,
                        "中文章节身份索引不匹配", 500)
                require(data.get("source_sha256") == self.catalog.sources[spec["path"]]["sha256"]
                        and data.get("pdf_pages") == spec["pdf_pages"], "中文章节与原页不匹配", 500)
                paragraphs = data.get("paragraphs")
                require(isinstance(paragraphs, list) and paragraphs
                        and all(isinstance(p, dict) and isinstance(p.get("zh"), str) and p["zh"].strip()
                                and isinstance(p.get("source"), str) and p["source"].strip()
                                and p.get("pdf_page") in spec["pdf_pages"] for p in paragraphs), "中文章节内容不完整", 500)
                require({p["pdf_page"] for p in paragraphs} == set(spec["pdf_pages"]), "中文章节有缺页", 500)
                self.cache[key] = {field: data[field] for field in
                                   ("number", "side", "title_zh", "title_en", "pdf_pages", "translation_method", "paragraphs")}
            return deepcopy(self.cache[key])
