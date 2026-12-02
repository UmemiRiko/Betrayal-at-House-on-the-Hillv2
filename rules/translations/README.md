# 中文作祟章节

`zh-CN/survivor/01.json` 至 `50.json`、`zh-CN/traitor/01.json` 至 `50.json` 共 100 份，对应本项目提供的第二版基础游戏两本英文 PDF。章节和实际 PDF 页号来自 `rules/haunts.json`；每份记录原书 SHA-256、来源页号、逐段原文、中文和生成方式。第 34、43、50 号好人章节包含两页。

译文通过 Google Translate 自动生成，并使用本地人物、房间、卡牌及游戏术语表统一名称，不宣称官方汉化，也未逐句人工审校。已检查来源摘要、页码覆盖、未替换标记、英文残留、原文阿拉伯数字及向上/向下取整；修正了识别到的 PDF 向量卡牌图标及部分数值表达。此类检查不能证明所有句子的语义准确。游戏页面明确标注自动翻译，每段可展开英文，另可查看当前获准的原书 PDF 页。

## 游玩时的访问

服务器每次按浏览器身份和当前对局选择 `/haunt/chapter` 及 `/api/haunt/chapter` 的内容。不能用查询参数指定别的阵营、剧本或玩家。第 34、43 号按原书共读好人章节并保留私密暗身份；12、31、50 号也使用好人章节。第 5、9、21、27、30 号公开转变后切换至奸徒章节。

`common_references.json` 补充基础规则的隐藏奸徒（印刷第 17–18 页）、奸徒能力、怪物及特殊攻击摘录，使用整理译文并保留逐段原文。第 34、43 号双方均获得相同引用通则，引用基础页码不会打开另一号作祟。阅读和转变策略见 [READING_POLICY.md](../READING_POLICY.md)。可运行 `python rules/build_reference_rules.py` 使用现有 pypdf 重建这些摘录，无需外部翻译服务。

目录不映射为公开静态资源，章节正文不进入日志或 SSE 快照。运行期间只读取本地文件，不调用外部翻译服务，不需要 PyMuPDF 或其他新增运行包。

## 维护与检查

在项目根目录运行：

```powershell
python rules/validate_translations.py
python -m unittest tests.test_haunt_flow -v
```

只有重新生成译文时才使用 `rules/translate_chapters.py`，它依赖作者环境中的 PyMuPDF 和外部翻译端点。它只读取公开规则 PDF 与静态目录，不读取存档、玩家身份或暗标记。生成器复用原文相同的已有段落；`rules/review_translations.py` 检查并修复英文残留和翻译占位符，再运行完整校验。重新生成会覆盖本地章节，手工校订前请保留副本。

```powershell
python rules/translate_chapters.py
python rules/review_translations.py
python rules/validate_translations.py
```
