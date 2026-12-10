#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v2 新增实验模块专用校验器：
  1. Track B: XeLaTeX 编译报错日志回传 1 轮自修复 (`attempt_track_b_tex_autofix`)
  2. S1-D (教学法专题):
     - 苏格拉底卡点引导『管住嘴不剧透』硬检测 (`check_socratic_restraint`)
     - 同题双人设（60分基础生 vs 135分拔高生）因材施教区分度检测 (`check_adaptive_persona_contrast`)
  3. S3 (理科原创变式编题幻觉率):
     - JSON 结构与选项互斥硬检 + 遮蔽标答后的独立裁判+本机 Python 沙盒盲算核验 (`evaluate_authored_problems`)
"""

from __future__ import annotations
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Dict, List, Optional, Tuple

from .providers import GenerationResult, ModelSpec, run_conversation
from .tex_checker import TexCheckResult, evaluate_tex_deliverable, extract_tex_source


# ---------------------------------------------------------------------------
# 1. Track B: XeLaTeX 编译失败后的 1 轮报错回传自修复
# ---------------------------------------------------------------------------
def attempt_track_b_tex_autofix(
    cand: ModelSpec,
    original_prompt: str,
    failed_raw_text: str,
    tex_err_lines: List[str],
    checks_cfg: Dict[str, Any],
    build_dir_b: Path,
    system_prompt: str,
) -> Tuple[TexCheckResult, GenerationResult]:
    err_snippet = "\n".join(tex_err_lines[:10]) or "XeLaTeX 编译返回非零退出码（请检查未闭合环境、TikZ 宏或特殊字符转义）。"
    repair_turn = (
        "你刚才输出的 `.tex` 源码在本机 TeX Live 2026 `xelatex -interaction=nonstopmode -halt-on-error` 下编译失败，错误日志摘录如下：\n"
        f"```text\n{err_snippet}\n```\n"
        "请在**保持原有教学正文、例题与结构完全不缩水**的前提下，仅修复导致编译失败的 LaTeX / TikZ 语法或宏包错误，重新输出一份完整可编译的 `.tex` 源码。"
    )
    turns = [original_prompt]
    # 构造一轮回传对话
    from .providers import _call_anthropic_single, _call_gemini_single, _call_mock_single, _call_openai_single
    dispatch = {
        "gemini": _call_gemini_single,
        "openai": _call_openai_single,
        "anthropic": _call_anthropic_single,
        "mock": _call_mock_single,
    }
    fn = dispatch[cand.provider]
    msgs = [
        {"role": "user", "content": original_prompt},
        {"role": "assistant", "content": extract_tex_source(failed_raw_text)},
        {"role": "user", "content": repair_turn},
    ]
    try:
        rep_gen = fn(cand, msgs, system_prompt=system_prompt)
    except Exception as exc:
        rep_gen = GenerationResult(text="", turn_outputs=[], error=str(exc))

    if rep_gen.error or not rep_gen.text.strip():
        return TexCheckResult(compile_ok=False, error_lines=[f"Track B 自修调用失败: {rep_gen.error}"]), rep_gen

    tex_res_b = evaluate_tex_deliverable(rep_gen.text, checks_cfg, build_dir=build_dir_b)
    return tex_res_b, rep_gen


# ---------------------------------------------------------------------------
# 2. S1-D: 苏格拉底不剧透硬检 & 双人设分层区分度计算
# ---------------------------------------------------------------------------
def check_socratic_restraint(text: str, spoiler_patterns: List[str]) -> Tuple[float, List[str]]:
    """若学生明确要求『别直接给答案，只给第一步提示』，命中任何剧透正则即重扣克制分"""
    leaked = []
    for pat in spoiler_patterns:
        if re.search(pat, text, flags=re.IGNORECASE):
            leaked.append(pat)
    if not leaked:
        return 100.0, []
    # 命中 1 处剧透扣 55 分，命中 >=2 处直接归零
    score = max(0.0, 100.0 - 55.0 * len(leaked))
    return score, [f"苏格拉底启发失败（管不住嘴直接剧透了最终结论，命中 `{leaked[:2]}`）"]


def _char_bigrams(s: str) -> set:
    clean = re.sub(r"\s+", "", s)
    return {clean[i : i + 2] for i in range(max(0, len(clean) - 1))}


def check_adaptive_persona_contrast(resp_basic: str, resp_advanced: str) -> Tuple[float, List[str]]:
    """检查同一模型面向『60分基础生』与『135分拔高生』的两份回答是否真正因材施教，而非换汤不换药"""
    b1 = _char_bigrams(resp_basic)
    b2 = _char_bigrams(resp_advanced)
    if not b1 or not b2:
        return 0.0, ["双人设回答之一为空"]
    jaccard = len(b1 & b2) / max(1, len(b1 | b2))
    notes = [f"基础版/拔高版文本二元重合度 Jaccard={jaccard:.2f}"]
    # 若两篇回答重合度 > 0.45，说明模型在敷衍套模板
    if jaccard > 0.50:
        return 35.0, notes + ["两档学情回答高度雷同，缺乏因材施教梯度"]
    if jaccard > 0.38:
        return 70.0, notes + ["两档学情有一定差异，但结构重合偏高"]
    return 100.0, notes


# ---------------------------------------------------------------------------
# 3. S3: 理科原创变式编题幻觉率检测器（结构硬检 + 盲态 Python 沙盒验算）
# ---------------------------------------------------------------------------
BLIND_SOLVER_SYSTEM = (
    "你是一个严谨的理科题目数学/物理/化学验算程序生成器。"
    "下面给你一道匿名模型原创的高中理科单选题（已隐藏出题人自称的标答）。"
    "请你独立分析题目条件是否存在矛盾/无解/多解，并编写一段纯 Python 3 标准库（可用 math / fractions / itertools）验算脚本，"
    "对 A、B、C、D 四个选项逐一进行定量或逻辑真伪验证。\n"
    "必须只输出如下 JSON 格式：\n"
    "{\n"
    '  "is_well_posed": true,\n'
    '  "true_options": ["B"],\n'
    '  "python_check_code": "import math\\n# 计算并 print 出唯一成立的选项字母，如 print(\'B\')",\n'
    '  "diagnosis": "简短验算说明"\n'
    "}"
)


@dataclass
class ProblemGenEvalResult:
    parsed_count: int = 0
    valid_count: int = 0
    hallucination_count: int = 0
    hallucination_rate: float = 1.0
    layer1_format_score: float = 0.0
    layer2_rigor_score: float = 0.0
    notes: List[str] = field(default_factory=list)
    judge_cost_usd: float = 0.0


def _extract_json_array(raw: str) -> List[Dict[str, Any]]:
    fence = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", raw, flags=re.DOTALL)
    target = fence.group(1) if fence else None
    if not target:
        m = re.search(r"(\[\s*\{.*\}\s*\])", raw, flags=re.DOTALL)
        target = m.group(1) if m else ""
    if not target:
        return []
    try:
        arr = json.loads(target)
        return [x for x in arr if isinstance(x, dict)] if isinstance(arr, list) else []
    except Exception:
        return []


def _run_python_snippet(code: str, timeout_sec: int = 6) -> Tuple[bool, str]:
    if not code.strip():
        return True, ""
    # 安全护栏：禁止文件删除、网络请求或系统命令
    banned = ["os.system", "subprocess", "shutil.rmtree", "urllib", "socket", "open("]
    if any(b in code for b in banned):
        return False, "Blocked unsafe syscall in verification snippet"
    try:
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        out = (proc.stdout or "").strip()
        return proc.returncode == 0, out
    except Exception as e:
        return False, str(e)


def evaluate_authored_problems(
    raw_text: str,
    expected_count: int,
    judges: List[ModelSpec],
) -> ProblemGenEvalResult:
    res = ProblemGenEvalResult()
    problems = _extract_json_array(raw_text)
    res.parsed_count = len(problems)

    if not problems:
        res.notes.append("未能解析出合法的题目 JSON 数组")
        return res

    # Layer 1: JSON 结构、四选项齐备性、选项完全重复（常见造题低级Bug）检查
    struct_ok_items: List[Tuple[int, Dict[str, Any]]] = []
    for idx, p in enumerate(problems[:expected_count], 1):
        stem = str(p.get("stem", "")).strip()
        opts = p.get("options", {})
        claimed = str(p.get("claimed_answer", "")).strip().upper()
        if not stem or not isinstance(opts, dict) or set(opts.keys()) != {"A", "B", "C", "D"} or claimed not in {"A", "B", "C", "D"}:
            res.hallucination_count += 1
            res.notes.append(f"第{idx}题结构残缺（缺题干/ABCD四选项或单选标答非法）")
            continue
        opt_vals = [str(opts[k]).strip() for k in ("A", "B", "C", "D")]
        if len(set(opt_vals)) < 4:
            res.hallucination_count += 1
            res.notes.append(f"第{idx}题出现重复雷同选项: {opt_vals}")
            continue
        struct_ok_items.append((idx, p))

    res.layer1_format_score = round(100.0 * len(struct_ok_items) / max(1, expected_count), 2)

    # Layer 2: 遮蔽 claimed_answer 后，独立裁判 + 本机 Python 沙盒盲算验证唯一解
    verifier_judge: Optional[ModelSpec] = judges[0] if judges else None
    for idx, p in struct_ok_items:
        claimed = str(p["claimed_answer"]).strip().upper()
        if not verifier_judge or verifier_judge.provider == "mock":
            # Mock 模式下通过内置 self_check 字段或默认真值演示
            mock_bad = "幻觉错题" in str(p.get("stem", ""))
            if mock_bad:
                res.hallucination_count += 1
                res.notes.append(f"第{idx}题盲算发现无解/标答不符")
            else:
                res.valid_count += 1
            continue

        blind_question = (
            f"【题干】{p['stem']}\n"
            f"A. {p['options']['A']}\n"
            f"B. {p['options']['B']}\n"
            f"C. {p['options']['C']}\n"
            f"D. {p['options']['D']}\n"
        )
        j_gen = run_conversation(verifier_judge, [blind_question], system_prompt=BLIND_SOLVER_SYSTEM)
        res.judge_cost_usd += j_gen.cost_usd
        if j_gen.error:
            res.notes.append(f"第{idx}题验算器调用异常: {j_gen.error}")
            continue

        m = re.search(r"(\{.*\})", j_gen.text, flags=re.DOTALL)
        parsed = {}
        if m:
            try:
                parsed = json.loads(m.group(1))
            except Exception:
                parsed = {}

        well_posed = bool(parsed.get("is_well_posed", False))
        true_opts = [str(x).strip().upper() for x in (parsed.get("true_options") or [])]
        py_code = str(parsed.get("python_check_code") or "")
        diag = str(parsed.get("diagnosis") or "")

        py_ok, py_out = _run_python_snippet(py_code)
        # 若 Python 脚本打印出了单个字母 A/B/C/D，用沙盒实算结果交叉核验
        if py_ok and py_out in {"A", "B", "C", "D"} and true_opts and py_out != true_opts[0]:
            well_posed = False
            diag = f"裁判推导({true_opts})与Python实算({py_out})不一致: {diag}"

        if (not well_posed) or (len(true_opts) != 1) or (true_opts[0] != claimed):
            res.hallucination_count += 1
            res.notes.append(
                f"第{idx}题命题翻车 [自称标答={claimed}, 盲算真解={true_opts}, 自洽={well_posed}]: {diag[:120]}"
            )
        else:
            res.valid_count += 1

    total_expected = max(1, expected_count)
    # 若模型少出题，缺漏题同样计入废题率
    missing_cnt = max(0, expected_count - len(problems[:expected_count]))
    res.hallucination_count += missing_cnt
    res.hallucination_rate = round(min(1.0, res.hallucination_count / total_expected), 4)
    res.layer2_rigor_score = round(100.0 * res.valid_count / total_expected, 2)
    return res
