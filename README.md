# ChartSight v2.0 — 科研论文图表 CV 精确校准、语义还原与无障碍平台

## 核心特点
- **混合可验证架构（零幻觉数值反推）**：
  - Stage 1：传统 CV 绘图区/坐标轴检测（支持无上右框 Open Axes、**倾斜扫描论文图 Hough 自动校正**）+ 离线 RapidOCR 边缘刻度/上标科学计数法/图例/标题识别 + 多刻度最小二乘拟合诊断（**RMS 像素残差 & 线性度 `R²`**）。
  - Stage 2：像素级向量投影（支持线性 / `log10` / 分类坐标）精确提取折线图、分组/负值柱状图、散点图、**黑白/灰阶论文图、虚线断点桥接**与 **±SD/CI 误差棒上下帽**。
  - Stage 3：原图高精度交互叠加画布（4 倍像素放大镜、拖拽微调锚点/数据点/误差棒帽、色盲友好差异化形状、OriginPro 风格「打印灰度预览」、「按住对比原图」、撤销/重做、4 步科研工作流导航）。
- **多用途一键复现与科研无障碍输出**：
  - **可信 CSV**（长表/宽表，含误差棒列）
  - **Python Matplotlib / R `ggplot2` / Overleaf LaTeX `PGFPlots`** 可复现绘图代码
  - **W3C STEM 科研无障碍**：短 Alt-Text、结构化长描述、ARIA 语义 HTML 表格、Web Speech 语音朗读、**Web Audio API 音频听图（Data Sonification + 画布实时扫频游标）**、确定性统计分析（SD / 斜率 / Pearson `r` / 峰谷坐标）
  - **可验证溯源审计包（`.chartsight.json`）**：含浏览器端独立核验的 CSV SHA-256 摘要、RMS/R² 误差指标、人工核验占比，支持保存并重新加载复审。
- **输入支持**：PNG / JPG / WebP 截图、全局拖放、`Ctrl+V` 剪贴板粘贴、**PDF 论文页面自动图表区域检测与裁剪**，内置 5 套带精确真值的科研演示图表。

## 快速启动

```powershell
# 一键启动后端 (8000) 与前端 (5173)
.\start-dev.ps1
```

详见 v2.0 接口与数据契约：[docs/API_CONTRACT.md](docs/API_CONTRACT.md)。
