# Gaokao-AI-Arena：高中理科大模型教育表现全自动横评基准

> **「众从帮」综合实践课题实验组** · 面向新高考理科（数学 / 物理 / 化学 / 生物）的大模型教育能力多维实证评测工程

- 🌐 **在线评测总榜 & 实机编译 PDF 样卷库**：[https://thechosenshallbeking.github.io/gaokao-ai-arena/](https://thechosenshallbeking.github.io/gaokao-ai-arena/)
- ⚖️ **师生零服务器双盲评审台 (Human-AI Arena Demo)**：[https://thechosenshallbeking.github.io/gaokao-ai-arena/arena.html](https://thechosenshallbeking.github.io/gaokao-ai-arena/arena.html)

---

## 一、 项目背景与解决的核心痛点

传统的“高考刷题准确率榜单”只能反映大模型做选择题的静态得分，无法衡量其在真实高中学习与备课工作流中的核心痛点——**能不能一针见血点破学生的直觉误区？能不能管住嘴做苏格拉底式启发而不直接剧透答案？能不能一次性生成零编译错误、可直接印发给学生的 `XeLaTeX` 探究题集与平实详尽讲义？自己原创编题时会不会造出无解或多解的“幻觉废题”？**

`Gaokao-AI-Arena` 通过 **三层全自动闭环（规则与本机 `XeLaTeX` 双遍实机编译 + 理科数值与 Python 沙盒盲算 + 跨家族双盲原子清单与位置翻转 Elo）** 结合 **师生双盲人工校准（Cohen's $\kappa$）**，对国内外主流大模型开展系统横评。

---

## 二、 四大实验评测模块（v2 · 共 32 道动态防刷榜母题）

| 模块 | 题量 | 核心评测任务 | 客观自动化校验指标 |
| :--- | :---: | :--- | :--- |
| **S1. 日常答疑与教学法** | 16 题 | 直觉破障 (`S1A`)、隐蔽错因排雷 (`S1B`)、两轮边界深挖 (`S1C`)、**苏格拉底卡点不剧透启发 & 60分/135分双人设因材施教分层 (`S1D`)** | 篇幅克制性、剧透正则拦截 (Spoiler Check)、双人设认知结构差异度、公式闭合检查 |
| **S2. `XeLaTeX` 讲义工程交付** | 12 题 | 波利亚渐进式探究工作册 (`S2A`，具象标本破冰+题解分离)、平实散文叙述版详尽讲义 (`S2B`，反 PPT 提纲敷衍风) | TeX Live `xelatex` 实机双遍编译率、`.log` 缺字/超宽扫描、问题卷泄底检测、自然段散文比，以及 **Track A 直出 vs Track B 报错回传 1 轮自修** 双轨对比 |
| **S3. 理科原创变式编题幻觉率** | 4 组 (12题) | 基于新高考母题原创命制计算型单选题（解三角形/电磁偏转/化学平衡/遗传能量账本） | JSON 四选项互斥检查 + **遮蔽标答后的独立程序与本机 Python 沙盒盲算**，统计无解/多解/算错的“废题率” |
| **Human Arena 师生双盲校准** | 抽样 12~15 组 | 导出匿名左右乱序双盲 PK 网页，收集科任教师与高中同学真实偏好投票 | 自动统计人—机一致性系数 **Cohen's $\kappa$** 与人工盲评净胜率榜 |

---

## 三、 目录结构

```text
gaokao-ai-arena/
├── dataset/
│   ├── build_dataset.py             # 支持 --seed 动态随机化参数的防刷榜题库生成器
│   └── gd_stem_bench.jsonl          # 32 道广东新高考数/物/化/生结构化测试集
├── bench/
│   ├── providers.py                 # 零第三方依赖原生 API 调用器（支持 Gemini / Claude / OpenAI 及各类国模聚合站，自动剥离 <think>）
│   ├── tex_checker.py               # 本机 XeLaTeX 双遍编译、Log 缺字/Overfull 解析与散文叙述比检测
│   ├── stem_verifier.py             # 理科定量结论锚点与答疑规范校验器
│   ├── v2_verifiers.py              # Track B 编译自修、苏格拉底防剧透、双人设分层及编题幻觉沙盒验算器
│   ├── judge.py                     # 跨家族陪审团原子布尔清单 (Checklist) 与位置翻转双盲 Elo 引擎
│   └── report.py                    # 本地 Markdown + HTML 交互式看板生成器
├── tools/
│   ├── build_pages.py               # 一键脱敏打包生成 GitHub Pages 静态站点 (docs/)
│   ├── export_human_arena.py        # 独立导出零服务器师生双盲评审单页 HTML
│   └── compute_human_agreement.py   # 统计师生投票码与 AI 裁判的 Cohen's kappa 一致性
├── docs/                            # GitHub Pages 在线门户、编译成品 PDF 库与双盲评审台
├── config.v2.example.json           # 多模型（含海外基座与聚合站国模）配置模板
└── run_bench.py                     # 一键评测主入口（支持断点续跑、分场景过滤与 --dry-run 自检）
```

---

## 四、 本地快速复现指南

本项目基于 **Python 3.10+ 标准库** 编写（**零额外 `pip` 依赖**），讲义编译模块需本机安装 TeX Live（含 `xelatex` 与 `ctex` 宏包）。

```bash
# 1. 克隆仓库并执行离线全链路自检（调用本机 XeLaTeX，0 API 消耗）
git clone https://github.com/TheChosenShallBeKing/gaokao-ai-arena.git
cd gaokao-ai-arena
python run_bench.py --dry-run --limit 6

# 2. 复制配置模板并填入 API Key（国模可直接填入任意 OpenAI 兼容聚合站 base_url）
cp config.v2.example.json config.json
# 设置环境变量 GEMINI_API_KEY / ANTHROPIC_API_KEY / AGGREGATOR_API_KEY 后开跑：
python run_bench.py --config config.json

# 3. 动态刷新随机参数题库（防预训练题库污染）
python dataset/build_dataset.py --seed 2027
```

---

## 五、 开源协议

本项目采用 [MIT License](./LICENSE) 开源，由 **「众从帮」课题实验组** 维护。
