# WorkPulse 首发渠道与可直接使用的文案

项目入口：https://github.com/t963891881-cell/WorkPulse

作者介绍：用 AI 做些实用小工具，分享出来，和大家一起改进。

下面是待发布草稿，本次没有替你在社区发帖。所有入口只使用 GitHub，不带官网、微信或商业授权引流。各平台的广告、外链和自荐要求，以发帖时的规则为准。

## 发布顺序与渠道

先选 Linux Do 或 V2EX 中自己已有参与基础的一个社区，收集问题并修正 README；再发即刻、小红书；安装流程稳定后投开源周刊，英文演示同步 X。先跑通一个渠道，不用同一天群发。

1. **Linux Do**：https://linux.do/ 。讲开源实现、数据流、免费边界和部署反馈。按社区当时允许的分类自荐。
2. **V2EX 创造节点**：https://www.v2ex.com/go/create 。讲为什么做、实现取舍、已知不足，少写营销口号。
3. **即刻**：https://web.okjike.com/ 。用产品截图和短文字聊一个具体问题，邀请场景反馈。
4. **小红书**：https://www.xiaohongshu.com/ 。先展示“想不起做了什么”的痛点与日报效果，再说明需要电脑自部署；按平台规则提供项目名或 GitHub 入口。
5. **开源周刊**：阮一峰科技爱好者周刊 https://github.com/ruanyf/weekly/issues 与 HelloGitHub https://hellogithub.com/ 。分别查看投稿要求，提供一句话介绍、真实截图、运行步骤与协议。两者是不同投稿入口，不保证收录。
6. **X**：https://x.com/ 。使用英文短帖与直观演示，主帖先讲结果和使用边界。

## Linux Do 文案

**标题：开源了一个工作记录与日报工具：Mac / Windows 客户端，Python + SQLite 自部署**

忙完一天，写日报时反而想不起改过哪些文件、推进过哪些事。我做了 WorkPulse（脉），把电脑上的工作线索整理成时间线，再生成日报，现已免费开源。

目前包含 Python 服务端、macOS / Windows 客户端、团队看板和员工日报核对页。服务端使用标准库与 SQLite，不填模型 Key 也能用规则整理；有需要再接兼容 OpenAI 的模型接口。

没有激活码、试用倒计时或付费解锁，协议是 AGPL-3.0-or-later。自部署软件免费，自己的服务器和模型调用费另算。目前是单管理员版本，多管理员分权、SSO 和群机器人推送还没实现。

数据流提前说清：OCR 原图留在员工电脑上，提取文字、文件路径和窗口线索会同步到自己的服务端；配置外部模型后，整理过的文字会发给该接口。新部署默认开 OCR、日报直接发布，可以在设置中调整。员工核对不阻止时间线同步，核对超时会自动发布。

README 有合成数据演示与接入步骤。欢迎试跑后告诉我哪里卡住，或现在的日报缺了什么。报错和截图记得先去掉个人资料。

代码：https://github.com/t963891881-cell/WorkPulse

## V2EX 文案

**标题：做了一个可自部署的工作时间线和日报工具，免费开源，求使用反馈**

WorkPulse（脉）会记录电脑上的窗口线索、浏览器活动与指定目录的文件变动，用这些线索整理时间线和日报。

服务端是 Python 标准库 + SQLite，提供 Mac / Windows 客户端源码。没配置模型时使用规则整理，模型接入走兼容 OpenAI 的接口。既可直接发布日报，也可打开员工核对模式。

免费开源，AGPL-3.0-or-later，没有激活或试用到期。当前只有一个管理员账号，还没做分级权限、IM 推送和自动升级，也没有大团队压测结论。

隐私边界：原图和原文件不上传，但提取文字、标题、路径会传到自己的服务端，管理员可见；外部模型会接收整理后的文字。核对模式不等于上传前审批。README 把默认设置与这些边界都列出来了。

仓库：https://github.com/t963891881-cell/WorkPulse

想听听两类反馈：第一次安装哪一步最容易卡住，以及生成的日报是否能帮你找回具体工作。不要贴真实工作内容或令牌。

## 即刻文案

**配图：团队总览 + 单人日报，标注“演示数据”**

忙了一天，写日报时却只记得“今天一直在忙”。

做了个小工具 WorkPulse：把电脑上的文件改动和工作线索整理成时间线，再生成日报。Mac / Windows 客户端 + 自部署后台，已经免费开源。

