# 反馈回归

这份交付的原 `tests/` 目录没有保留测试源码，本轮新增以下可运行测试，并将测试目录纳入版本跟踪，避免后续版本漏带。

```powershell
python -m unittest discover -v
python rules/validate_data.py
python rules/validate_translations.py
```

23 项后端测试覆盖三类发牌、接收者弹窗元数据、事件效果广播、私人待结算权限、三类退牌、预兆计数和待检定清理、所有退牌入口一致性、结算倒序及重启、掷骰统一记录、隐形奸徒骰子保密、重复请求去重、房间归还保护、3/8 人整轮、怪物阶段、死亡跳过、旧存档迁移及双奖励发牌。

另有 `test_translation_proofreading.py` 的 6 项精校回归，合计 29 项：检查全部章节和组件审校覆盖、原文／译文摘要及规范名，确保中文字段加载不改变机械字段或存档标识，并验证第 31、50 号段落和表格、第 17 号阵营阅读权限、第 34 号隐藏身份的共读正文与本人身份。全部使用现有依赖及 Python 标准库。

`test_expanded_players.py` 增加 5 项人数开关回归，当前合计 34 项：默认六人及双面互斥、勾选后少于七人也可选双面、十二人选完全部角色并开局／恢复／重新开局、第十三人旁观，以及关闭开关前的角色与人数检查。

`python -m tests.live_preview` 启动八人临时对局，端口 5056。每个玩家的恢复码是 `preview-p0` 至 `preview-p7`。该服务只使用独立临时存档；不会读取或写入 `data/runtime`。

在独立无头 Edge 的 CDP 端口 9223 可用时，运行 `node tests/feedback_smoke.mjs`。该脚本使用隔离的浏览器上下文检查全部 11 项反馈，包含接收者弹窗、公屏完整牌面、二次确认及取消、已结算排序、三类放回按钮、预兆退回、单一掷骰/操作记录、八人栏无内部滚动、独立详情滚动、房间归还、跨楼层居中、整轮计数、桌面/手机和刷新。脚本会操作临时对局，只能用于该测试服务，不适用于真实游戏。

截图在 `tmp/feedback-desktop.png` 和 `tmp/feedback-mobile.png`。不需要 npm 包；后端使用已有 Flask、waitress、pypdf 和 Python 标准库。
