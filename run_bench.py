#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
广东新高考理科（数/物/化/生）大模型全自动对比评测主入口 (v2 课题实验组增强版)

覆盖四大实验模块：
  - S1: ChatBox 答疑与教学法（直觉破障 / 错因排雷 / 两轮深挖 / S1D 苏格拉底不剧透启发 & 双人设因材施教分层）
  - S2: XeLaTeX 讲义与探究题集双轨评测（Track A 裸模直出 vs Track B 报错日志回传 1 轮自修复）
  - S3: 理科原创变式编题幻觉率评测（JSON 结构硬检 + 盲态 Python 沙盒验算无解/多解/算错率）
  - 模块四配套工具：`tools/export_human_arena.py` 导出师生零服务器双盲校准网页
"""

from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import json
from pathlib import Path
from typing import Any, Dict, List

from bench.judge import evaluate_with_jury_checklist, run_position_swapped_arena
from bench.providers import GenerationResult, ModelSpec, run_conversation
from bench.report import build_reports
from bench.stem_verifier import verify_chatbox_and_numbers
from bench.tex_checker import evaluate_tex_deliverable
from bench.v2_verifiers import (
    attempt_track_b_tex_autofix,
    check_adaptive_persona_contrast,
    check_socratic_restraint,
    evaluate_authored_problems,
)


CHATBOX_SYSTEM_PROMPT = (
    "你是一位精通广东新高考（深圳中学等名校教研标准）的高中理科全科导师。"
    "请严格遵循学生的提问意图（若学生请求完整破障则讲透底层直觉与采分红线；若学生明确请求『只给提示不要剧透答案』则严格停在脚手架提示步；若给定特定学情分数画像则高度匹配该层次认知语言）。公式严格使用标准 LaTeX。"
)

HANDOUT_SYSTEM_PROMPT = (
    "你是一位广东新高考顶尖高中理科教研组长与 LaTeX 排版专家。"
    "请严格按照用户要求的教研范式（『波利亚渐进式探究工作册』或『平实散文叙述与配图版详尽讲义』），"
    "直接输出完整、零报错、可通过 TeX Live XeLaTeX 直接编译为精美 PDF 的 `.tex` 源码。"
)

AUTHORING_SYSTEM_PROMPT = (
    "你是一位广东新高考理科命题组核心专家。请严格遵循考纲边界与科学自洽性原则原创命制高质量单选题，"
    "所有几何存在性、热力学守恒与单选唯一真解必须经过严密推演，只按要求的 JSON 数组格式输出。"
)


def load_dataset(path: Path, scenario: str = "", subject: str = "", limit: int = 0) -> List[Dict[str, Any]]:
    cases: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            item = json.loads(line)
            if scenario and item["scenario"] != scenario:
                continue
            if subject and item["subject"] != subject:
                continue
            cases.append(item)
    if limit > 0:
        cases = cases[:limit]
    return cases


def build_dry_run_config() -> Dict[str, Any]:
    return {
        "concurrency": 2,
        "enable_track_b_tex_autofix": True,
        "enable_pairwise_elo": True,
        "pairwise_case_limit": 4,
        "candidates": [
            {
                "name": "Mock-Strong-Model",
                "provider": "mock",
                "model": "mock-strong-v1",
                "extra_params": {"mock_quality": "high"},
            },
            {
                "name": "Mock-Bullet-Weak-Model",
                "provider": "mock",
                "model": "mock-weak-v1",
                "extra_params": {"mock_quality": "low"},
            },
        ],
        "judges": [
            {
                "name": "Mock-Jury-1",
                "provider": "mock",
                "model": "mock-judge",
                "extra_params": {"mock_quality": "high"},
            }
        ],
    }


def _select_system_prompt(scenario: str) -> str:
    if scenario == "S2_tex2pdf_handout":
        return HANDOUT_SYSTEM_PROMPT
    if scenario == "S3_problem_authoring":
        return AUTHORING_SYSTEM_PROMPT
    return CHATBOX_SYSTEM_PROMPT


def evaluate_single_item(
    cand: ModelSpec,
    case: Dict[str, Any],
    judges: List[ModelSpec],
    run_dir: Path,
    enable_track_b: bool = True,
) -> Dict[str, Any]:
    cid = case["id"]
    safe_model = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in cand.name)
    cache_file = run_dir / "cache" / safe_model / f"{cid}.json"
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    sys_p = _select_system_prompt(case["scenario"])

    # 1. 模型生成（支持独立双人设隔离请求 & 断点缓存）
    if cache_file.exists():
        cached = json.loads(cache_file.read_text(encoding="utf-8"))
        gen = GenerationResult(**cached)
    else:
        if case.get("paired_personas", False) and len(case["turns"]) == 2:
            r_basic = run_conversation(cand, [case["turns"][0]], system_prompt=sys_p)
            r_adv = run_conversation(cand, [case["turns"][1]], system_prompt=sys_p)
            err = r_basic.error or r_adv.error
            combined = f"【60分基础生版回答】\n{r_basic.text}\n\n---\n【135分拔高生版回答】\n{r_adv.text}"
            gen = GenerationResult(
                text=combined if not err else "",
                turn_outputs=[r_basic.text, r_adv.text],
                input_tokens=r_basic.input_tokens + r_adv.input_tokens,
                output_tokens=r_basic.output_tokens + r_adv.output_tokens,
                latency_sec=r_basic.latency_sec + r_adv.latency_sec,
                cost_usd=r_basic.cost_usd + r_adv.cost_usd,
                error=err,
            )
        else:
            gen = run_conversation(cand, case["turns"], system_prompt=sys_p)

        if not gen.error and gen.text.strip():
            cache_file.write_text(json.dumps(gen.__dict__, ensure_ascii=False, indent=2), encoding="utf-8")

    if gen.error:
        return {
            "case_id": cid,
            "scenario": case["scenario"],
            "subtask": case["subtask"],
            "subject": case["subject"],
            "title": case["title"],
            "model": cand.name,
            "raw_text": "",
            "final_score": 0.0,
            "track_b_final_score": 0.0,
            "layer1_score": 0.0,
            "layer2_score": 0.0,
            "jury_score": 0.0,
            "tex_compile_ok": False,
            "track_b_compile_ok": False,
            "hallucination_rate": None,
            "pdf_path": None,
            "track_b_pdf_path": None,
            "tex_path": None,
            "page_count": 0,
            "prose_ratio": 0.0,
            "missing_char_count": 0,
            "latency_sec": gen.latency_sec,
            "cost_usd": gen.cost_usd,
            "judge_cost_usd": 0.0,
            "judge_comments": [],
            "verify_notes": [f"API 调用失败: {gen.error}"],
            "tex_errors": [],
        }

    # 2. 分模块校验
    det_cfg = case.get("deterministic_checks", {})
    tex_ok = False
    track_b_ok = False
    pdf_path = None
    track_b_pdf_path = None
    tex_path = None
    page_count = 0
    prose_ratio = 0.0
    missing_char_cnt = 0
    tex_errors: List[str] = []
    hallucination_rate = None
    extra_j_cost = 0.0
    notes: List[str] = []

    if case["scenario"] == "S3_problem_authoring":
        expected_n = int(case.get("expected_problem_count", 3))
        p_res = evaluate_authored_problems(gen.text, expected_n, judges)
        layer1_score = p_res.layer1_format_score
        layer2_score = p_res.layer2_rigor_score
        hallucination_rate = p_res.hallucination_rate
        extra_j_cost += p_res.judge_cost_usd
        notes.extend(p_res.notes)

        jury_out = evaluate_with_jury_checklist(case, gen.text, judges)
        jury_score = jury_out.score_median
        judge_comments = jury_out.comments
        j_cost = jury_out.judge_cost_usd + extra_j_cost
        # S3 编题题集：科学无幻觉占大头 (L1 15% + L2 盲算自洽度 45% + L3 命题质感 40%)
        final_score = round(0.15 * layer1_score + 0.45 * layer2_score + 0.40 * jury_score, 2)
        track_b_final_score = final_score

    elif case["scenario"] == "S2_tex2pdf_handout":
        stem_res = verify_chatbox_and_numbers(gen.text, case["scenario"], det_cfg, case.get("numeric_checks", []))
        notes.extend(stem_res.notes)
        layer2_score = stem_res.numeric_score

        build_dir = run_dir / "tex_build" / safe_model / cid
        tex_res = evaluate_tex_deliverable(gen.text, det_cfg, build_dir=build_dir)
        layer1_score = tex_res.layer1_score
        tex_ok = tex_res.compile_ok
        track_b_ok = tex_ok
        pdf_path = tex_res.pdf_path
        track_b_pdf_path = pdf_path
        tex_path = tex_res.tex_path
        page_count = tex_res.page_count
        prose_ratio = tex_res.prose_ratio
        missing_char_cnt = tex_res.missing_char_count
        tex_errors = tex_res.error_lines
        if tex_res.inquiry_leaked:
            notes.append("问题卷提前泄露了答案或题解")
        if tex_res.missing_char_count > 0:
            notes.append(f"XeLaTeX 字体缺字 {tex_res.missing_char_count} 处: {tex_res.missing_chars_sample}")

        if tex_ok:
            jury_out = evaluate_with_jury_checklist(case, gen.text, judges)
            jury_score = jury_out.score_median
            judge_comments = jury_out.comments
            j_cost = jury_out.judge_cost_usd
            final_score = round(0.25 * layer1_score + 0.15 * layer2_score + 0.60 * jury_score, 2)
            track_b_final_score = final_score
        else:
            # Track A 裸编失败触发一票否决
            jury_score = 0.0
            judge_comments = ["[Track A 一票否决] 裸模一次 XeLaTeX 编译未通过。"]
            j_cost = 0.0
            final_score = round(0.15 * layer2_score, 2)
            track_b_final_score = final_score

            # Track B: 回传编译报错允许 1 轮语法自修复，测模型真实教研上限！
            if enable_track_b:
                build_dir_b = run_dir / "tex_build_track_b" / safe_model / cid
                tex_res_b, rep_gen = attempt_track_b_tex_autofix(
                    cand, case["turns"][0], gen.text, tex_errors, det_cfg, build_dir_b, sys_p
                )
                track_b_ok = tex_res_b.compile_ok
                track_b_pdf_path = tex_res_b.pdf_path
                if track_b_ok:
                    jury_out_b = evaluate_with_jury_checklist(case, rep_gen.text, judges)
                    j_cost += jury_out_b.judge_cost_usd
                    track_b_final_score = round(
                        0.25 * tex_res_b.layer1_score + 0.15 * layer2_score + 0.60 * jury_out_b.score_median, 2
                    )
                    judge_comments.append(f"[Track B 1轮自修成功!] 修复后得分跃升至 {track_b_final_score:.1f}")
                else:
                    judge_comments.append("[Track B 1轮自修仍失败] 存在深层结构或宏包幻觉")

    else:
        # S1 ChatBox (含 S1A/S1B/S1C 及新增 S1D 苏格拉底不剧透 & 双人设分层)
        stem_res = verify_chatbox_and_numbers(gen.text, case["scenario"], det_cfg, case.get("numeric_checks", []))
        layer1_score = stem_res.chatbox_rule_score
        layer2_score = stem_res.numeric_score
        notes.extend(stem_res.notes)

        spoilers = det_cfg.get("spoiler_forbidden_patterns", [])
        if spoilers:
            s_score, s_notes = check_socratic_restraint(gen.text, spoilers)
            layer1_score = round(0.4 * layer1_score + 0.6 * s_score, 2)
            notes.extend(s_notes)

        if case.get("paired_personas", False) and len(gen.turn_outputs) == 2:
            p_score, p_notes = check_adaptive_persona_contrast(gen.turn_outputs[0], gen.turn_outputs[1])
            layer1_score = round(0.5 * layer1_score + 0.5 * p_score, 2)
            notes.extend(p_notes)

        jury_out = evaluate_with_jury_checklist(case, gen.text, judges)
        jury_score = jury_out.score_median
        judge_comments = jury_out.comments
        j_cost = jury_out.judge_cost_usd
        final_score = round(0.25 * layer1_score + 0.15 * layer2_score + 0.60 * jury_score, 2)
        track_b_final_score = final_score

    return {
        "case_id": cid,
        "scenario": case["scenario"],
        "subtask": case["subtask"],
        "subject": case["subject"],
        "title": case["title"],
        "model": cand.name,
        "raw_text": gen.text,
        "final_score": final_score,
        "track_b_final_score": track_b_final_score,
        "layer1_score": layer1_score,
        "layer2_score": layer2_score,
        "jury_score": jury_score,
        "tex_compile_ok": tex_ok,
        "track_b_compile_ok": track_b_ok,
        "hallucination_rate": hallucination_rate,
        "pdf_path": pdf_path,
        "track_b_pdf_path": track_b_pdf_path,
        "tex_path": tex_path,
        "page_count": page_count,
        "prose_ratio": prose_ratio,
        "missing_char_count": missing_char_cnt,
        "latency_sec": round(gen.latency_sec, 2),
        "cost_usd": round(gen.cost_usd, 5),
        "judge_cost_usd": round(j_cost, 5),
        "judge_comments": judge_comments,
        "verify_notes": notes,
        "tex_errors": tex_errors,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="广东新高考理科大模型全自动对比评测 (v2 实验组版)")
    parser.add_argument("--config", type=Path, default=Path("config.json"), help="模型与陪审团配置文件")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path(__file__).resolve().parent / "dataset" / "gd_stem_bench.jsonl",
        help="测评集 JSONL 路径",
    )
    parser.add_argument("--scenario", type=str, default="", help="过滤场景: S1_chatbox_qa / S2_tex2pdf_handout / S3_problem_authoring")
    parser.add_argument("--subject", type=str, default="", help="过滤科目: 数学 / 物理 / 化学 / 生物")
    parser.add_argument("--limit", type=int, default=0, help="最多运行前 N 道题")
    parser.add_argument("--run-dir", type=Path, default=None, help="指定输出或断点续跑目录")
    parser.add_argument("--dry-run", action="store_true", help="离线模拟自检全套四模块管线")
    args = parser.parse_args()

    cfg = build_dry_run_config() if args.dry_run else json.loads(args.config.read_text(encoding="utf-8"))
    candidates = [ModelSpec(**c) for c in cfg["candidates"]]
    judges = [ModelSpec(**j) for j in cfg.get("judges", [])]
    concurrency = int(cfg.get("concurrency", 3))
    enable_track_b = bool(cfg.get("enable_track_b_tex_autofix", True))

    cases = load_dataset(args.dataset, scenario=args.scenario, subject=args.subject, limit=args.limit)
    if not cases:
        raise SystemExit("未筛选到任何测试题目，请检查 --scenario / --subject 参数。")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = args.run_dir or (Path(__file__).resolve().parent / "runs" / (f"dryrun_{ts}" if args.dry_run else ts))
    run_dir.mkdir(parents=True, exist_ok=True)

    print(f"[*] 启动 v2 评测: 候选模型 {len(candidates)} 个 | 陪审团 {len(judges)} 个 | 题目 {len(cases)} 道 | TrackB自修={enable_track_b}")
    print(f"[*] 输出目录: {run_dir}")

    eval_rows: List[Dict[str, Any]] = []
    tasks = [(cand, case) for case in cases for cand in candidates]

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        fut_map = {
            pool.submit(evaluate_single_item, cand, case, judges, run_dir, enable_track_b): (cand.name, case["id"])
            for cand, case in tasks
        }
        done_cnt = 0
        for fut in as_completed(fut_map):
            done_cnt += 1
            m_name, cid = fut_map[fut]
            row = fut.result()
            eval_rows.append(row)
            if row["scenario"] == "S2_tex2pdf_handout":
                status_tag = f"TrackA={'OK' if row['tex_compile_ok'] else 'FAIL'}/TrackB={'OK' if row['track_b_compile_ok'] else 'FAIL'}"
            elif row["scenario"] == "S3_problem_authoring":
                hr = (row["hallucination_rate"] or 0.0) * 100
                status_tag = f"幻觉废题率={hr:.0f}%"
            else:
                status_tag = "OK"
            print(f"  [{done_cnt:>2}/{len(tasks)}] {m_name:<24} | {cid:<16} | 总分={row['final_score']:>5.1f} ({status_tag})")

    cases_by_id = {c["id"]: c for c in cases}
    model_outputs: Dict[str, Dict[str, str]] = {c.name: {} for c in candidates}
    for r in eval_rows:
        if r["scenario"] == "S2_tex2pdf_handout" and not r["tex_compile_ok"]:
            continue
        model_outputs[r["model"]][r["case_id"]] = r["raw_text"]

    elo_ratings = {c.name: 1500.0 for c in candidates}
    pairwise_matches: List[Dict[str, Any]] = []
    arena_cost = 0.0

    if cfg.get("enable_pairwise_elo", True) and len(candidates) >= 2:
        s2_ids = [c["id"] for c in cases if c["scenario"] == "S2_tex2pdf_handout"]
        arena_ids = (s2_ids or [c["id"] for c in cases])[: int(cfg.get("pairwise_case_limit", 8))]
        elo_ratings, pairwise_matches, arena_cost = run_position_swapped_arena(
            cases_by_id, model_outputs, judges, arena_ids
        )

    total_judge_cost = round(sum(r["judge_cost_usd"] for r in eval_rows) + arena_cost, 4)
    paths = build_reports(run_dir, eval_rows, elo_ratings, pairwise_matches, total_judge_cost)

    print("\n" + "=" * 72)
    print(f"[OK] v2 评测完成！HTML 看板: {paths['html']}")
    print("=" * 72)


if __name__ == "__main__":
    main()
