# 基础版卡牌数据

| 文件 | 牌种 | 数量 |
| --- | --- | --- |
| `items.json` | 物品 | 22 |
| `omens.json` | 预兆 | 13 |
| `events.json` | 事件 | 45 |

总共 80 张，全部属于第二版基础游戏。每个文件的根对象含 `cards` 数组。

## 字段

| 字段 | 含义 |
| --- | --- |
| `id` | 每张实体牌的稳定 ID |
| `type` | `item` / `omen` / `event` |
| `name_en` / `name_zh` | 英文原名 / 本项目中文名 |
| `quantity` | 该 ID 对应牌的数量，目前均为 1 |
| `tags` | 武器、同伴、持续效果、房间标记等分类 |
| `transfer` | 桌游对交易、丢弃、偷窃的默认规则；不是应用权限控制 |
| `resolution_mode` | 均为 `manual`，供玩家读规则后操作共享桌面 |
| `rules` | 机械效果，按触发时点拆分 |
| `related_room_ids` / `related_card_ids` | 可供界面跳转的相关组件 ID |
| `initial_state` | 可选的持续状态模板，每局深拷贝 |
| `source_refs` / `source_locator` | 来源及参考图行列位置 |

`rules` 的基本单位：

```json
{
  "timing": "on_draw",
  "summary_zh": "进行知识检定。",
  "roll": {"kind": "trait", "trait": "knowledge"},
  "outcomes": [
    {"min": 4, "max": null, "effect_zh": "抽一张物品牌。"},
    {"min": 0, "max": 3, "effect_zh": "没有效果。"}
  ]
}
```

- `timing` 是供界面识别的时点标签，不是自动执行的函数。
- `roll.kind`：`trait` 单项属性、`fixed` 固定骰数、`trait_choice` 自选属性、`each_trait` 四项分别检定。
- `outcomes.min/max` 都包含端点；`max=null` 表示该值及以上。
- `trait_steps` 表示属性轨道格数；`damage.points` 表示固定伤害；`damage.dice_count` 表示伤害骰数量。其他复杂效果以 `summary_zh/effect_zh` 人工结算。
- 骰子点数为 `0/1/2`，不是普通 `1–6` 的骰子。
- `related_*` 是界面关联信息，不是自动规则引擎的完整依赖声明。

## 同名牌、预兆与持续状态

两张 `Image in the Mirror` 分别保存为 `image_in_the_mirror_give` 和 `image_in_the_mirror_receive`，效果不同，不能按英文名去重。

`omens.json` 根对象另有 `haunt_roll`：作祟前抽取预兆后，在自己的回合结束掷 6 枚骰子，结果严格小于全场已揭示预兆总数时触发。预兆上的即时检定提示按本地官方基础规则书的回合结束流程处理；作祟后继续抽预兆，但不再做作祟检定。

狗、女孩、疯汉是同伴；噬咬也不是普通可交易物品。其默认不可交易/丢弃/偷窃已记录。死亡或剧本引起的移交仍按官方通则与当前剧本人工处理。

持续事件保留到解除，房间标记保存到房间状态；不要把所有事件都在显示后无条件移除。事件与物品牌中也有“仅作祟后”“仅自己回合”等区别。

全部效果均为中文机械数据整理，省略故事性文案。特殊剧本可能覆盖这些通则；你的应用可以保留自由修改入口。