没模型 Key 也能用规则整理；接模型后再做文字归纳。软件免费，自己的模型和部署成本另算。

目前是早期单管理员版本。文字线索会同步到自己的后台，数据流和默认设置都写在 README 里。

如果是你用，会更关心“今天做了什么”，还是“某件事上次推进到哪了”？

GitHub：https://github.com/t963891881-cell/WorkPulse

## 小红书文案

**封面文字：忙了一天，日报却不知道写什么**

**标题：把电脑上的工作线索，整理成一份能核对的日报**

有时不是没干活，是下班时想不起今天到底改了哪些文件、推进了哪些事。

我做了一个叫 WorkPulse（脉）的小工具：

① 记录文件改动与电脑上的工作线索；
② 整理时间线，再生成日报；
③ 个人或小团队都可以自己部署使用。

已经免费开源，没有试用到期，也不用找作者要激活码。Mac / Windows 有客户端源码，后台需要自己部署；目前还不是下载就用的手机 App。

不填模型 Key 也能整理，使用外部模型时，调用费由使用者承担。图里是演示数据。文字记录会同步到自己的后台，使用前要看清 README 的采集说明。

GitHub 搜索：t963891881-cell / WorkPulse

如果让你每天少补一件事，你最想省掉哪一项？

#开源工具 #工作日报 #AI工具 #效率工具

**配图顺序**：痛点标题 → 合成数据的时间线 / 日报截图 → “源码免费，自部署，模型费用自理”。不要用真实员工记录做宣传图。

## 开源周刊投稿文案

**项目名称：WorkPulse（脉）**

**一句话介绍：** 免费开源的工作时间线与 AI 日报工具，提供 macOS / Windows 客户端，Python + SQLite 服务端支持自部署。

**主要特点：**

- 从窗口线索、浏览器活动、文件变化整理工作记录，支持规则整理和兼容 OpenAI 的模型接口。
- 提供团队看板、员工日报核对和离线 / 暂停 / 权限缺口展示。
- AGPL-3.0-or-later，无试用到期或付费解锁，当前为单管理员版本。

**使用边界：** 文字证据会同步到自建服务端；外部模型会接收整理后的文字。核对模式有超时自动发布。详细默认值、部署命令见 README。

**仓库：** https://github.com/t963891881-cell/WorkPulse

**中文说明：** https://github.com/t963891881-cell/WorkPulse/blob/main/README_ZH.md

**演示截图：** 仓库内 `docs/images/overview.png`、`docs/images/report.png`，均为虚构演示数据。

## X 英文文案

**主帖：**

Worked all day, then forgot what to put in your daily report?

I built WorkPulse to turn desktop work signals into a timeline and daily report.

Free & open source. macOS / Windows agent source, Python + SQLite server. Self-host it; no model key required for rule-based reports.

https://github.com/t963891881-cell/WorkPulse

**跟帖补充：**

Early single-admin version, licensed AGPL-3.0-or-later. No paid unlocks; you cover hosting and external model costs.

Extracted text syncs to your server. Configured model APIs receive compacted evidence. Review mode has auto-publish deadlines. Collection defaults and limitations are documented in the README.

Feedback on setup and report usefulness is welcome.

## 30 秒演示素材结构

- **0–5 秒**：字幕“忙了一天，日报不知道写什么”，展示合成数据，不展示私人桌面。
- **5–12 秒**：打开团队总览，选一个虚构成员，展示文件变化和缺口状态。
- **12–22 秒**：打开单人日报，展示从具体线索到日报的结果；界面若为规则整理，不标成模型生成。
- **22–30 秒**：展示“免费开源 / 自部署 / 模型费用自理”与 GitHub 地址。

这是录屏脚本，不是已经拍摄完成的视频。仓库现有截图可先用于图文首发。

## 第二波复盘怎么写

有真实反馈后再写复盘，顺序为“为什么做 → 怎么做 → 踩了什么坑 → 得到了什么可核实的结果 → 下一步改什么”。

可以用标题《把 WorkPulse 开源后，我收到的第一批真实反馈》，并补实际时间、反馈与修正记录。未测得的用户量、节省时间、收入与开发天数都不写。让转发者能直接拿到一句话介绍、合成数据截图、GitHub 链接和能力边界，比承诺一定能爆更有用。
