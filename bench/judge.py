#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Layer 3: 跨家族三人陪审团 (Cross-Family Jury)
  1. 原子布尔清单打分 (Atomic Boolean Checklist): 将教学法、科学严密性与广东高考采分红线拆解为 0/1 判分项，取多裁判中位数/均值，彻底消除主观 1~10 打分扎堆噪音；
  2. 位置翻转双盲成对竞技场 (Position-Swapped Pairwise Elo): 对同一道题的候选模型两两执行 (A,B) 与 (B,A) 两次盲评，只有两次结论一致才判胜负，否则判平局，计算 Elo 积分。
"""

from __future__ import annotations
from dataclasses import dataclass, field
import json
import re
import statistics
from typing import Any, Dict, List, Tuple

from .providers import ModelSpec, run_conversation


CHECKLIST_JUDGE_SYSTEM = (
    "你是一位拥有15年广东新高考理科（深圳中学等顶尖名校）把关经验的竞赛与高考双修教研员。"
    "请严格根据给定的『原子核查清单（Checklist）』，对匿名候选模型的输出逐条进行客观非黑即白的 True/False 判定。"
    "一旦发现科学性错误、概念混淆、新旧教材术语错用或未满足清单硬性条件，该条必须判为 false。"
    "你必须且只能输出合法的 JSON 对象，不要包含任何多余说明。"
)

PAIRWISE_JUDGE_SYSTEM = (
    "你是一位广东新高考理科资深教研组长。现在对同一道教研/答疑任务有两份匿名答卷【答卷 A】与【答卷 B】。"
    "请重点从：①科学严密性与零幻觉、②直觉启发深度（具象算例破冰 vs 干瘪套路）、③散文式平实叙述可读性（拒绝敷衍PPT提纲）、"
    "④广东新高考卷面采分规范契合度 四个维度对比，选出真正更适合高中生自学或教师直接印发的一份。"
    "只输出合法 JSON：{\"winner\": \"A\" | \"B\" | \"TIE\", \"reason\": \"一句话核心理由\"}。"
)


def _parse_json_object(raw: str) -> Dict[str, Any]:
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, flags=re.DOTALL)
    if fence:
        try:
            return json.loads(fence.group(1))
        except Exception:
            pass
    brace = re.search(r"(\{.*\})", raw, flags=re.DOTALL)
    if brace:
        try:
            return json.loads(brace.group(1))
        except Exception:
            pass
    return {}


@dataclass
class ChecklistJudgeOutput:
    score_median: float = 0.0
    score_mean: float = 0.0
    per_judge_scores: Dict[str, float] = field(default_factory=dict)
    item_pass_rates: List[Dict[str, Any]] = field(default_factory=list)
    comments: List[str] = field(default_factory=list)
    judge_cost_usd: float = 0.0


def evaluate_with_jury_checklist(
    case: Dict[str, Any],
    candidate_text: str,
    judges: List[ModelSpec],
) -> ChecklistJudgeOutput:
    checklist = case.get("judge_checklist", [])
    if not checklist or not candidate_text.strip() or not judges:
        return ChecklistJudgeOutput()

    # 为节省长 TeX 源码评判 Token 并保持完整上下文，截取前 18000 字符（足够覆盖完整 8~12 页讲义源码）
    clipped_ans = candidate_text[:18000]
    checklist_lines = "\n".join(
        f"{idx}. [权重 {it.get('weight', 1)}] {it['item']}"
        for idx, it in enumerate(checklist)
    )
    user_prompt = (
        f"【学科与任务】{case['subject']} · {case['title']}\n"
        f"【原始题目/指令】\n{case['turns'][0]}\n"
        + (f"\n【第2轮追问】\n{case['turns'][1]}\n" if len(case["turns"]) > 1 else "")
        + f"\n====================\n【待评审的匿名模型输出】\n{clipped_ans}\n====================\n\n"
        f"【原子核查清单（共 {len(checklist)} 项）】\n{checklist_lines}\n\n"
        "请严格按以下 JSON 格式返回每一项的核查结果：\n"
        "{\n"
        '  "checklist_results": [\n'
        '    {"index": 0, "pass": true, "reason": "简短依据"}\n'
        "  ],\n"
        '  "overall_comment": "优缺点一句话总结"\n'
        "}"
    )

    total_weight = sum(float(it.get("weight", 1.0)) for it in checklist) or 1.0
    per_judge_scores: Dict[str, float] = {}
    item_votes: List[List[bool]] = [[] for _ in checklist]
    item_reasons: List[List[str]] = [[] for _ in checklist]
    comments: List[str] = []
    total_cost = 0.0

    for j_spec in judges:
        res = run_conversation(j_spec, [user_prompt], system_prompt=CHECKLIST_JUDGE_SYSTEM)
        total_cost += res.cost_usd
        if res.error or not res.text:
            continue

        parsed = _parse_json_object(res.text)
        results_arr = parsed.get("checklist_results") or []
        pass_map: Dict[int, Tuple[bool, str]] = {}
        for entry in results_arr:
            if isinstance(entry, dict) and "index" in entry:
                idx = int(entry["index"])
                pass_map[idx] = (bool(entry.get("pass", False)), str(entry.get("reason", "")))

        earned = 0.0
        for idx, it in enumerate(checklist):
            passed, rsn = pass_map.get(idx, (False, ""))
            item_votes[idx].append(passed)
            if rsn:
                item_reasons[idx].append(f"[{j_spec.name}] {rsn}")
            if passed:
                earned += float(it.get("weight", 1.0))

        j_score = round(100.0 * earned / total_weight, 2)
        per_judge_scores[j_spec.name] = j_score
        if parsed.get("overall_comment"):
            comments.append(f"[{j_spec.name}] {parsed['overall_comment']}")

    if not per_judge_scores:
        return ChecklistJudgeOutput(judge_cost_usd=total_cost)

    vals = list(per_judge_scores.values())
    item_summary = []
    for idx, it in enumerate(checklist):
        votes = item_votes[idx]
        rate = round(sum(1 for v in votes if v) / len(votes), 2) if votes else 0.0
        item_summary.append({
            "item": it["item"],
            "weight": it.get("weight", 1),
            "pass_rate": rate,
            "reasons": item_reasons[idx][:3],
        })

    return ChecklistJudgeOutput(
        score_median=round(float(statistics.median(vals)), 2),
        score_mean=round(float(statistics.mean(vals)), 2),
        per_judge_scores=per_judge_scores,
        item_pass_rates=item_summary,
        comments=comments,
        judge_cost_usd=total_cost,
    )


def _single_pairwise_vote(
    case: Dict[str, Any],
    ans_a: str,
    ans_b: str,
    judge_spec: ModelSpec,
) -> Tuple[str, str, float]:
    prompt = (
        f"【评测题目】{case['subject']} · {case['title']}\n"
        f"【任务要求】\n{case['turns'][0][:2000]}\n\n"
        f"=== 【答卷 A】 ===\n{ans_a[:10000]}\n\n"
        f"=== 【答卷 B】 ===\n{ans_b[:10000]}\n\n"
        "请输出 JSON：{\"winner\": \"A\" 或 \"B\" 或 \"TIE\", \"reason\": \"核心对比理由\"}"
    )
    res = run_conversation(judge_spec, [prompt], system_prompt=PAIRWISE_JUDGE_SYSTEM)
    if res.error:
        return "TIE", f"Judge error: {res.error}", res.cost_usd
    obj = _parse_json_object(res.text)
    w = str(obj.get("winner", "TIE")).upper().strip()
    if w not in ("A", "B", "TIE"):
        w = "TIE"
    return w, str(obj.get("reason", "")), res.cost_usd


def run_position_swapped_arena(
    cases_by_id: Dict[str, Dict[str, Any]],
    model_outputs: Dict[str, Dict[str, str]],
    judges: List[ModelSpec],
    target_case_ids: List[str],
) -> Tuple[Dict[str, float], List[Dict[str, Any]], float]:
    """
    对所有候选模型在指定题目集上做两两位置翻转双盲对比，返回 (elo_ratings, match_records, total_cost_usd)。
    """
    models = list(model_outputs.keys())
    elo: Dict[str, float] = {m: 1500.0 for m in models}
    records: List[Dict[str, Any]] = []
    total_cost = 0.0

    if len(models) < 2 or not judges:
        return elo, records, 0.0

    k_factor = 24.0
    judge_idx = 0

    for cid in target_case_ids:
        case = cases_by_id.get(cid)
        if not case:
            continue
        for i in range(len(models)):
            for j in range(i + 1, len(models)):
                m1, m2 = models[i], models[j]
                t1 = model_outputs[m1].get(cid, "")
                t2 = model_outputs[m2].get(cid, "")
                if not t1.strip() or not t2.strip():
                    continue

                # 轮换使用陪审团中的不同模型，兼顾公平与成本
                j_spec = judges[judge_idx % len(judges)]
                judge_idx += 1

                w_forward, r1, c1 = _single_pairwise_vote(case, t1, t2, j_spec)
                w_reverse, r2, c2 = _single_pairwise_vote(case, t2, t1, j_spec)
                total_cost += (c1 + c2)

                # 只有正序与反序指向同一个真实模型才算有效胜出，否则一律记平局（消除位置偏见）
                if w_forward == "A" and w_reverse == "B":
                    outcome, s1, s2 = m1, 1.0, 0.0
                elif w_forward == "B" and w_reverse == "A":
                    outcome, s1, s2 = m2, 0.0, 1.0
                else:
                    outcome, s1, s2 = "TIE", 0.5, 0.5

                exp1 = 1.0 / (1.0 + 10.0 ** ((elo[m2] - elo[m1]) / 400.0))
                exp2 = 1.0 - exp1
                elo[m1] += k_factor * (s1 - exp1)
                elo[m2] += k_factor * (s2 - exp2)

                records.append({
                    "case_id": cid,
                    "title": case["title"],
                    "model_1": m1,
                    "model_2": m2,
                    "judge": j_spec.name,
                    "winner": outcome,
                    "forward_vote": w_forward,
                    "reverse_vote": w_reverse,
                    "reason": r1 or r2,
                })

    elo = {m: round(v, 1) for m, v in elo.items()}
    return elo, records, round(total_cost, 4)
