#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
人—机评审一致性统计脚本 (`compute_human_agreement.py`)

读取 `human_arena_key.json` 与回收的师生投票码（支持贴在同一个 `.txt` 文件里每行一条 `ARENA_V1:...`，或存放 `.json` 的文件夹），
自动计算课题论文所需的两项核心统计效度指标：
  1. 人类多数票 vs AI 裁判的一致率 (Raw Agreement) 与 **Cohen's kappa (κ)**
  2. 人类盲评各模型净胜率榜 vs AI 裁判得分榜
"""

from __future__ import annotations
import argparse
import base64
from collections import Counter
import json
import os
from pathlib import Path
from typing import Any, Dict, List
import urllib.request


def deduplicate_by_session(subs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    由于前端开启了『每答1题自动后台增量存盘』，同一位答题人 (session_id) 会产生多条递增快照记录。
    按 session_id 去重，仅保留每个会话 answered_count 最多 / 时间最新的一条最终快照！
    """
    by_sid: Dict[str, Dict[str, Any]] = {}
    legacy_no_sid: List[Dict[str, Any]] = []
    for s in subs:
        sid = s.get("session_id")
        if not sid:
            legacy_no_sid.append(s)
            continue
        prev = by_sid.get(sid)
        if prev is None:
            by_sid[sid] = s
        else:
            cur_key = (int(s.get("answered_count", 0)), str(s.get("created_at", "")))
            prev_key = (int(prev.get("answered_count", 0)), str(prev.get("created_at", "")))
            if cur_key >= prev_key:
                by_sid[sid] = s
    return list(by_sid.values()) + legacy_no_sid


def fetch_supabase_submissions(supabase_url: str, api_key: str, table: str = "arena_votes") -> List[Dict[str, Any]]:
    url = f"{supabase_url.rstrip('/')}/rest/v1/{table}?select=*&order=created_at.asc"
    headers = {"apikey": api_key}
    if not api_key.startswith("sb_"):
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        rows = json.loads(resp.read().decode("utf-8"))
        valid = [r for r in rows if isinstance(r, dict) and isinstance(r.get("votes"), dict)]
        return deduplicate_by_session(valid)


def parse_submissions(input_path: Path) -> List[Dict[str, Any]]:
    subs: List[Dict[str, Any]] = []
    if input_path.is_dir():
        for p in sorted(input_path.glob("*.json")):
            subs.append(json.loads(p.read_text(encoding="utf-8")))
        return subs

    for ln in input_path.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        if ln.startswith("ARENA_V1:"):
            raw = base64.b64decode(ln.split("ARENA_V1:", 1)[1]).decode("utf-8")
            subs.append(json.loads(raw))
        elif ln.startswith("{"):
            subs.append(json.loads(ln))
    return subs


def cohens_kappa(y1: List[str], y2: List[str], labels: List[str]) -> float:
    n = len(y1)
    if n == 0:
        return 0.0
    po = sum(1 for a, b in zip(y1, y2) if a == b) / n
    pe = sum((y1.count(lbl) / n) * (y2.count(lbl) / n) for lbl in labels)
    if abs(1.0 - pe) < 1e-9:
        return 1.0
    return round((po - pe) / (1.0 - pe), 4)


def main() -> None:
    parser = argparse.ArgumentParser(description="计算师生人工盲评与 AI 裁判的一致性系数 Cohen's kappa")
    parser.add_argument("--key", type=Path, required=True, help="human_arena_key.json 路径")
    parser.add_argument("--votes", type=Path, default=None, help="本地投票 JSON 目录（可选，若走云数据库则无需传）")
    parser.add_argument("--supabase-url", type=str, default=os.environ.get("SUPABASE_URL", ""), help="Supabase Project URL")
    parser.add_argument("--supabase-key", type=str, default=os.environ.get("SUPABASE_SERVICE_ROLE_KEY", ""), help="Supabase Service Role Key")
    args = parser.parse_args()

    key_items = json.loads(args.key.read_text(encoding="utf-8"))
    if args.supabase_url and args.supabase_key:
        subs = fetch_supabase_submissions(args.supabase_url, args.supabase_key)
    elif args.votes:
        subs = parse_submissions(args.votes)
    else:
        raise SystemExit("请传入 --supabase-url / --supabase-key 直接从云端拉库，或传入 --votes 本地目录。")
    if not subs:
        raise SystemExit("未读取到任何有效投票记录。")

    ai_labels: List[str] = []
    human_majority_labels: List[str] = []
    model_wins: Counter = Counter()
    model_games: Counter = Counter()

    for item in key_items:
        pid = item["pair_id"]
        left_m, right_m = item["left_model"], item["right_model"]
        bucket = [s["votes"].get(pid, {}).get("choice") for s in subs if s.get("votes", {}).get(pid, {}).get("choice")]
        if not bucket:
            continue

        for ch in bucket:
            model_games[left_m] += 1
            model_games[right_m] += 1
            if ch == "L":
                model_wins[left_m] += 1.0
            elif ch == "R":
                model_wins[right_m] += 1.0
            else:
                model_wins[left_m] += 0.5
                model_wins[right_m] += 0.5

        maj = Counter(bucket).most_common(1)[0][0]
        ai_labels.append(item["ai_judge_choice"])
        human_majority_labels.append(maj)

    n_pairs = len(ai_labels)
    raw_acc = sum(1 for a, b in zip(ai_labels, human_majority_labels) if a == b) / max(1, n_pairs)
    kappa_3way = cohens_kappa(ai_labels, human_majority_labels, ["L", "R", "TIE"])

    # 严格分出胜负子集（排除两边任一判平局）的方向一致率与二分类 kappa
    decisive_pairs = [(a, h) for a, h in zip(ai_labels, human_majority_labels) if a in ("L", "R") and h in ("L", "R")]
    dec_acc = sum(1 for a, h in decisive_pairs if a == h) / max(1, len(decisive_pairs))
    kappa_2way = cohens_kappa([x[0] for x in decisive_pairs], [x[1] for x in decisive_pairs], ["L", "R"])

    print(f"=== 人—机盲评校准统计报告（回收有效问卷 {len(subs)} 份，覆盖 {n_pairs} 组题目） ===")
    print(f"1. 三分类（左胜/平局/右胜）一致率 : {raw_acc*100:.1f}%  | Cohen's kappa = {kappa_3way:.3f}")
    print(f"2. 决胜子集（剔除平局后）方向一致率: {dec_acc*100:.1f}%  | 决胜 Cohen's kappa = {kappa_2way:.3f}")
    print("\n3. 师生人工盲评真实胜率排行榜：")
    ranked = sorted(model_games.keys(), key=lambda m: model_wins[m] / max(1, model_games[m]), reverse=True)
    for idx, m in enumerate(ranked, 1):
        wr = 100.0 * model_wins[m] / max(1, model_games[m])
        print(f"   #{idx} {m:<22} 人工盲评胜率 = {wr:.1f}% ({model_wins[m]:.1f}/{model_games[m]})")


if __name__ == "__main__":
    main()
