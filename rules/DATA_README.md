# 第二版基础游戏数据索引

本次补充的数据均为第二版基础游戏，未混入 Widow's Walk、第三版、Legacy 或自制测试人物。

| 路径 | 内容 |
| --- | --- |
| `../character/characters.json` | 12 名人物的四项轨道、初始索引、配对颜色、年龄生日及其他事实资料 |
| `../rooms/rooms.json` | 47 个逻辑房间的楼层、门位、符号、窗户/露天标记、房间效果与分区 |
| `../rooms/tiles.json` | 45 件实体板块，包含 42 件探索牌堆板块与起始板块结构 |
| `../cards/items.json` | 22 张物品机械数据 |
| `../cards/omens.json` | 13 张预兆机械数据及第二版作祟检定约定 |
| `../cards/events.json` | 45 张事件机械数据，保留两张同名镜像牌 |
| `haunt_chart.json` | 官方 13×13 作祟查询矩阵，共 169 格，房间与预兆均关联现有 ID |
| `haunts.json` | 50 个奸徒选择器、阅读策略、双方章节的 PDF 物理页码及身份例外 |
| `extract_haunt_metadata.py` | 从用户提供的两本 PDF 重建作祟索引，需要 PyMuPDF；不属于游戏运行依赖 |
| `base_data_manifest.json` | 文件路径、数量、SHA-256、来源纠错及资料边界 |
| `data_sources.json` | 本地官方规则书与公开参考资料的来源登记 |
| `validate_data.py` | 无第三方依赖的数据完整性校验器 |
| `translations/zh-CN/` | 100 份双方章节的本地 AI 精校译文，保留逐段原文与审校摘要；说明见 `translations/README.md` |
| `translations/components.zh-CN.json` | 80 张卡牌、47 个房间的精校记录和中文字段修订，由 Catalog 加载，不改变组件机械数据或存档标识 |
| `translation_glossary.json` | 与组件名称对应的共同术语和剧本专名 |
| `ChineseRules.md` | 基础规则中文识别稿的校订版，保留 23 个页面分节；来源及校订说明见文首 |
| `translations/common_references.json` | 基础规则隐藏奸徒、奸徒能力、怪物及特殊攻击的引用摘录、整理译文与页码 |
| `READING_POLICY.md` | 隐藏身份、双方章节、引用通则及后续公开转变的授权策略 |
| `validate_translations.py` | 译文来源摘要、章节页码、残留标记与阿拉伯数字检查 |

所有 JSON 均使用 UTF-8、两空格缩进和 `schema_version`。保存游戏时引用稳定英文 `id`；中文名用于显示，不作为关联键。所有相对路径以项目根目录为基准。

## 使用原则

数据是静态组件目录。每局创建独立动态状态：当前属性索引、棋子位置、牌堆顺序、持有者、房间标记、持续事件、计数器。不要把整局状态直接写回静态目录。`initial_state` 应使用 `copy.deepcopy` 深拷贝。

中文名称为本项目统一显示名，机械效果由参考卡面重新整理，不宣称官方汉化。人物数值和房间数据采用社区资料补全，来源与已知修正均可追溯；人物个人资料、房间补充规则和组件数量已参考本地官方书。资料边界见 `base_data_manifest.json` 的 `limitations_zh`。

本项目按朋友局的自由操作方式使用这些数据。卡牌的 `transfer`、时点和结果表描述桌游规则，不要求程序把它们做成权限或硬性限制。

根据本轮需求，秘密章节、隐藏身份及怪物控制资格应由服务端按玩家筛选；普通自由编辑不应绕过这些限制。人物座次在开局随机一次并持久化，与棋盘位置、隐藏身份数字标记分别保存。

## 窗位与作祟索引

房间的 `window_edges` 已补齐。事件《尖啸狂风》《召唤》的 `target_room_filter` 分别列出目标房间及朝外窗条件；它们的露天目标名单不同。假窗通常不计效果，剧本允许的例外见当前章节及索引提示。

`haunt_chart.json` 用触发作祟时的预兆牌及其发现房间查表。`haunts.json` 的选择器涵盖揭示者、左邻、属性/年龄极值、指定角色回退、无奸徒及隐藏发牌。属性极值比较当前属性值；并列与排除规则见文件级说明。

`documents.*.pdf_pages` 为从 1 开始的实际 PDF 页号。多数章节一页，第 34、43、50 号好人章节各两页；需按完整章节提供，不能截掉第二页。第 34、43 号的奸徒也读好人章节，第 9 号转变后才读奸徒章节。当前索引不包含自动怪物数值模板或全部剧本行动引擎。

重建索引时运行 `python rules/extract_haunt_metadata.py`，随后运行 `python rules/validate_data.py`。生成器要求当前两本官方 PDF 的结构不变，并将提取的查询矩阵与人工看图转录的 169 格结果逐一对照；不应使用旧的临时规则书文本代替当前 PDF。

## 校验

在项目根目录运行：

```powershell
python rules/validate_data.py
```

校验数量、唯一 ID、人物轨道及初始值、配对、跨文件引用、房间和板块的一一归属、基础版楼层、检定结果区间、来源定位及文件摘要。如果临时参考文件 `tmp/research/character-room-card-data.js` 仍存在，还会独立对照人物全部 48 条轨道及 80 张基础卡牌名单；不会执行该 JS。

修改 JSON 后若只有摘要不一致，在确认数据修改正确后运行：

```powershell
python rules/validate_data.py --refresh-hashes
```

这会在其他内容校验通过后刷新清单中的摘要。校验通过仅表示数据结构及这些核对项一致，不等于自动证明每条桌游规则无歧义；游戏内争议仍以当前官方剧本和规则为准。
