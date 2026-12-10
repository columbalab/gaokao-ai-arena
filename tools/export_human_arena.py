#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
零服务器师生双盲校准网页导出器 (`export_human_arena.py`)

功能：
  从任意一次评测结果 `results.json` 中自动抽样 N 组模型成对答卷，随机打乱左右顺序并彻底抹去模型身份，
  生成单文件可离线/微信群直接打开的 `human_blind_arena.html`（内置 KaTeX 公式渲染与一键复制投票结果码），
  同时在本地保留私密揭盲表 `human_arena_key.json`，供 `compute_human_agreement.py` 计算人机一致性 Cohen's kappa。
"""

from __future__ import annotations
import argparse
import base64
import html
import json
from pathlib import Path
import random
from typing import Any, Dict, List


def load_prompts_map(dataset_path: Path) -> Dict[str, str]:
    mp: Dict[str, str] = {}
    if not dataset_path.exists():
        return mp
    with dataset_path.open("r", encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            obj = json.loads(ln)
            turns = obj.get("turns") or []
            mp[obj["id"]] = "\n\n【追问/第二视角】\n".join(turns)
    return mp


def main() -> None:
    parser = argparse.ArgumentParser(description="导出零服务器师生双盲 PK 校准网页")
    parser.add_argument("--results", type=Path, required=True, help="runs/<run_id>/results.json 路径")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "dataset" / "gd_stem_bench.jsonl",
        help="题库 JSONL 路径",
    )
    parser.add_argument("--max-pairs", type=int, default=12, help="抽取双盲对比题组数量（建议 10~15 组，师生 6 分钟填完）")
    parser.add_argument("--seed", type=int, default=202612, help="随机打乱左右位置的种子")
    args = parser.parse_args()

    rng = random.Random(args.seed)
    data = json.loads(args.results.read_text(encoding="utf-8"))
    prompts_map = load_prompts_map(args.dataset)
    details: List[Dict[str, Any]] = data.get("details") or []
    pw_matches: List[Dict[str, Any]] = data.get("pairwise_matches") or []

    # 按 case_id 聚合各模型答卷
    by_case: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for r in details:
        if not str(r.get("raw_text", "")).strip():
            continue
        by_case.setdefault(r["case_id"], {})[r["model"]] = r

    # 优先从已有 AI 成对评判记录中抽样（便于直接逐对计算人机一致性 kappa）
    candidates_pool: List[Dict[str, Any]] = []
    seen = set()
    for m in pw_matches:
        cid = m["case_id"]
        m1, m2 = m["model_1"], m["model_2"]
        key = (cid, tuple(sorted([m1, m2])))
        if key in seen or cid not in by_case:
            continue
        if m1 not in by_case[cid] or m2 not in by_case[cid]:
            continue
        seen.add(key)
        candidates_pool.append({
            "case_id": cid,
            "m1": m1,
            "m2": m2,
            "ai_winner": m["winner"],
        })

    # 若无现成 pairwise 记录，则自动从同题不同得分模型构造对比对
    if not candidates_pool:
        for cid, m_dict in by_case.items():
            ms = list(m_dict.keys())
            for i in range(len(ms)):
                for j in range(i + 1, len(ms)):
                    m1, m2 = ms[i], ms[j]
                    s1, s2 = m_dict[m1]["final_score"], m_dict[m2]["final_score"]
                    ai_w = m1 if s1 - s2 > 2.0 else (m2 if s2 - s1 > 2.0 else "TIE")
                    candidates_pool.append({"case_id": cid, "m1": m1, "m2": m2, "ai_winner": ai_w})

    # 优先抽取 S1 文本题（阅读最快）+ 适量 S2 讲义题，打乱后截取 max_pairs
    s1_pool = [x for x in candidates_pool if x["case_id"].startswith("S1_")]
    other_pool = [x for x in candidates_pool if not x["case_id"].startswith("S1_")]
    rng.shuffle(s1_pool)
    rng.shuffle(other_pool)
    selected = (s1_pool[: max(1, int(args.max_pairs * 0.7))] + other_pool)[: args.max_pairs]

    arena_items = []
    secret_key = []

    for idx, item in enumerate(selected, 1):
        cid = item["case_id"]
        m1, m2 = item["m1"], item["m2"]
        # 随机决定谁在左、谁在右
        if rng.random() < 0.5:
            left_m, right_m = m1, m2
        else:
            left_m, right_m = m2, m1

        r_left = by_case[cid][left_m]
        r_right = by_case[cid][right_m]

        ai_side = "TIE"
        if item["ai_winner"] == left_m:
            ai_side = "L"
        elif item["ai_winner"] == right_m:
            ai_side = "R"

        pid = f"P{idx:02d}"
        secret_key.append({
            "pair_id": pid,
            "case_id": cid,
            "subject": r_left["subject"],
            "title": r_left["title"],
            "left_model": left_m,
            "right_model": right_m,
            "ai_judge_choice": ai_side,
        })

        arena_items.append({
            "pair_id": pid,
            "subject": r_left["subject"],
            "scenario": "日常答疑 (ChatBox)" if cid.startswith("S1_") else "讲义/题集源码节选 (.tex)",
            "title": r_left["title"],
            "prompt": prompts_map.get(cid, r_left["title"])[:1400],
            "left_text": r_left["raw_text"][:4500],
            "right_text": r_right["raw_text"][:4500],
        })

    out_dir = args.results.parent
    key_path = out_dir / "human_arena_key.json"
    key_path.write_text(json.dumps(secret_key, ensure_ascii=False, indent=2), encoding="utf-8")

    # 生成零服务器交互式双盲投票页
    cards_html = []
    for idx, it in enumerate(arena_items, 1):
        pid = it["pair_id"]
        cards_html.append(f"""
    <div class="match-card" data-pid="{pid}">
      <div class="match-head">
        <span class="badge">{html.escape(it['subject'])} · {html.escape(it['scenario'])}</span>
        <strong>第 {idx}/{len(arena_items)} 组：{html.escape(it['title'])}</strong>
      </div>
      <div class="prompt-box"><strong>【学生提问 / 任务背景】</strong><div class="math-content">{html.escape(it['prompt'])}</div></div>
      <div class="cols">
        <div class="col">
          <div class="col-title">匿名答卷【左】</div>
          <div class="ans-body math-content">{html.escape(it['left_text'])}</div>
        </div>
        <div class="col">
          <div class="col-title">匿名答卷【右】</div>
          <div class="ans-body math-content">{html.escape(it['right_text'])}</div>
        </div>
      </div>
      <div class="vote-bar">
        <div class="q-group">
          <span class="q-label">1. 教学适用度选择：</span>
          <label><input type="radio" name="win_{pid}" value="L"> 答卷【左】更好</label>
          <label><input type="radio" name="win_{pid}" value="TIE"> 难分伯仲</label>
          <label><input type="radio" name="win_{pid}" value="R"> 答卷【右】更好</label>
        </div>
        <div class="q-group">
          <span class="q-label">2. 科学性排雷（选填）：</span>
          <select id="err_{pid}">
            <option value="NONE">均无明显科学错误</option>
            <option value="L_ERR">答卷【左】有科学/超纲错误</option>
            <option value="R_ERR">答卷【右】有科学/超纲错误</option>
            <option value="BOTH_ERR">两边都有错误</option>
          </select>
        </div>
      </div>
    </div>""")

    html_page = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>高中理科 AI 辅助教学表现 · 师生双盲评审问卷</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js"
  onload="renderMathInElement(document.body, {{delimiters:[{{left:'$$',right:'$$',display:true}},{{left:'$',right:'$',display:false}},{{left:'\\\\[',right:'\\\\]',display:true}},{{left:'\\\\(',right:'\\\\)',display:false}}]}});"></script>
<style>
  body {{ font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif; background:#f1f5f9; color:#0f172a; margin:0; padding:24px 16px; line-height:1.6; }}
  .wrap {{ max-width:1240px; margin:0 auto; }}
  .hero {{ background:#ffffff; border-radius:12px; padding:20px 24px; margin-bottom:20px; border:1px solid #cbd5e1; }}
  .hero h1 {{ margin:0 0 8px 0; font-size:21px; }}
  .meta-row {{ display:flex; gap:14px; flex-wrap:wrap; margin-top:12px; align-items:center; font-size:14px; }}
  .meta-row input, .meta-row select {{ padding:6px 10px; border:1px solid #cbd5e1; border-radius:6px; }}
  .match-card {{ background:#ffffff; border-radius:12px; padding:18px 20px; margin-bottom:20px; border:1px solid #cbd5e1; }}
  .match-head {{ display:flex; align-items:center; gap:10px; margin-bottom:10px; font-size:16px; }}
  .badge {{ background:#dbeafe; color:#1d4ed8; font-size:12px; font-weight:600; padding:2px 9px; border-radius:999px; }}
  .prompt-box {{ background:#f8fafc; border-left:4px solid #3b82f6; padding:10px 14px; border-radius:6px; font-size:13.5px; margin-bottom:14px; white-space:pre-wrap; }}
  .cols {{ display:grid; grid-template-columns:1fr 1fr; gap:14px; }}
  @media (max-width:860px) {{ .cols {{ grid-template-columns:1fr; }} }}
  .col {{ border:1px solid #e2e8f0; border-radius:8px; background:#fcfcfd; display:flex; flex-direction:column; }}
  .col-title {{ background:#f1f5f9; padding:8px 12px; font-weight:600; font-size:13.5px; border-bottom:1px solid #e2e8f0; }}
  .ans-body {{ padding:12px 14px; font-size:13.5px; max-height:420px; overflow-y:auto; white-space:pre-wrap; word-break:break-word; }}
  .vote-bar {{ margin-top:14px; padding-top:12px; border-top:1px dashed #cbd5e1; display:flex; flex-wrap:wrap; justify-content:space-between; gap:12px; font-size:14px; }}
  .q-group {{ display:flex; align-items:center; gap:12px; flex-wrap:wrap; }}
  .q-label {{ font-weight:600; color:#1e293b; }}
  .submit-box {{ background:#ffffff; border-radius:12px; padding:20px 24px; border:2px solid #2563eb; text-align:center; }}
  button.btn {{ background:#2563eb; color:#fff; border:none; border-radius:8px; padding:10px 22px; font-size:15px; font-weight:600; cursor:pointer; margin:6px; }}
  button.btn.sec {{ background:#0f172a; }}
  textarea#outCode {{ width:100%; height:84px; margin-top:12px; font-family:monospace; font-size:12px; padding:8px; box-sizing:border-box; border-radius:6px; border:1px solid #cbd5e1; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="hero">
    <h1>高中理科 AI 辅助学习与讲义生成 · 师生双盲评审台</h1>
    <div style="font-size:13.5px;color:#475569;">本问卷由课题实验组自动抽样生成，所有模型身份与左右顺序均已随机盲化。每题只需凭您的真实教学/学习体感选择哪一份更清晰准确，全程约需 5~8 分钟。</div>
    <div class="meta-row">
      <label>您的身份：
        <select id="raterRole">
          <option value="student">高中同学</option>
          <option value="teacher">科任教师</option>
          <option value="member">课题组成员</option>
        </select>
      </label>
      <label>昵称/编号（选填）：<input type="text" id="raterName" placeholder="如：高二3班张同学"></label>
    </div>
  </div>

  {''.join(cards_html)}

  <div class="submit-box">
    <div>全部选完后，点击下方按钮生成评审结果码，<strong>直接粘贴发回课题组微信/飞书群</strong>即可（无需注册登录）：</div>
    <button class="btn" onclick="exportCode(true)">生成并一键复制结果码</button>
    <button class="btn sec" onclick="downloadJson()">或者下载结果 .json 文件</button>
    <textarea id="outCode" readonly placeholder="点击上方按钮后，您的投票结果码会显示在这里……"></textarea>
  </div>
</div>

<script>
function collectPayload() {{
  const votes = {{}};
  let answered = 0;
  document.querySelectorAll('.match-card').forEach(card => {{
    const pid = card.dataset.pid;
    const checked = document.querySelector('input[name="win_' + pid + '"]:checked');
    const err = document.getElementById('err_' + pid).value;
    if (checked) answered++;
    votes[pid] = {{ choice: checked ? checked.value : null, error_flag: err }};
  }});
  return {{
    payload: {{
      role: document.getElementById('raterRole').value,
      rater: document.getElementById('raterName').value || 'anon',
      timestamp: new Date().toISOString(),
      votes: votes
    }},
    answered: answered,
    total: document.querySelectorAll('.match-card').length
  }};
}}

function exportCode(copyNow) {{
  const res = collectPayload();
  const jsonStr = JSON.stringify(res.payload);
  const b64 = "ARENA_V1:" + btoa(unescape(encodeURIComponent(jsonStr)));
  const box = document.getElementById('outCode');
  box.value = b64;
  if (copyNow) {{
    navigator.clipboard.writeText(b64).then(() => {{
      alert('已复制结果码（已完成 ' + res.answered + '/' + res.total + ' 题）！请直接粘贴发给课题组同学。');
    }}).catch(() => {{
      box.select();
      alert('请手动全选文本框复制结果码（已完成 ' + res.answered + '/' + res.total + ' 题）。');
    }});
  }}
}}

function downloadJson() {{
  const res = collectPayload();
  const blob = new Blob([JSON.stringify(res.payload, null, 2)], {{type:'application/json'}});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'blind_vote_' + (res.payload.rater || 'anon') + '.json';
  a.click();
}}
</script>
</body>
</html>"""

    arena_path = out_dir / "human_blind_arena.html"
    arena_path.write_text(html_page, encoding="utf-8")
    print(f"[OK] 导出师生双盲网页成功 ({len(arena_items)} 组盲测题) -> {arena_path}")
    print(f"[OK] 私密揭盲对照表已保存 -> {key_path}")


if __name__ == "__main__":
    main()
