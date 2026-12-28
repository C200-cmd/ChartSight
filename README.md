# ChartSight

**科研论文图表「CV 精确校准 + 语义还原」数据提取与无障碍工作台**
*Hybrid Verifiable Scientific Chart Digitization, Reproducible Code Export & STEM Accessibility Workbench*

[![Version](https://img.shields.io/badge/version-2.0.0-1D4ED8.svg)](#)
[![Backend Tests](https://img.shields.io/badge/backend%20pytest-84%20passed-047857.svg)](#实测精度与盲测基准)
[![Frontend Tests](https://img.shields.io/badge/frontend%20vitest-30%20passed-047857.svg)](#实测精度与盲测基准)
[![License: MIT](https://img.shields.io/badge/License-MIT-475569.svg)](LICENSE)

---

## 为什么做 ChartSight？

科研人员、研究生与数据分析师经常需要从论文 PDF 或报告截图中提取**折线图、柱状图、散点图**的原始数据复现实验；同时，**视障与低视力科研读者**几乎无法阅读论文中的核心数据图表。现有方案存在两难：

- **传统纯手动取点工具（如老牌 Digitizer）**：交互繁琐，需要反复手动标定坐标轴并逐点描摹，对含误差棒、黑白虚线、PDF 多栏论文极不友好。
- **直接丢给多模态大模型（VLM）读数**：大模型容易产生数值幻觉或“平滑脑补”，**科研复现场景完全不敢直接使用**。

**ChartSight 采用「混合可验证架构（Hybrid Verifiable Architecture）」解决这一痛点**：
1. **语义与视觉仅做结构定位，绝不编造数值**：传统 CV 检测绘图区与坐标轴（支持无上右框 Open Axes 与微倾斜扫描纸张 Hough 校正），轻量离线 RapidOCR 仅识别绘图区边缘的标题、轴标签、图例和刻度数值（含科学计数法上标 `10^0..10^3`）。
2. **像素级确定性坐标映射 + 数学误差证明**：所有数据点与误差棒上下帽均通过像素坐标向量投影（支持线性 / `log10` / 分类轴 / 倾斜轴）精确反推，并给出多刻度最小二乘拟合 **`R²`**、**RMS 像素残差**与 **`±0.5 px` 量化误差界**。
3. **原图叠加一秒目视核验 + 拖拽微调**：将提取出的曲线、柱顶、误差棒支架和校准锚点 1:1 叠回原图，配合 **4 倍像素放大镜**、**「按住对比原图」**、**拖拽微调锚点/点位/误差棒帽**与撤销重做，让研究者用肉眼在一秒内确认每个点是否严丝合缝。
4. **多用途科研输出 + W3C STEM 无障碍**：一键导出可信 CSV、可直接复现的 **Python Matplotlib / R `ggplot2` / Overleaf LaTeX `PGFPlots`** 代码、**SHA-256 溯源审计包（`.chartsight.json`）**，以及面向视障读者的 **W3C 双层无障碍文本、语义 HTML 表格、Web Speech 语音朗读与 Web Audio 音频听图（Data Sonification）**。

---

## 界面预览

### 1. 科研仪器级工作台总览（冷白纸面风 + 4 步工作流 + 5 套真值示例）
![ChartSight 工作台总览](docs/screenshots/workspace-overview.png)

### 2. 误差棒柱状图像素级叠加核验（±SD 上下帽 + 多刻度 R²/RMS 校准诊断）
![误差棒柱状图叠加核验](docs/screenshots/error-bar-verification.png)

### 3. 黑白/虚线对数坐标曲线提取（色盲友好差异化标记 `● / ■` + 虚线断点桥接）
![黑白对数曲线提取核验](docs/screenshots/log-monochrome-verification.png)

---

## 核心功能清单

### 输入与论文 PDF 预处理
- 支持上传 **PNG / JPG / WebP** 截图，支持**全局拖拽导入**与 **`Ctrl + V` 剪贴板粘贴**。
- 支持上传 **多页科研论文 PDF**（PyMuPDF 高 DPI 渲染），**自动检测页面中的候选图表区域**并叠加可点击推荐框，也可手动拖拽或按百分比精确裁剪图表。
- 内置 **5 套程序化生成、带精确真值的出版级演示图表**：
  1. 双折线实验收敛曲线（`demo_line`）
  2. 多模型分组消融柱状图（`demo_bar`）
  3. 特征相关性散点图（`demo_scatter`）
  4. 含 ±SD 误差棒实验对比柱图（`demo_error_bar`）
  5. 黑白/虚线对数坐标物理衰减曲线（`demo_log_mono`）

### 混合可验证 CV 校准与提取引擎（Backend）
- **绘图区与倾斜轴检测**：支持完整四边框、Nature 风格无上右框（Open L-Axes），以及扫描论文 `1°–5°` 轻微倾斜图的 Hough 直线回退检测 + 去偏斜 OCR。
- **多刻度最小二乘校准与诊断**：基于所有一致内点刻度进行最小二乘拟合，输出 `pixels_per_unit`、`axis_angle_deg`、`±0.5 px` 误差界、`rms_residual_px`、`r2` 与 `matched_ticks`。
- **四大真实场景鲁棒提取**：
  - **折线图**：CIE-LAB 色彩空间分割 + 连续性追踪 + 虚线/点划线断点桥接。
  - **柱状图**：支持单系列/分组柱图、**向下延伸的负值柱状图**、OCR 分类标签自动对齐。
  - **散点图**：形态学清洗 + 距离变换局部极大值分割粘连标记点。
  - **误差棒与黑白论文图**：自动提取柱图/散点上的对称或非对称垂直误差棒帽（兼容有损 JPEG 压缩，干净图零误报）；支持黑白/灰阶曲线与柱体提取，并泛化去除灰色阴影带上的抗锯齿鬼影系列。

### 交互式核验画布与科研无障碍工作台（Frontend）
- **高精度核验画布**：滚轮/按钮缩放、空格平移、4 锚点与数据点/误差棒帽拖拽与键盘方向键微调（0.25 px / 1 px）、**4× 像素放大镜**、吸管取色新增系列、点选加点、撤销/重做（`Ctrl+Z` / `Ctrl+Y`）、叠加透明度滑块、**「按住对比原图」**、OriginPro 风格 **「打印灰度预览」**。
- **6 页签复现与无障碍输出**：
  1. **数据表 & CSV**：画布与表格双向联动高亮、内联微调数值与标签、长表/宽表 CSV 复制与下载。
  2. **Matplotlib（Python）**：可直接运行的出版风复现脚本（自动包含 `yerr` 误差棒与对数坐标）。
  3. **R（`ggplot2`）**：`theme_classic()` 复现脚本（自动包含 `geom_errorbar` 与 `scale_*_log10()`）。
  4. **LaTeX（`PGFPlots`）**：Overleaf 开箱即用的 `\begin{tikzpicture}` 代码（全量转义 LaTeX 特殊字符，支持误差棒与对数坐标）。
  5. **科研无障碍（A11y）**：
     - W3C STEM 双层替代文本（≤150 字短 Alt-Text + 结构化 Markdown 长描述）
     - **Web Audio API 音频听图（Data Sonification）**：`220–880 Hz` 对数音高映射 + 多系列差异波形 + 播放倍速 + **画布实时扫频游标联动**
     - **Web Speech API 语音朗读**（中英双语、可调语速）
     - 确定性统计卡片（`N` / `Min` / `Max` / `Mean` / `Median` / `SD` / 峰值与谷值坐标 / 线性斜率 / `Pearson r`）
     - 屏幕阅读器语义 HTML `<figure> + <table>`（含 `<caption>`、`scope` 属性，严格 HTML 转义防 XSS）
  6. **溯源审计（Audit）**：展示自动提取 vs 人工微调占比、校准 `R²`/RMS、**浏览器端独立重算并核验的 CSV SHA-256 摘要**，一键下载/重新加载 `.chartsight.json` 完整会话审计包。
- **双语 & 无障碍体验**：一键切换中文 / English、浅色冷白纸面 / 深色高对比天文台模式、WCAG 键盘 `Skip-to-content` 跳链、`aria-live="polite"` 状态播报。

---

## 系统架构

```mermaid
flowchart LR
    U["论文截图 / 剪贴板 / 多页 PDF"] --> I["PDF 页面渲染与自动图表区推荐<br/>(PyMuPDF + CV)"]
    I --> S1["Stage 1: 视觉/语义定位<br/>绘图区·倾斜轴·离线 RapidOCR 刻度与图例"]
    S1 --> S2["Stage 2: 传统 CV 像素级反推<br/>线性/对数向量投影·折线/柱/散点/误差棒/黑白虚线"]
    S2 --> V["Stage 3: 原图 1:1 交互核验画布<br/>4×放大镜·拖拽微调锚点/点/误差棒·灰度预览"]
    V <-->|"60 FPS 本地实时重算 + 双向同步"| S2
    V --> O1["可信 CSV (长/宽表)"]
    V --> O2["Matplotlib / R / LaTeX PGFPlots"]
    V --> O3["W3C 无障碍文本 · 语音朗读 · Web Audio 音频听图"]
    V --> O4["SHA-256 溯源审计包 (.chartsight.json)"]
```

---

## 实测精度与盲测基准

所有精度数据均来自**真实像素端到端提取对比精确真值**（零作弊、零编造）：

### 1. 外部真实论文原图与困难盲测集
| 盲测样本 | 测试条件 | 实测精度与结果 |
|---|---|---|
| **NASA GISS 官网公开全球气温异常原图**（对比 NASA 官方真值表 `graph.txt`） | 含负数小数刻度、灰色不确定性阴影带、内嵌图例框与图内水印 | 全自动识别标题与双轴（X `R²=0.999999 / RMS 0.28 px`；Y `R²=0.999997 / RMS 0.24 px`），红色 Lowess 曲线 **30 点 MAE = `0.0037 °C`（全量程 `0.211%`），最大误差 `0.0074 °C`**，零鬼影系列 |
| **Nature 风格无上右框 + 负值柱 + 误差棒 + 有损 JPEG** | Open L-Axes、`Y ∈ [-30, 60]`、含 `-18` 负值柱、JPEG `Q=68` 压缩 | 4/4 柱全检出（最大误差 **`0.14%`**），4/4 上下误差棒全检出（最大误差 **`0.16%`**），Y 拟合 `R²=0.999999 / RMS 0.29 px` |
| **微倾斜扫描噪点散点图** | `1.6°` 旋转 + 纸张随机噪点 | 实测倾角 **`-1.6006°`**（角误差 `0.0006°`），6/6 点全检出，**Y MAE = `0.097`（`0.097%`）** |
| **双栏 IEEE 风格学术 PDF** | A4 双栏正文 + 内嵌线性实验图 | 自动定位图表区域 **`IoU = 0.786`** → 自动裁剪提取 **MAE = `0.019`（`0.019%`）** |

### 2. 内置 5 套演示图与全量自动化测试
- **后端自动化测试（`pytest`）**：**84 / 84 通过**
  - `demo_line` 折线图均值误差 **`0.034%`**、`demo_bar` 柱图 **`0.094%`**、`demo_scatter` 散点图 **`0.014%`**
  - `demo_error_bar` 柱高与误差棒上下界最大误差 **`0.163%`**（干净柱图零误差棒误报）
  - `demo_log_mono` 黑白实线/灰阶虚线对数坐标最大对数空间误差 **`0.364%`**（Y 拟合 `R² > 0.999998`）
  - 所有导出的 Matplotlib 脚本均在隔离子进程中实际运行验证通过
- **前端自动化测试（`tsc --noEmit && vite build` + `vitest`）**：零构建错误，**30 / 30 通过**

> **验证边界说明**：自动化测试在隔离子进程中实际执行并验证了 Matplotlib 导出代码；R (`ggplot2`) 与 LaTeX (`PGFPlots`) 代码完成了严格语法/括号/特殊字符转义结构测试（若本机安装 `Rscript` 或 `pdflatex` 亦可直接编译运行）。

---

## 快速开始

### 环境要求
- **Python 3.11+（推荐 64 位 Python 3.12）**（推荐使用 `uv` 或 `venv`）
- **Node.js 20+** 与 **npm**

### 1. 安装后端依赖
```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate
pip install -r requirements.txt
```

### 2. 安装前端依赖
```bash
cd frontend
npm install
```

### 3. 启动服务
**Windows 一键启动（前后端同时拉起）**：
```powershell
.\start-dev.ps1
```

**或手动分终端启动**：
```bash
# 终端 1 — 后端 API (http://127.0.0.1:8000, Swagger 文档 /docs)
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# 终端 2 — 前端工作台 (http://127.0.0.1:5173)
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

打开浏览器访问 **http://127.0.0.1:5173/** 即可使用！

### 4. 运行测试
```bash
# 后端测试 (84 tests)
cd backend && pytest -v

# 前端类型检查、生产构建与测试 (30 tests)
cd frontend && npm run build && npm test
```

---

## 项目目录结构

```text
chartsight/
├── docs/
│   ├── API_CONTRACT.md             # 冻结的 v2.0 前后端 REST 与数学投影契约
│   └── screenshots/                # 实机运行截图
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                 # FastAPI 路由与 CORS (14 个 v1/v2 接口)
│   │   ├── schemas.py              # Pydantic v2 严格请求/响应模型
│   │   ├── storage.py              # 会话文件隔离存储、20MB/24MP 防护与 PDF 区域检测
│   │   ├── calibration.py          # 线性/对数/倾斜轴向量投影、误差棒投影与 RMS/R² 诊断
│   │   ├── vision.py               # CIE-LAB 与中性灰阶前景分离、图例屏蔽与去鬼影聚类
│   │   ├── analyzer.py             # 绘图区检测、Hough 倾斜轴回退与离线 RapidOCR 边缘解析
│   │   ├── extractors.py           # 折线/正负柱图/散点/误差棒提取与吸管取色
│   │   ├── exporters.py            # CSV / Matplotlib / R / LaTeX PGFPlots / 无障碍 / SHA-256 溯源
│   │   └── demos.py                # 5 套带精确真值的出版级演示图表生成器
│   └── tests/                      # 84 项单元、真值精度、安全与导出子进程测试
├── frontend/
│   └── src/
│       ├── App.tsx                 # 主工作台、撤销重做、全局拖放/剪贴板与 ARIA 播报
│       ├── api/client.ts           # 类型安全 API 客户端
│       ├── types/api.ts            # 与 API_CONTRACT.md 严格对齐的 TypeScript 类型
│       ├── utils/
│       │   ├── calibration.ts      # 与后端一致的 60 FPS 本地实时坐标/误差棒重算
│       │   ├── sonify.ts           # 纯浏览器 Web Audio API 数据声音化引擎
│       │   └── session.ts          # .chartsight.json 会话审计包校验与恢复
│       └── components/
│           ├── TopBar.tsx          # 顶部仪器栏、4 步工作流、示例切换与双语/主题开关
│           ├── CalibrationPanel.tsx# 语义编辑、坐标锚点、R²/RMS 诊断卡与系列色彩管理
│           ├── VerificationCanvas.tsx # 缩放/平移、4×放大镜、误差棒拖拽、灰度预览与听图游标
│           ├── PdfCropModal.tsx    # PDF 翻页、自动推荐图表区域与交互裁剪弹窗
│           ├── OutputWorkbench.tsx # 6 页签数据表/代码/无障碍/溯源输出工作台
│           ├── AudioGraph.tsx      # 音频听图控制器
│           ├── AuditPanel.tsx      # SHA-256 本地核验与溯源审计包下载
│           └── SeriesMarker.tsx    # 色盲友好差异化几何标记
├── start-dev.ps1                   # Windows 一键开发启动脚本
└── LICENSE                         # MIT License
```

---

## 安全与隐私设计
- **完全本地运行**：图像解析、RapidOCR 识别、CV 提取、PDF 渲染、代码生成和 Web Audio 声音化全部在本地执行，无需上传论文图片到任何第三方云端 API。
- **输入与会话防护**：严格限制上传大小（≤ 20 MB）与解码像素数（≤ 24 MP 防解压炸弹），会话文件严格通过 32 位十六进制 UUID 索引杜绝路径穿越。
- **输出注入防护**：`aria_html` 全量 HTML 转义防 XSS（前端亦不直接注入原始 HTML）；Matplotlib、R 与 LaTeX 导出均对标题与标签严格转义；`.chartsight.json` 会话导入严格校验 schema 且禁止篡改图像 URL。

---

## API 概览

完整请求/响应契约见 [docs/API_CONTRACT.md](docs/API_CONTRACT.md)：

| Method | Path | 说明 |
|---|---|---|
| `GET` | `/api/v1/health` | 服务健康检查（含 OCR / PDF 能力状态） |
| `GET` | `/api/v1/demos` | 列出 5 套内置真值演示图表 |
| `POST` | `/api/v1/demos/{demo_id}/load` | 载入指定演示图表 |
| `POST` | `/api/v1/upload` | 上传 PNG / JPG / WebP 图表 |
| `GET` | `/api/v1/images/{image_id}` | 获取工作区图表 PNG |
| `POST` | `/api/v1/pdf/upload` | 上传论文 PDF |
| `GET` | `/api/v1/pdf/{pdf_id}/page/{page_num}` | 渲染指定 PDF 页面预览 |
| `GET` | `/api/v1/pdf/{pdf_id}/page/{page_num}/regions` | 自动检测该 PDF 页面中的候选图表区域 |
| `POST` | `/api/v1/pdf/{pdf_id}/crop` | 按归一化区域裁剪 PDF 图表 |
| `POST` | `/api/v1/analyze` | Stage 1：绘图区、倾斜轴、OCR 刻度与系列自动分析 |
| `POST` | `/api/v1/extract` | Stage 2：CV 像素级提取（折线/柱/散点/误差棒/虚线） |
| `POST` | `/api/v1/sample-color` | 吸管取色辅助接口 |
| `POST` | `/api/v1/recalibrate` | 拖拽锚点或点位后的坐标与误差棒重算 |
| `POST` | `/api/v1/export` | Stage 3：导出 CSV / Matplotlib / R / LaTeX / 无障碍 / 溯源 JSON |

---

## License

本项目采用 [MIT License](LICENSE) 开源。
