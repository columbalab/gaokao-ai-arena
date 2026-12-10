#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成广东新高考理科大模型对比选型看板：
  1. `summary.md` (结构化 Markdown 汇总表与分场景决策建议)
  2. `report.html` (单文件零外部依赖交互式看板：分场景排行榜、XeLaTeX 编译健康度、Elo 积分、逐题对比与 PDF 预览直达链接)
"""

from __future__ import annotations
import html
import json
from pathlib import Path
import statistics
from typing import Any, Dict, List


def _safe_mean(vals: List[float]) -> float:
    return round(float(statistics.mean(vals)), 2) if vals else 0.0


def build_reports(
    run_dir: Path,
    eval_rows: List[Dict[str, Any]],
    elo_ratings: Dict[str, float],
    pairwise_matches: List[Dict[str, Any]],
    judge_cost_usd: float,
) -> Dict[str, str]:
    models = sorted(list({r["model"] for r in eval_rows}))
    leaderboard: List[Dict[str, Any]] = []

    for m in models:
        m_rows = [r for r in eval_rows if r["model"] == m]
        s1_rows = [r for r in m_rows if r["scenario"] == "S1_chatbox_qa"]
        s2_rows = [r for r in m_rows if r["scenario"] == "S2_tex2pdf_handout"]
        s2a_rows = [r for r in m_rows if r["subtask"] == "S2A_polya_inquiry_workbook"]
        s2b_rows = [r for r in m_rows if r["subtask"] == "S2B_prose_lecture_handout"]

        s1_avg = _safe_mean([r["final_score"] for r in s1_rows])
        s2_avg = _safe_mean([r["final_score"] for r in s2_rows])
        s2a_avg = _safe_mean([r["final_score"] for r in s2a_rows])
        s2b_avg = _safe_mean([r["final_score"] for r in s2b_rows])

        # 按预设权重：S1 占 40%，S2 占 60%（若只跑了单一场景则取实际均值）
        if s1_rows and s2_rows:
            overall = round(0.40 * s1_avg + 0.60 * s2_avg, 2)
        else:
            overall = _safe_mean([r["final_score"] for r in m_rows])

        tex_pass_cnt = sum(1 for r in s2_rows if r.get("tex_compile_ok"))
        tex_pass_rate = round(100.0 * tex_pass_cnt / len(s2_rows), 1) if s2_rows else 0.0
        avg_prose = _safe_mean([r.get("prose_ratio", 0.0) * 100.0 for r in s2b_rows])
        missing_glyph_total = sum(int(r.get("missing_char_count", 0)) for r in s2_rows)
        avg_lat_s1 = _safe_mean([r.get("latency_sec", 0.0) for r in s1_rows])
        avg_lat_s2 = _safe_mean([r.get("latency_sec", 0.0) for r in s2_rows])
        gen_cost = round(sum(float(r.get("cost_usd", 0.0)) for r in m_rows), 4)

        leaderboard.append({
            "model": m,
            "overall": overall,
            "s1_avg": s1_avg,
            "s2_avg": s2_avg,
            "s2a_avg": s2a_avg,
            "s2b_avg": s2b_avg,
            "elo": elo_ratings.get(m, 1500.0),
            "tex_pass_rate": tex_pass_rate,
            "avg_prose_pct": avg_prose,
            "missing_glyph_total": missing_glyph_total,
            "avg_lat_s1": avg_lat_s1,
            "avg_lat_s2": avg_lat_s2,
            "gen_cost_usd": gen_cost,
        })

    leaderboard.sort(key=lambda x: x["overall"], reverse=True)

    best_overall = max(leaderboard, key=lambda x: x["overall"])["model"] if leaderboard else "-"
    best_s1 = max(leaderboard, key=lambda x: x["s1_avg"])["model"] if leaderboard else "-"
    best_s2a = max(leaderboard, key=lambda x: x["s2a_avg"])["model"] if leaderboard else "-"
    best_s2b = max(leaderboard, key=lambda x: x["s2b_avg"])["model"] if leaderboard else "-"

    # 1. 写入 Markdown 汇总
    md_lines = [
        "# 广东新高考理科大模型全自动评测报告",
        "",
        "## 一、 分场景选型结论（自动决策）",
        "",
        f"- **综合总冠军（S1 40% + S2 60%）**：**`{best_overall}`**",
        f"- **日常随手追问（ChatBox 破障/排雷）首选**：**`{best_s1}`**",
        f"- **数/物波利亚引导式探究题集（`.tex` 具象破冰+无痕落地）首选**：**`{best_s2a}`**",
        f"- **生/化/物详尽叙述版讲义（`.tex` 平实散文风+TikZ+1分采分红线）首选**：**`{best_s2b}`**",
        f"- **陪审团评审累计 API 成本**：`${judge_cost_usd:.4f}`",
        "",
        "## 二、 核心指标总榜",
        "",
        "| 排名 | 模型 | 综合总分 | S1 随手追问 | S2A 探究题集 | S2B 详尽讲义 | 双盲 Elo | XeLaTeX 一次编译率 | S2B 散文叙述比 | 缺字警告总数 | S1均耗(s) | S2均耗(s) | 生成费用($) |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for idx, row in enumerate(leaderboard, 1):
        md_lines.append(
            f"| {idx} | **{row['model']}** | **{row['overall']:.2f}** | {row['s1_avg']:.2f} | "
            f"{row['s2a_avg']:.2f} | {row['s2b_avg']:.2f} | {row['elo']:.1f} | "
            f"{row['tex_pass_rate']:.1f}% | {row['avg_prose_pct']:.1f}% | {row['missing_glyph_total']} | "
            f"{row['avg_lat_s1']:.1f}s | {row['avg_lat_s2']:.1f}s | ${row['gen_cost_usd']:.4f} |"
        )

    md_path = run_dir / "summary.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    # 2. 写入单文件交互式 HTML 看板
    lb_rows_html = []
    for idx, row in enumerate(leaderboard, 1):
        badge = "🏆" if idx == 1 else f"#{idx}"
        tex_cls = "good" if row["tex_pass_rate"] >= 90 else ("warn" if row["tex_pass_rate"] >= 70 else "bad")
        lb_rows_html.append(f"""
        <tr>
          <td><strong>{badge}</strong></td>
          <td><strong>{html.escape(row['model'])}</strong></td>
          <td class="num highlight">{row['overall']:.2f}</td>
          <td class="num">{row['s1_avg']:.2f}</td>
          <td class="num">{row['s2a_avg']:.2f}</td>
          <td class="num">{row['s2b_avg']:.2f}</td>
          <td class="num">{row['elo']:.1f}</td>
          <td class="num {tex_cls}">{row['tex_pass_rate']:.1f}%</td>
          <td class="num">{row['avg_prose_pct']:.1f}%</td>
          <td class="num">{row['missing_glyph_total']}</td>
          <td class="num">{row['avg_lat_s1']:.1f}s / {row['avg_lat_s2']:.1f}s</td>
          <td class="num">${row['gen_cost_usd']:.4f}</td>
        </tr>""")

    detail_rows_html = []
    for r in sorted(eval_rows, key=lambda x: (x["case_id"], -x["final_score"])):
        links = []
        if r.get("pdf_path"):
            pdf_uri = Path(r["pdf_path"]).as_uri()
            links.append(f'<a href="{html.escape(pdf_uri)}" target="_blank" class="pill good">打开 PDF ({r.get("page_count",0)}页)</a>')
        elif r["scenario"] == "S2_tex2pdf_handout":
            links.append('<span class="pill bad">编译失败</span>')

        if r.get("tex_path"):
            tex_uri = Path(r["tex_path"]).as_uri()
            links.append(f'<a href="{html.escape(tex_uri)}" target="_blank" class="pill">查看 .tex</a>')

        comment_str = "；".join(r.get("judge_comments", []) + r.get("verify_notes", []) + r.get("tex_errors", [])[:2])
        detail_rows_html.append(f"""
        <tr data-scenario="{html.escape(r['scenario'])}" data-subject="{html.escape(r['subject'])}">
          <td><code>{html.escape(r['case_id'])}</code><br><small>{html.escape(r['subject'])}</small></td>
          <td>{html.escape(r['title'])}</td>
          <td><strong>{html.escape(r['model'])}</strong></td>
          <td class="num"><strong>{r['final_score']:.1f}</strong></td>
          <td class="num">{r['layer1_score']:.1f}</td>
          <td class="num">{r['layer2_score']:.1f}</td>
          <td class="num">{r['jury_score']:.1f}</td>
          <td>{' '.join(links) if links else '<span class="muted">ChatBox 文本</span>'}</td>
          <td class="notes">{html.escape(comment_str[:280])}</td>
        </tr>""")

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>广东新高考理科大模型全自动评测看板</title>
<style>
  :root {{ --bg:#f8fafc; --card:#ffffff; --ink:#0f172a; --muted:#64748b; --accent:#2563eb; --good:#16a34a; --warn:#d97706; --bad:#dc2626; --border:#e2e8f0; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; background:var(--bg); color:var(--ink); margin:0; padding:28px 36px; line-height:1.55; }}
  h1 {{ margin:0 0 6px 0; font-size:24px; }}
  .sub {{ color:var(--muted); margin-bottom:22px; font-size:14px; }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:14px; margin-bottom:24px; }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:10px; padding:16px 18px; box-shadow:0 1px 2px rgba(0,0,0,0.03); }}
  .card .k {{ font-size:12px; color:var(--muted); text-transform:uppercase; letter-spacing:0.04em; }}
  .card .v {{ font-size:20px; font-weight:700; color:var(--accent); margin-top:4px; }}
  .section {{ background:var(--card); border:1px solid var(--border); border-radius:10px; padding:20px; margin-bottom:24px; overflow-x:auto; }}
  h2 {{ margin:0 0 14px 0; font-size:17px; }}
  table {{ width:100%; border-collapse:collapse; font-size:13.5px; }}
  th, td {{ border-bottom:1px solid var(--border); padding:10px 10px; text-align:left; vertical-align:top; }}
  th {{ background:#f1f5f9; font-weight:600; white-space:nowrap; }}
  td.num {{ text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }}
  td.highlight {{ font-size:15px; color:var(--accent); font-weight:700; }}
  td.good {{ color:var(--good); font-weight:600; }}
  td.warn {{ color:var(--warn); font-weight:600; }}
  td.bad {{ color:var(--bad); font-weight:600; }}
  td.notes {{ color:#334155; font-size:12.5px; max-width:360px; }}
  .pill {{ display:inline-block; padding:2px 8px; border-radius:999px; font-size:12px; text-decoration:none; border:1px solid var(--border); color:var(--ink); background:#f8fafc; margin-right:4px; }}
  .pill.good {{ background:#dcfce7; border-color:#86efac; color:#166534; }}
  .pill.bad {{ background:#fee2e2; border-color:#fca5a5; color:#991b1b; }}
  .filters {{ margin-bottom:12px; display:flex; gap:10px; align-items:center; font-size:13px; }}
  select {{ padding:5px 10px; border-radius:6px; border:1px solid var(--border); }}
  .muted {{ color:var(--muted); font-size:12px; }}
</style>
</head>
<body>
  <h1>广东新高考理科（数/物/化/生）大模型选型评测看板</h1>
  <div class="sub">全自动三层管线：Layer 1 本机 XeLaTeX 编译与散文度硬检 · Layer 2 理科数值锚点校验 · Layer 3 跨家族陪审团原子清单 + 位置翻转双盲 Elo</div>

  <div class="cards">
    <div class="card"><div class="k">综合总冠军 (40% S1 + 60% S2)</div><div class="v">{html.escape(best_overall)}</div></div>
    <div class="card"><div class="k">ChatBox 随手追问首选</div><div class="v">{html.escape(best_s1)}</div></div>
    <div class="card"><div class="k">波利亚探究题集 (.tex) 首选</div><div class="v">{html.escape(best_s2a)}</div></div>
    <div class="card"><div class="k">平实叙述详尽讲义 (.tex) 首选</div><div class="v">{html.escape(best_s2b)}</div></div>
  </div>

  <div class="section">
    <h2>核心指标总排行榜</h2>
    <table>
      <thead>
        <tr>
          <th>排名</th><th>候选模型</th><th>综合总分</th><th>S1 随手追问</th><th>S2A 探究工作册</th><th>S2B 平实详尽讲义</th>
          <th>双盲 Elo</th><th>XeLaTeX 编译通过率</th><th>S2B 散文叙述比</th><th>字体缺字数</th><th>平均耗时 (S1/S2)</th><th>生成费用</th>
        </tr>
      </thead>
      <tbody>
        {''.join(lb_rows_html)}
      </tbody>
    </table>
  </div>

  <div class="section">
    <h2>逐题评测明细与编译 PDF 直达对照</h2>
    <div class="filters">
      <label>按场景筛选：
        <select id="scFilter" onchange="applyFilter()">
          <option value="ALL">全部场景</option>
          <option value="S1_chatbox_qa">S1: ChatBox 随手追问</option>
          <option value="S2_tex2pdf_handout">S2: XeLaTeX 讲义与探究题集</option>
        </select>
      </label>
      <label>按科目筛选：
        <select id="subFilter" onchange="applyFilter()">
          <option value="ALL">全部科目</option>
          <option value="数学">数学</option>
          <option value="物理">物理</option>
          <option value="化学">化学</option>
          <option value="生物">生物</option>
        </select>
      </label>
    </div>
    <table id="detailTable">
      <thead>
        <tr>
          <th>题号 / 科目</th><th>评测主题</th><th>模型</th><th>最终分</th><th>L1 规范/编译</th><th>L2 定量验算</th><th>L3 陪审团</th><th>编译产物预览</th><th>陪审团诊断与错误日志</th>
        </tr>
      </thead>
      <tbody>
        {''.join(detail_rows_html)}
      </tbody>
    </table>
  </div>

<script>
function applyFilter() {{
  const sc = document.getElementById('scFilter').value;
  const sub = document.getElementById('subFilter').value;
  document.querySelectorAll('#detailTable tbody tr').forEach(tr => {{
    const okSc = (sc === 'ALL' || tr.dataset.scenario === sc);
    const okSub = (sub === 'ALL' || tr.dataset.subject === sub);
    tr.style.display = (okSc && okSub) ? '' : 'none';
  }});
}}
</script>
</body>
</html>"""

    html_path = run_dir / "report.html"
    html_path.write_text(html_doc, encoding="utf-8")

    raw_json_path = run_dir / "results.json"
    raw_json_path.write_text(
        json.dumps(
            {
                "leaderboard": leaderboard,
                "elo_ratings": elo_ratings,
                "pairwise_matches": pairwise_matches,
                "judge_cost_usd": judge_cost_usd,
                "details": eval_rows,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    return {"markdown": str(md_path), "html": str(html_path), "json": str(raw_json_path)}
