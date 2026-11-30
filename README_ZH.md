# WorkPulse（脉）— 免费开源的工作记录与 AI 日报助手

[English](README.md) | **简体中文** | [反馈问题](https://github.com/t963891881-cell/WorkPulse/issues)

**忙了一天，写日报时却想不起具体做了什么？** WorkPulse 从电脑上的工作线索整理时间线和日报，帮个人与小团队找回文件改动、查阅内容和推进事项。

服务端、macOS 与 Windows 客户端源码均免费开放。**没有激活码、试用倒计时或付费解锁流程，也没有代码设置的员工人数上限。** 当前是单管理员架构；大团队承载能力未经压测，不代表无限容量。

> 软件免费自部署。服务器和外部模型调用费由使用者自己承担；不填模型 Key 也能用规则整理日报。协议为 **AGPL-3.0-or-later**，免费不代表没有开源义务，详见 [LICENSE](LICENSE)。

## 先看效果

下图为英文界面，使用仓库内的虚构演示数据。

![团队总览：状态、工作事件与日报入口](docs/images/overview.png)

![单人日报：文件产出、工作过程与记录缺口](docs/images/report.png)

## 现在能做什么

- **支持简体中文和英文**：管理后台和员工核对页都可以切换语言。新生成日报的语言在「策略与 AI 配置」里单独设置。
- **记录工作线索**：窗口标题、可读取的窗口文字、浏览器访问线索、指定目录的文件变化和可提取文字。
- **整理日报**：不填 Key 使用规则抽取；接入兼容 OpenAI Chat Completions 的模型地址与 Key 后，使用模型整理。
- **两种提交方式**：直接发布，或员工先核对日报再确认。核对模式有超时自动发布机制，默认期限为 90 分钟。
- **显示记录缺口**：展示离线、暂停、权限不足等状态，帮助判断记录覆盖程度。
- **自己部署**：Python 标准库 + SQLite 服务端，无必需的第三方 Python 包；支持 Docker。

当前不包含多管理员分权、SSO、内置飞书/企微/钉钉推送、官方签名安装包或自动升级。它们不是付费解锁项。

## 本地体验

准备 Git 与 Python 3.10+。macOS / Linux 使用 `python3`；Windows 通常使用 `python`。

```bash
git clone https://github.com/t963891881-cell/WorkPulse.git
cd WorkPulse
python3 scripts/seed_demo.py --data-dir ./.demo-data
python3 -m server --host 127.0.0.1 --port 8787 --data-dir ./.demo-data
```

打开 <http://127.0.0.1:8787>，演示账号为 `admin` / `workpulse123`。生成脚本会重建指定的演示目录，**不要指向已有正式数据**。演示只启动后台，不会在电脑上安装采集客户端。

Windows 若提示缺少 `Asia/Shanghai` 时区数据，运行 `python -m pip install tzdata` 后重试。

## 正式使用与客户端接入

正式使用不运行演示生成脚本。使用独立的数据目录：

```bash
python3 -m server --host 127.0.0.1 --port 8787 --data-dir ./data
```

首次访问后台创建管理员。也可使用 `docker compose up -d`，再访问宿主机的 8787 端口初始化。远程接入前配置 HTTPS 与服务公网地址；详见 [部署与数据说明](docs/DEPLOYMENT_ZH.md)。

后台新增员工，复制生成的邀请码，在**员工电脑的仓库目录**运行对应命令：

macOS（需 macOS 14+ 与 Xcode 命令行工具）：

```bash
python3 agent/macos/install_mac.py --server https://YOUR_SERVER --code YOUR_INVITE_CODE
```

Windows（PowerShell）：

```powershell
python agent/windows/install_win.py --server https://YOUR_SERVER --code YOUR_INVITE_CODE
```

安装程序展示采集告知书，并配置后台启动。macOS 需要系统授予辅助功能 / 屏幕录制权限。也可以使用后台生成的下载安装脚本。

## 数据会到哪里

- **原始截图与文件**：截图在员工电脑上用于 OCR，按 24 小时保留策略清理；原工作文件不上传。
- **文字与工作线索**：提取文字、窗口标题、文件路径等会同步到自己的服务端，管理员可以查看。内置脱敏不能保证识别所有敏感内容。
- **外部模型**：接入模型后，服务端将整理后的文字证据发送给所配置的模型服务；需要留在内网时，使用本地模型接口。
- **当前默认值**：新部署默认开启截图 OCR，工作时段限制默认关闭，日报默认直接发布。请先在「策略与 AI 配置」中按团队约定调整。
- **核对页的边界**：员工核对影响日报提交状态，不阻止原始文字线索同步；管理员仍可查看时间线和日报草稿，超时也会自动发布。

## 测试与参与

```bash
python3 -m unittest discover -s tests -v
```

欢迎通过 [Issues](https://github.com/t963891881-cell/WorkPulse/issues) 提交使用场景、系统版本和脱敏后的报错。不要公开真实日报、员工令牌或模型 Key。

感谢 [LINUX DO 社区](https://linux.do/) 提供分享和讨论开源项目的空间。

## 关于作者

用 AI 做些实用小工具，分享出来，和大家一起改进。
