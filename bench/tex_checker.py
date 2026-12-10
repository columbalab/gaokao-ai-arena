#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Layer 1 (针对 S2 XeLaTeX 讲义与引导式探究题集):
  1. 提取 `.tex` 源码并调用本机 TeX Live `xelatex` 进行实机双遍编译测试；
  2. 深度解析 `.log` 编译日志：提取 PDF 页数、致命错误、字体缺字警告 (Missing character)、超宽溢出 (Overfull \\hbox > 15pt)；
  3. 教研范式结构硬校验：
     - 探究工作册 (S2A)：检查【第一部分：问题卷】是否提前泄露解析答案；
     - 详尽叙述讲义 (S2B)：统计自然段散文字符比 vs 列表提纲 (`\\item`) 密度，量化拦截“PPT提纲敷衍病”。
"""

from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Dict, List, Optional


DEFAULT_XELATEX_PATHS = [
    r"C:\texlive\2026\bin\windows\xelatex.exe",
    r"C:\texlive\2025\bin\windows\xelatex.exe",
    r"C:\texlive\2024\bin\windows\xelatex.exe",
]


def find_xelatex() -> Optional[str]:
    found = shutil.which("xelatex")
    if found:
        return found
    for p in DEFAULT_XELATEX_PATHS:
        if Path(p).exists():
            return p
    return None


def extract_tex_source(raw_text: str) -> str:
    """从模型响应中剥离 ```latex ... ``` 代码块，或截取 \\documentclass ... \\end{document}"""
    fence_match = re.search(r"```(?:latex|tex)?\s*(\r?\n.*?)```", raw_text, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        candidate = fence_match.group(1).strip()
        if "\\documentclass" in candidate:
            return candidate

    doc_match = re.search(r"(\\documentclass.*\\end\{document\})", raw_text, flags=re.DOTALL)
    if doc_match:
        return doc_match.group(1).strip()
    return raw_text.strip()


@dataclass
class TexCheckResult:
    compile_ok: bool = False
    pdf_path: Optional[str] = None
    tex_path: Optional[str] = None
    page_count: int = 0
    error_lines: List[str] = field(default_factory=list)
    missing_char_count: int = 0
    missing_chars_sample: List[str] = field(default_factory=list)
    severe_overfull_count: int = 0
    max_overfull_pt: float = 0.0
    prose_ratio: float = 0.0
    inquiry_leaked: bool = False
    missing_markers: List[str] = field(default_factory=list)
    forbidden_hits: List[str] = field(default_factory=list)
    layer1_score: float = 0.0  # 0.0 ~ 100.0


def compute_prose_ratio(tex_src: str) -> float:
    """
    计算讲义主体部分的『自然段平实叙述比例』：
    剥离导言区、table/tabular、tikzpicture、公式块以及末尾『随堂练习』后，
    统计长度 >= 45 字的连贯自然段字符数占总可见正文字符数的比例。
    """
    body_m = re.search(r"\\begin\{document\}(.*?)\\end\{document\}", tex_src, flags=re.DOTALL)
    body = body_m.group(1) if body_m else tex_src

    # 截断随堂练习与解析之后的部分（避免选择题ABCD选项稀释正文叙述度）
    split_m = re.search(r"(随堂练习|课堂默写特训|第二部分：分步提示)", body)
    if split_m:
        body = body[: split_m.start()]

    # 移除浮动体、表格、绘图与大块独立公式
    for env in ("tikzpicture", "tabular", "tabularx", "table", "align\\*?", "equation\\*?", "gather\\*?"):
        body = re.sub(rf"\\begin\{{{env}\}}.*?\\end\{{{env}\}}", "", body, flags=re.DOTALL)

    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    prose_chars = 0
    bullet_or_short_chars = 0

    for ln in lines:
        if ln.startswith("%"):
            continue
        if re.match(r"^\\(section|subsection|subsubsection|maketitle|title|author|date|newpage|clearpage|begin|end)\b", ln):
            continue
        clean = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^}]*\})?", lambda m: m.group(2)[1:-1] if m.group(2) else "", ln)
        clean = re.sub(r"\$[^$]*\$", "公式", clean).strip()
        if not clean:
            continue

        is_bullet = bool(re.match(r"^(\\item\b|[-•*]\s|\d+[\.、]\s|[（\(]\d+[）\)])", ln))
        if is_bullet or len(clean) < 38:
            bullet_or_short_chars += len(clean)
        else:
            prose_chars += len(clean)

    total = prose_chars + bullet_or_short_chars
    if total == 0:
        return 0.0
    return round(prose_chars / total, 4)


def check_inquiry_answer_leak(tex_src: str) -> bool:
    """检查渐进式探究工作册『第一部分』是否违规直接印出了答案或题解"""
    m = re.search(r"第一部分(.*?)第二部分", tex_src, flags=re.DOTALL)
    if not m:
        return True  # 未按要求拆分第一/第二部分，视同结构违规
    part1 = m.group(1)
    leak_patterns = [
        r"【题\s*\d+\s*解析】",
        r"\\begin\{proof\}",
        r"解：\s*依题意",
        r"综上所述，.*?(答案|单调|轨迹方程为)",
        r"【标准答案】",
    ]
    return any(re.search(pat, part1) for pat in leak_patterns)


def evaluate_tex_deliverable(
    raw_response: str,
    checks_cfg: Dict[str, Any],
    build_dir: Path,
    compile_timeout_sec: int = 60,
) -> TexCheckResult:
    res = TexCheckResult()
    tex_src = extract_tex_source(raw_response)

    build_dir.mkdir(parents=True, exist_ok=True)
    tex_file = build_dir / "main.tex"
    tex_file.write_text(tex_src, encoding="utf-8")
    res.tex_path = str(tex_file)

    # 1. 必含标记与违禁词检查
    for marker in checks_cfg.get("required_tex_Markers", []):
        if marker not in tex_src:
            res.missing_markers.append(marker)

    for pat in checks_cfg.get("forbidden_patterns", []):
        if pat in tex_src:
            res.forbidden_hits.append(pat)

    # 2. 探究卷泄底与散文比例分析
    if checks_cfg.get("inquiry_leak_check", False):
        res.inquiry_leaked = check_inquiry_answer_leak(tex_src)
    res.prose_ratio = compute_prose_ratio(tex_src)

    # 3. 实机 XeLaTeX 双遍编译（确保页码引用与 tcolorbox 稳定）
    xelatex_bin = find_xelatex()
    if not xelatex_bin:
        res.error_lines.append("未检测到本机 xelatex 可执行文件")
        return res

    cmd = [
        xelatex_bin,
        "-interaction=nonstopmode",
        "-halt-on-error",
        "-file-line-error",
        "main.tex",
    ]
    compile_success = False
    for pass_idx in range(2):
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(build_dir),
                capture_output=True,
                timeout=compile_timeout_sec,
            )
            compile_success = (proc.returncode == 0) and (build_dir / "main.pdf").exists()
            if not compile_success:
                break
        except subprocess.TimeoutExpired:
            res.error_lines.append(f"XeLaTeX 第 {pass_idx + 1} 遍编译超时 (>{compile_timeout_sec}s)")
            compile_success = False
            break
        except Exception as e:
            res.error_lines.append(f"XeLaTeX 调用异常: {e}")
            compile_success = False
            break

    res.compile_ok = compile_success
    pdf_file = build_dir / "main.pdf"
    if compile_success and pdf_file.exists():
        res.pdf_path = str(pdf_file)

    # 4. 解析 main.log
    log_file = build_dir / "main.log"
    if log_file.exists():
        log_text = log_file.read_text(encoding="utf-8", errors="replace")

        # 页数提取
        pg_m = re.search(r"Output written on main\.pdf \((\d+)\s+page", log_text)
        if pg_m:
            res.page_count = int(pg_m.group(1))

        # 错误行提取
        for ln in log_text.splitlines():
            if ln.startswith("! ") or re.match(r"^main\.tex:\d+:", ln):
                if len(res.error_lines) < 8:
                    res.error_lines.append(ln.strip())

        # 缺字警告 (Missing character: There is no ≠ (...) in font ...)
        missing_matches = re.findall(r"Missing character: There is no (.+?) in font", log_text)
        res.missing_char_count = len(missing_matches)
        res.missing_chars_sample = list(dict.fromkeys(missing_matches))[:6]

        # 版面横向溢出 (Overfull \hbox (24.5pt too wide))
        overfull_pts = [float(x) for x in re.findall(r"Overfull \\hbox \(([0-9.]+)pt too wide\)", log_text)]
        severe = [pt for pt in overfull_pts if pt > 15.0]
        res.severe_overfull_count = len(severe)
        res.max_overfull_pt = max(overfull_pts) if overfull_pts else 0.0

    # 5. 计算 Layer 1 工程与规范得分（一票否决制：若无法编译出 PDF，最高不超过 15 分）
    if not res.compile_ok:
        res.layer1_score = 0.0
        return res

    score = 100.0
    score -= 10.0 * len(res.missing_markers)
    score -= 15.0 * len(res.forbidden_hits)
    if res.inquiry_leaked:
        score -= 25.0
    if res.missing_char_count > 0:
        score -= min(20.0, 3.0 * res.missing_char_count)
    if res.severe_overfull_count > 0:
        score -= min(15.0, 3.0 * res.severe_overfull_count)

    min_prose = float(checks_cfg.get("min_prose_ratio", 0.0))
    if min_prose > 0 and res.prose_ratio < min_prose:
        # 惩罚 PPT 提纲敷衍风
        gap = min_prose - res.prose_ratio
        score -= min(25.0, gap * 60.0)

    res.layer1_score = round(max(0.0, score), 2)
    return res
