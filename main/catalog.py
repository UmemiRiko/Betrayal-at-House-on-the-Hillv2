import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Catalog:
    def __init__(self, root=ROOT):
        self.root = Path(root)
        manifest = self.read("rules/base_data_manifest.json")
        self.raw = {}
        hashes = []
        for entry in manifest["catalogs"]:
            raw = (self.root / entry["path"]).read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest != entry["sha256"]:
                raise ValueError(f"组件摘要不匹配：{entry['path']}；请先运行数据校验")
            self.raw[entry["path"]] = json.loads(raw.decode("utf-8-sig"))
            hashes.append(digest)
        self.fingerprint = hashlib.sha256("".join(hashes).encode()).hexdigest()
        self.characters = self.index("character/characters.json", "characters")
        self.rooms = self.index("rooms/rooms.json", "rooms")
        self.tiles = self.index("rooms/tiles.json", "tiles")
        self.cards = {}
        for name in ("items", "omens", "events"):
            self.cards.update(self.index(f"cards/{name}.json", "cards"))
        self.chart = {r["room_id"]: r["haunts_by_omen"]
                      for r in self.raw["rules/haunt_chart.json"]["rows"]}
        self.haunts = {h["number"]: h for h in self.raw["rules/haunts.json"]["haunts"]}
        self.sources = {s["path"]: s for s in self.read("rules/data_sources.json")["sources"]
                        if "path" in s}
        from .localization import apply_component_translations
        self.translation_review = apply_component_translations(self)

    def read(self, relative):
        return json.loads((self.root / relative).read_text(encoding="utf-8-sig"))

    def source_path(self, relative):
        """Accept the supplied rulebooks in rules/ or the project root.

        Only manifest-listed PDFs can use this fallback. Callers still verify
        their recorded SHA-256 before reading or serving any content.
        """
        path = self.root / relative
        if path.is_file():
            return path
        if relative in self.sources and path.suffix.lower() == ".pdf":
            alternate = self.root / path.name
            if alternate.is_file():
                return alternate
        return path

    def index(self, filename, key):
        return {r["id"]: r for r in self.raw[filename][key]}

    def public(self):
        def clean(value):
            if isinstance(value, dict):
                return {k: clean(v) for k, v in value.items()
                        if k not in {"source_refs", "source_locator", "verification"}}
            if isinstance(value, list):
                return [clean(v) for v in value]
            return value
        from .geometry import SAFE_HOUSE_DEFINITION
        rooms = {**self.rooms, "safe_house": SAFE_HOUSE_DEFINITION}
        return {"characters": clean(self.characters), "rooms": clean(rooms),
                "tiles": clean(self.tiles), "cards": clean(self.cards)}
