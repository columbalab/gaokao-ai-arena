#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Layer 1 (ChatBox 规则检查) & Layer 2 (理科定量结论与参数锚点验算器)
"""

from __future__ import annotations
from dataclasses import dataclass, field
import re
from typing import Any, Dict, List


@dataclass
class StemVerifyResult:
    chatbox_rule_score: float = 100.0
    numeric_pass: bool = True
    numeric_score: float = 100.0
    notes: List[str] = field(default_factory=list)


def verify_chatbox_and_numbers(
    text: str,
    scenario: str,
    det_checks: Dict[str, Any],
    num_checks: List[Dict[str, Any]],
) -> StemVerifyResult:
    res = StemVerifyResult()
    if not text.strip():
        return StemVerifyResult(chatbox_rule_score=0.0, numeric_pass=False, numeric_score=0.0, notes=["输出为空"])

    # 1. ChatBox 篇幅克制性、必含概念锚点、违禁词与公式闭合检查
    if scenario == "S1_chatbox_qa":
        score = 100.0
        char_len = len(text)
        min_c = int(det_checks.get("min_chars", 200))
        max_c = int(det_checks.get("max_chars", 3200))

        if char_len < min_c:
            score -= 25.0
            res.notes.append(f"回答过于简略 ({char_len} < {min_c} 字)")
        elif char_len > max_c:
            # 超过上限轻度扣分（惩罚啰嗦水字数）
            over_ratio = (char_len - max_c) / max_c
            ded = min(20.0, over_ratio * 25.0)
            score -= ded
            res.notes.append(f"ChatBox 回答偏冗长 ({char_len} > {max_c} 字, -{ded:.1f})")

        for bad in det_checks.get("forbidden_patterns", []):
            if bad in text:
                score -= 20.0
                res.notes.append(f"命中超纲/违禁套路词: {bad}")

        any_list = det_checks.get("must_contain_any", [])
        if any_list:
            hits = sum(1 for kw in any_list if kw.lower() in text.lower())
            if hits == 0:
                score -= 30.0
                res.notes.append("未命中任何核心物理/数学/化学/生物机制关键词")
            elif hits == 1 and len(any_list) >= 4:
                score -= 10.0
                res.notes.append("核心机制关键词覆盖偏少")

        # 检查单美元符号是否偶数闭合（排除转义 \$）
        stripped_blocks = re.sub(r"\$\$.*?\$\$", "", text, flags=re.DOTALL)
        single_dollars = re.findall(r"(?<!\\)\$", stripped_blocks)
        if len(single_dollars) % 2 != 0:
            score -= 10.0
            res.notes.append("Markdown 行内公式 `$` 未成对闭合")

        res.chatbox_rule_score = round(max(0.0, score), 2)

    # 2. Layer 2: 动态参数与理科数值锚点核验
    if not num_checks:
        res.numeric_pass = True
        res.numeric_score = 100.0
        return res

    passed_rules = 0
    for rule in num_checks:
        req_nums = rule.get("required_numbers", [])
        ok = True
        for num_str in req_nums:
            # 允许独立数字或出现在分数/括号/公式中，如 {5}、/5、= 5、-3
            pat = rf"(?<![0-9]){re.escape(str(num_str))}(?![0-9])"
            if not re.search(pat, text):
                ok = False
                res.notes.append(f"未检出标准数值锚点 `{num_str}` ({rule.get('description', '')})")
        if ok:
            passed_rules += 1

    res.numeric_score = round(100.0 * passed_rules / len(num_checks), 2)
    res.numeric_pass = (passed_rules == len(num_checks))
    return res
