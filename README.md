# WeChat Article Archiver Lite

一个轻量、纯粹的微信公众号**单篇文章**本地归档命令行工具。输入单篇公众号文章链接，即可自动抓取正文、将所有图片下载到本地（彻底避免微信防盗链和外链失效），并导出为适合阅读或知识库沉淀的离线文档：

- **标准 Markdown (`.md`)**：自动附带 YAML Frontmatter（标题、公众号、作者、发布时间、原文链接），图片保存为本地相对路径 `assets/...`。
- **Obsidian 专属模式 (`--obsidian`)**：使用 Obsidian 原生双链语法 `![[图片文件名]]`，同一公众号文章平铺在同一目录并共享 `assets/`，放进 Obsidian Vault 后任意移动笔记也不会断链。
- **离线 HTML (`.html`)**：保留公众号原生阅读排版与样式，离线双击即可浏览。
- **高保真 PDF (`.pdf`)**：基于本地化后的 HTML 由 Playwright Chromium 渲染并打印为 A4 PDF。

> **Lite 版定位说明**：本仓库为轻量单篇版，**不包含**抓包代理监听、剪贴板监听、本地 HTTP 服务或批量爬取队列，仅用于个人阅读收藏、学习研究与单篇内容离线备份。

---

## 一、环境要求

- **操作系统**：macOS / Windows / Linux
- **Python**：`>= 3.12`
- **浏览器（仅导出 PDF 时需要）**：
  - 若只导出 `md` / `html`，**无需任何浏览器环境**；
  - 若需导出 `pdf` 且本机未安装 Google Chrome，需下载一次 Playwright Chromium 内核（见下文）。

---

## 二、安装步骤

### 方式 A：使用 `uv`（推荐，一键锁定环境）

如尚未安装 `uv`，可参考 [uv 官方文档](https://docs.astral.sh/uv/getting-started/installation/) 安装，然后执行：

```bash
git clone https://github.com/Z-harmonic/wechat-article-archiver-lite.git
cd wechat-article-archiver-lite
uv sync
```

如需导出 **PDF**（本机已有 Google Chrome 时会自动调用；否则执行下面命令安装 Chromium）：

```bash
uv run playwright install chromium
```

> **Linux 服务器提示**：若在无桌面环境的 Linux 上生成 PDF，还需补齐系统依赖库：
> ```bash
> uv run playwright install-deps chromium
> ```

### 方式 B：使用 `pip`（传统虚拟环境）

```bash
git clone https://github.com/Z-harmonic/wechat-article-archiver-lite.git
cd wechat-article-archiver-lite
python3 -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e .

# 如需导出 PDF 且本机无 Chrome：
playwright install chromium
```

---

## 三、使用方法

*(以下示例以 `uv run wx-archive ...` 演示；如果使用 `pip` 激活了虚拟环境，直接运行 `wx-archive ...` 即可。)*

### 1. 默认导出全部格式（Markdown + HTML + PDF）
```bash
uv run wx-archive "https://mp.weixin.qq.com/s/xxxxxx"
```
默认输出到当前目录下的 `./output/`。

### 2. 导出为 Obsidian 笔记（最推荐用于个人知识库）
```bash
# 直接输出到你的 Obsidian 仓库子目录
uv run wx-archive "https://mp.weixin.qq.com/s/xxxxxx" -f md --obsidian -o "/你的Obsidian仓库路径/微信公众号"
```

### 3. 只导出某一种或几种格式
```bash
# 只导出标准 Markdown
uv run wx-archive "https://mp.weixin.qq.com/s/xxxxxx" -f md

# 只导出高保真 PDF 到指定文件夹
uv run wx-archive "https://mp.weixin.qq.com/s/xxxxxx" -f pdf -o ./pdfs

# 同时导出 Obsidian Markdown 和 PDF
uv run wx-archive "https://mp.weixin.qq.com/s/xxxxxx" -f md,pdf --obsidian
```

### 4. 覆盖重新导出 & 查看帮助
```bash
# 覆盖已存在的同名导出文件
uv run wx-archive "https://mp.weixin.qq.com/s/xxxxxx" -f md --obsidian --overwrite

# 查看完整命令行参数
uv run wx-archive --help
```

---

## 四、参数说明

| 参数 | 简写 | 说明 | 默认值 |
| --- | --- | --- | --- |
| `URL` | — | 微信公众号文章链接（需包含 `mp.weixin.qq.com`） | 必填 |
| `--format` | `-f` | 导出格式：`md`、`html`、`pdf` 或 `all`（支持逗号分隔） | `md,html,pdf` |
| `--obsidian` | — | 启用 Obsidian 模式：生成 `![[图片]]` 双链与扁平目录 | 关闭 |
| `--output` | `-o` | 导出文件的根目录路径 | `output` |
| `--overwrite` | — | 目标文件已存在时强制覆盖 | 关闭 |

---

## 五、输出目录结构

### 1. 标准模式（默认，适合独立存档）
```text
output/
└── 公众号名称/
    └── 2026-12-21_文章标题/
        ├── 文章标题.md
        ├── 文章标题.html
        ├── 文章标题.pdf
        ├── metadata.json
        └── assets/
            ├── 001_7a9d7ece.jpg
            └── 002_3f3f79d2.png
```

### 2. Obsidian 模式（`--obsidian`，适合直接放进 Obsidian Vault）
```text
output/
└── 公众号名称/
    ├── 2026-12-21_文章标题.md
    └── assets/
        ├── <文章hash>_001_7a9d7ece.jpg
        └── <文章hash>_002_3f3f79d2.png
```

导出的 Markdown 头部会自动包含 YAML Frontmatter：

```yaml
---
title: "文章标题"
account: "公众号名称"
author: "作者"
publish_time: "2026-12-21 13:43:00"
source_url: "https://mp.weixin.qq.com/s/xxxxxx"
archived_at: "2026-12-22T12:00:00+00:00"
---
```

---

## 六、常见问题（FAQ）

1. **为什么 Obsidian 打开 `.md` 提示 `"assets/xxx.jpg" could not be found`？**
   - 标准模式下，请把**包含 `.md` 和 `assets/` 的整个文章文件夹**一起放进 Obsidian 仓库（不要只复制单个 `.md` 文件）；
   - 更推荐直接加上 `--obsidian` 参数，并把 `-o` 指向你的 Obsidian 仓库目录，这样会生成全库自动匹配的 `![[图片名]]` 语法。
2. **只导 Markdown 或 HTML，可以不装 Playwright 浏览器吗？**
   - 可以。只要不导出 `pdf`（例如使用 `-f md` 或 `-f md,html`），完全不需要执行 `playwright install chromium`。
3. **遇到“触发微信环境异常验证”报错怎么办？**
   - 微信对短时间频繁请求同一 IP 会弹出验证限制。请稍等一段时间或更换网络后重试，或者先在普通浏览器中正常打开该文章完成验证。

---

## 七、运行测试

```bash
uv run pytest -v
```

---

## 开源协议与免责声明

- 本项目基于 [MIT License](LICENSE) 开源。
- 本工具仅用于个人阅读收藏、学习研究与授权内容的本地备份。使用本工具时请遵守相关法律法规与平台服务协议，尊重原作者版权，切勿用于未经授权的商业传播或大规模采集。
