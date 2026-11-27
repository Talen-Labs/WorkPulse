# WorkPulse（脉）— 开源透明的团队 AI 日报助手

[English](README.md) | [简体中文](README_ZH.md) | [官方网站](https://jjr.youbanghulian.com.cn/workpulse/)

WorkPulse（脉）是一款开源、自部署、隐私可控的 **跨平台（macOS + Windows）团队工作记录与 AI 日报助手**。

它不做偷拍式监控，只在工作时段记录高信号的文件改动与工作上下文；下班前由 AI 自动汇总成结构化日报，支持**员工先核对、删改并确认提交**，再同步至团队管理看板。

> **官方网站与版本介绍：** [https://jjr.youbanghulian.com.cn/workpulse/](https://jjr.youbanghulian.com.cn/workpulse/)

---

## 核心特性

1. **透明可控，员工先审阅**：支持一键暂停采集；员工通过独立核对页审阅当日时间线与 AI 日报草稿，确认后才发布给管理者。
2. **默认不录屏、不传隐私截图**：仅采集必要的窗口标题元信息与指定工作目录的文件变化摘要。
3. **如实标注状态与缺口**：自动记录心跳离线时长、暂停分钟数、权限缺失及低信号时段，绝不脑补编造工作成果。
4. **Python 零外部依赖自部署**：服务端仅使用 Python >= 3.10 标准库与 SQLite，开箱即用，数据完全留在你自己的服务器上。
5. **灵活接入大模型**：原生支持 DeepSeek、火山引擎方舟（AgentPlan）、OpenAI 等兼容接口；未配置 Key 时也可使用内置结构化抽取引擎运行。

---

## 界面预览

### 团队总览看板
![团队总览看板](docs/images/overview.png)

### 单人聚焦 AI 结构化日报
![单人聚焦日报](docs/images/report.png)

---

## 3 分钟本地体验

仅需 Python 3.10+（支持 macOS / Linux / Windows）：

```bash
git clone https://github.com/t963891881-cell/WorkPulse.git
cd WorkPulse

# 1. 生成演示团队数据
python3 scripts/seed_demo.py --data-dir ./.local-data

# 2. 启动服务端（无第三方依赖）
python3 -m server --host 127.0.0.1 --port 8787 --data-dir ./.local-data
```

浏览器打开 `http://127.0.0.1:8787`，使用演示管理员账号（`admin` / `workpulse123`）登录体验。

### Docker Compose 启动

```bash
git clone https://github.com/t963891881-cell/WorkPulse.git
cd WorkPulse
docker compose up -d
```

---

## 客户端接入（macOS / Windows）

在后台「设置 / 团队成员」新增员工后，在员工电脑执行一行命令行即可接入后台服务：

```bash
python3 -m agent install \
  --server http://YOUR_SERVER:8787 \
  --token YOUR_INGEST_TOKEN \
  --employee-name "张三" \
  --work-dirs ~/Projects
```

- **macOS (`agent/macos/Sensor.swift`)**：原生 Swift 传感器 + LaunchAgent 后台自启。
- **Windows (`agent/windows/win_sensor.py`)**：内置 `ctypes` 前台窗口探测 + 目录变更监听 + 计划任务自启。
- **员工独立核对页**：员工访问专属链接 `/review?token=...` 即可核对并确认今日日报。

---

## 测试校验

```bash
python3 -m compileall -q server agent scripts tests
python3 -m unittest discover -s tests -v
```

---

## 开源协议

本项目基于 **GNU Affero General Public License v3.0 (AGPL-3.0)** 协议开源，详见 [LICENSE](LICENSE)。
