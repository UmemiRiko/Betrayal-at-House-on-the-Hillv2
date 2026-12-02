# 基础版人物数据

`characters.json` 使用 UTF-8 JSON，包含第二版基础游戏的 12 名人物。

## 字段

| 字段 | 含义 |
| --- | --- |
| `id` | 稳定英文 ID，用于存档和引用 |
| `name_en` / `name_zh` | 原版英文名 / 本项目中文显示名 |
| `color` | 棋子颜色；同色两人是同一张人物面板的两面 |
| `paired_character_id` | 同一实体人物面板的另一面 |
| `age` / `birthday` | 印刷年龄、生日月日；不根据实际年份计算年龄 |
| `height_inches` / `weight_lb` | 身高英寸、体重磅 |
| `hobbies_en` | 官方附录中的爱好，部分剧本会引用 |
| `traits` | `speed` 速度、`might` 力量、`sanity` 理智、`knowledge` 知识 |
| `source_refs` | 来源 ID，详见 `../rules/data_sources.json` |

每项属性包含 `track`、`start_index`、`start_value`。

- `track` 长度固定为 9，索引 `0` 的数值 `0` 是骷髅占位。
- 活着时的八个属性格是索引 `1` 至 `8`。
- `start_index` 是绿色初始格位置，`start_value = track[start_index]`。
- 增加/减少属性时移动索引，而不是直接对显示数值加减；重复数值仍是不同格。
- 每局存档保存各项属性的当前索引，静态人物资料保持不变。

```python
import json
from pathlib import Path

data = json.loads(Path("character/characters.json").read_text(encoding="utf-8"))
characters = {row["id"]: row for row in data["characters"]}
brandon = characters["brandon_jaspers"]
initial_indices = {key: value["start_index"] for key, value in brandon["traits"].items()}
```

年龄、生日、身高、体重和爱好已用本地官方人物附录校对；属性轨道按公开社区结构化资料录入并自动逐项对照。尚未取得十二张官方人物面板原件逐张复核。中文名为项目显示名。
