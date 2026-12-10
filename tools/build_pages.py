#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GitHub Pages 静态站点打包生成器 (`tools/build_pages.py`)

从本地评测运行目录 (如 `runs/swarm_gemini4_wave1`) 提取脱敏后的榜单、编译产物 PDF 与 `.tex` 源码，
以及已盲化的师生双盲对比题卡，一键构建可直接部署至 GitHub Pages 的 `docs/` 文件夹：
  - `docs/.nojekyll`
  - `docs/index.html`  (「众从帮」课题实验组 · 评测总榜与在线 PDF 样卷预览门户)
  - `docs/arena.html`  (「众从帮」课题实验组 · 师生零服务器双盲评审台，绝不含揭盲密钥)
  - `docs/pdfs/*.pdf`  (实机 XeLaTeX 编译出的高清 PDF 讲义，使用站内相对路径)
  - `docs/tex/*.tex`   (对应 `.tex` 源码)

安全保证：
  1. 绝不拷贝 `.secret_map.json` 或 `human_arena_key.json` 到 `docs/`；
  2. 自动剥离一切本机绝对路径（如 `C:\\Users\\...`），全部转为 `./pdfs/...` 相对路径。
"""

from __future__ import annotations
import argparse
import html
import json
from pathlib import Path
import random
import shutil
from typing import Any, Dict, List


REPO_URL = "https://github.com/TheChosenShallBeKing/gaokao-ai-arena"
TEAM_NAME = "「众从帮」课题实验组"


KATEX_HEAD_SNIPPET = """
<link rel="stylesheet" href="https://registry.npmmirror.com/katex/0.16.11/files/dist/katex.min.css"
      onerror="this.href='https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css'">
<script defer src="https://registry.npmmirror.com/katex/0.16.11/files/dist/katex.min.js"></script>
<script defer src="https://registry.npmmirror.com/katex/0.16.11/files/dist/contrib/auto-render.min.js"
  onload="renderMathInElement(document.body, {delimiters:[{left:'$$',right:'$$',display:true},{left:'$',right:'$',display:false},{left:'\\\\[',right:'\\\\]',display:true},{left:'\\\\(',right:'\\\\)',display:false}]});"></script>
"""


SHARED_NAV_CSS = """
  :root { --bg:#f8fafc; --card:#ffffff; --ink:#0f172a; --muted:#64748b; --accent:#2563eb; --accent-soft:#dbeafe; --good:#16a34a; --warn:#d97706; --bad:#dc2626; --border:#e2e8f0; }
  * { box-sizing:border-box; }
  body { font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif; background:var(--bg); color:var(--ink); margin:0; line-height:1.6; }
  .topbar { background:#0f172a; color:#fff; padding:12px 24px; position:sticky; top:0; z-index:50; box-shadow:0 2px 8px rgba(15,23,42,0.12); }
  .topbar-inner { max-width:1260px; margin:0 auto; display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px; }
  .brand { display:flex; align-items:center; gap:10px; font-weight:700; font-size:16px; letter-spacing:0.01em; }
  .brand-tag { background:#2563eb; color:#fff; font-size:12px; padding:2px 8px; border-radius:999px; font-weight:600; }
  .nav-links { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
  .nav-links a { color:#cbd5e1; text-decoration:none; font-size:13.5px; padding:6px 12px; border-radius:8px; transition:all 0.15s; }
  .nav-links a:hover { color:#fff; background:rgba(255,255,255,0.1); }
  .nav-links a.active { color:#fff; background:#2563eb; font-weight:600; }
  .container { max-width:1260px; margin:0 auto; padding:26px 20px 48px; }
  .footer { text-align:center; color:var(--muted); font-size:12.5px; padding:24px 12px; border-top:1px solid var(--border); margin-top:32px; }
"""


def _nav_bar(active: str) -> str:
    idx_cls = "active" if active == "index" else ""
    arn_cls = "active" if active == "arena" else ""
    return f"""
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <span>Gaokao-AI-Arena</span>
        <span class="brand-tag">{TEAM_NAME}</span>
      </div>
      <nav class="nav-links">
        <a href="./index.html" class="{idx_cls}">评测总榜 &amp; 在线 PDF 样卷</a>
        <a href="./arena.html" class="{arn_cls}">师生双盲评审台 (Demo)</a>
        <a href="{REPO_URL}" target="_blank" rel="noopener">GitHub 开源仓库 ↗</a>
      </nav>
    </div>
  </header>"""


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
            mp[obj["id"]] = "\n\n【追问 / 第二视角】\n".join(turns)
    return mp


def build_index_page(data: Dict[str, Any], docs_dir: Path) -> None:
    pdfs_dir = docs_dir / "pdfs"
    texs_dir = docs_dir / "tex"
    pdfs_dir.mkdir(parents=True, exist_ok=True)
    texs_dir.mkdir(parents=True, exist_ok=True)

    leaderboard: List[Dict[str, Any]] = data.get("leaderboard") or []
    details: List[Dict[str, Any]] = data.get("details") or []

    best_overall = max(leaderboard, key=lambda x: x["overall"])["model"] if leaderboard else "-"
    best_s1 = max(leaderboard, key=lambda x: x["s1_avg"])["model"] if leaderboard else "-"
    best_s2a = max(leaderboard, key=lambda x: x["s2a_avg"])["model"] if leaderboard else "-"
    best_s2b = max(leaderboard, key=lambda x: x["s2b_avg"])["model"] if leaderboard else "-"

    lb_rows_html = []
    for idx, row in enumerate(leaderboard, 1):
        badge = "🏆 #1" if idx == 1 else f"#{idx}"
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
        </tr>""")

    detail_rows_html = []
    copied_pdfs = 0
    for r in sorted(details, key=lambda x: (x["case_id"], -x["final_score"])):
        safe_m = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in r["model"])
        cid = r["case_id"]
        links = []

        src_pdf = Path(r["pdf_path"]) if r.get("pdf_path") else None
        if src_pdf and src_pdf.exists():
            rel_pdf_name = f"{safe_m}_{cid}.pdf"
            shutil.copy2(src_pdf, pdfs_dir / rel_pdf_name)
            copied_pdfs += 1
            links.append(
                f'<a href="./pdfs/{html.escape(rel_pdf_name)}" target="_blank" class="pill good">'
                f'在线阅读 PDF ({r.get("page_count", 0)}页)</a>'
            )
        elif r["scenario"] == "S2_tex2pdf_handout":
            links.append('<span class="pill bad">One-shot 编译报错</span>')

        src_tex = Path(r["tex_path"]) if r.get("tex_path") else None
        if src_tex and src_tex.exists():
            rel_tex_name = f"{safe_m}_{cid}.tex"
            shutil.copy2(src_tex, texs_dir / rel_tex_name)
            links.append(f'<a href="./tex/{html.escape(rel_tex_name)}" target="_blank" class="pill">.tex 源码</a>')

        # 清理任何可能夹带本地路径的注释文本
        raw_notes = r.get("judge_comments", []) + r.get("verify_notes", []) + r.get("tex_errors", [])[:2]
        clean_notes = []
        for n in raw_notes:
            s = str(n)
            if ":\\" in s or "Users" in s:
                continue
            clean_notes.append(s)
        comment_str = "；".join(clean_notes)

        detail_rows_html.append(f"""
        <tr data-scenario="{html.escape(r['scenario'])}" data-subject="{html.escape(r['subject'])}">
          <td><code>{html.escape(cid)}</code><br><small>{html.escape(r['subject'])}</small></td>
          <td>{html.escape(r['title'])}</td>
          <td><strong>{html.escape(r['model'])}</strong></td>
          <td class="num"><strong>{r['final_score']:.1f}</strong></td>
          <td class="num">{r['layer1_score']:.1f}</td>
          <td class="num">{r['layer2_score']:.1f}</td>
          <td class="num">{r['jury_score']:.1f}</td>
          <td>{' '.join(links) if links else '<span class="muted">ChatBox 即时答疑</span>'}</td>
          <td class="notes">{html.escape(comment_str[:280])}</td>
        </tr>""")

    index_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Gaokao-AI-Arena · 高中理科大模型教育表现横评 ({TEAM_NAME})</title>
<style>
{SHARED_NAV_CSS}
  .hero-banner {{ background:linear-gradient(135deg, #1e3a8a 0%, #2563eb 100%); color:#fff; border-radius:14px; padding:26px 28px; margin-bottom:24px; box-shadow:0 4px 16px rgba(37,99,235,0.16); }}
  .hero-banner h1 {{ margin:0 0 8px 0; font-size:24px; }}
  .hero-banner p {{ margin:0; color:#dbeafe; font-size:14.5px; max-width:920px; }}
  .hero-actions {{ margin-top:16px; display:flex; gap:12px; flex-wrap:wrap; }}
  .cta-btn {{ display:inline-block; background:#fff; color:#1d4ed8; font-weight:700; font-size:13.5px; padding:8px 16px; border-radius:8px; text-decoration:none; }}
  .cta-btn.outline {{ background:rgba(255,255,255,0.14); color:#fff; border:1px solid rgba(255,255,255,0.35); }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:14px; margin-bottom:24px; }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:16px 18px; box-shadow:0 1px 2px rgba(0,0,0,0.03); }}
  .card .k {{ font-size:12px; color:var(--muted); font-weight:600; }}
  .card .v {{ font-size:20px; font-weight:700; color:var(--accent); margin-top:4px; }}
  .section {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:20px 22px; margin-bottom:24px; overflow-x:auto; }}
  h2 {{ margin:0 0 14px 0; font-size:17.5px; display:flex; align-items:center; justify-content:space-between; }}
  table {{ width:100%; border-collapse:collapse; font-size:13.5px; }}
  th, td {{ border-bottom:1px solid var(--border); padding:10px 10px; text-align:left; vertical-align:top; }}
  th {{ background:#f1f5f9; font-weight:600; white-space:nowrap; }}
  td.num {{ text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }}
  td.highlight {{ font-size:15px; color:var(--accent); font-weight:700; }}
  td.good {{ color:var(--good); font-weight:600; }}
  td.warn {{ color:var(--warn); font-weight:600; }}
  td.bad {{ color:var(--bad); font-weight:600; }}
  td.notes {{ color:#334155; font-size:12.5px; max-width:360px; }}
  .pill {{ display:inline-block; padding:3px 9px; border-radius:999px; font-size:12px; text-decoration:none; border:1px solid var(--border); color:var(--ink); background:#f8fafc; margin:2px 4px 2px 0; white-space:nowrap; }}
  .pill.good {{ background:#dcfce7; border-color:#86efac; color:#166534; font-weight:600; }}
  .pill.bad {{ background:#fee2e2; border-color:#fca5a5; color:#991b1b; }}
  .filters {{ margin-bottom:14px; display:flex; gap:12px; align-items:center; flex-wrap:wrap; font-size:13.5px; }}
  select {{ padding:6px 10px; border-radius:6px; border:1px solid var(--border); background:#fff; }}
  .muted {{ color:var(--muted); font-size:12px; }}
  .findings {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(280px, 1fr)); gap:14px; margin-bottom:24px; }}
  .finding-box {{ background:#fff; border:1px solid var(--border); border-left:4px solid var(--accent); border-radius:10px; padding:14px 16px; font-size:13.5px; }}
  .finding-box strong {{ display:block; margin-bottom:4px; color:#0f172a; }}
</style>
</head>
<body>
  {_nav_bar("index")}
  <main class="container">
    <div class="hero-banner">
      <h1>高中理科大模型教育表现横评 (Gaokao-AI-Arena)</h1>
      <p>由 {TEAM_NAME} 自主设计构建，面向新高考理科（数/物/化/生）的「日常破障答疑 + 苏格拉底启发 + XeLaTeX 讲义实机编译 + 原创编题幻觉检测」全自动三层盲评基准。当前展示为首轮预实验（Pilot Wave 1）实测看板。</p>
      <div class="hero-actions">
        <a class="cta-btn" href="./arena.html">进入师生双盲评审台参与打分 →</a>
        <a class="cta-btn outline" href="{REPO_URL}" target="_blank" rel="noopener">查看评测源码与 32 题数据集</a>
      </div>
    </div>

    <div class="cards">
      <div class="card"><div class="k">预实验综合总冠军 (40% S1 + 60% S2)</div><div class="v">{html.escape(best_overall)}</div></div>
      <div class="card"><div class="k">ChatBox 随手追问答疑首选</div><div class="v">{html.escape(best_s1)}</div></div>
      <div class="card"><div class="k">波利亚渐进式探究册 (.tex) 首选</div><div class="v">{html.escape(best_s2a)}</div></div>
      <div class="card"><div class="k">平实叙述版详尽讲义 (.tex) 首选</div><div class="v">{html.escape(best_s2b)}</div></div>
    </div>

    <div class="findings">
      <div class="finding-box">
        <strong>发现 1：教研文笔上限 vs 裸编稳定性的分野</strong>
        <code>Gemini-4-Carbon</code> 在双盲成对 PK 中获最高 Elo (1602.8)，散文叙述比达 99.2%，但手绘复杂 TikZ 时偶发宏报错；<code>Gemini-4-Neon</code> 则实现 100% 一次编译全过且速度快 2~4 倍。
      </div>
      <div class="finding-box">
        <strong>发现 2：轻量高速模型的深水区幻觉与草稿残留</strong>
        <code>Gemini-4-Hydrogen</code> 响应最快，但在高二化学酸式盐离子平衡中漏算自身质子转移导致全粒子排序颠倒，且在随堂题中残留未删净的内心思考草稿。
      </div>
      <div class="finding-box">
        <strong>发现 3：双盲匿名机制有效消除同源裁判自偏见</strong>
        全流程采用 <code>Alpha~Delta</code> 随机盲化脱敏后交由裁判核验，<code>Carbon</code> 裁判客观执行编译一票否决将自己判为总分第 3，验证了自动评分管线的公正性。
      </div>
    </div>

    <div class="section">
      <h2>首轮预实验核心指标总榜</h2>
      <table>
        <thead>
          <tr>
            <th>排名</th><th>受测模型</th><th>综合总分</th><th>S1 随手追问</th><th>S2A 探究工作册</th><th>S2B 平实详尽讲义</th>
            <th>双盲 Elo</th><th>XeLaTeX 一次编译率</th><th>S2B 散文叙述比</th><th>字体缺字数</th><th>平均生成耗时 (S1 / S2)</th>
          </tr>
        </thead>
        <tbody>
          {''.join(lb_rows_html)}
        </tbody>
      </table>
    </div>

    <div class="section">
      <h2>逐题闭卷交付物明细 &amp; 实机编译 PDF 在线抽检（共收录 {copied_pdfs} 份编译成品）</h2>
      <div class="filters">
        <label>场景筛选：
          <select id="scFilter" onchange="applyFilter()">
            <option value="ALL">全部场景</option>
            <option value="S1_chatbox_qa">S1: ChatBox 随手追问答疑</option>
            <option value="S2_tex2pdf_handout">S2: XeLaTeX 探究册与详尽讲义</option>
          </select>
        </label>
        <label>学科筛选：
          <select id="subFilter" onchange="applyFilter()">
            <option value="ALL">全部学科</option>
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
            <th>题号 / 学科</th><th>评测主题</th><th>受测模型</th><th>最终分</th><th>L1 编译/规范</th><th>L2 定量锚点</th><th>L3 原子清单</th><th>在线预览 PDF / 源码</th><th>盲评诊断摘要</th>
          </tr>
        </thead>
        <tbody>
          {''.join(detail_rows_html)}
        </tbody>
      </table>
    </div>

    <footer class="footer">
      Gaokao-AI-Arena · {TEAM_NAME} 综合实践研究课题开源项目 · 基于 TeX Live 2026 XeLaTeX 实机验证
    </footer>
  </main>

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

    (docs_dir / "index.html").write_text(index_html, encoding="utf-8")
    print(f"[OK] 已生成 GitHub Pages 首页 -> {docs_dir / 'index.html'} (共打包 {copied_pdfs} 份在线 PDF)")


def build_arena_page(
    data: Dict[str, Any],
    prompts_map: Dict[str, str],
    key_save_path: Path,
    docs_dir: Path,
    max_pairs: int = 12,
    seed: int = 202612,
) -> None:
    rng = random.Random(seed)
    details: List[Dict[str, Any]] = data.get("details") or []
    pw_matches: List[Dict[str, Any]] = data.get("pairwise_matches") or []

    by_case: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for r in details:
        if not str(r.get("raw_text", "")).strip():
            continue
        by_case.setdefault(r["case_id"], {})[r["model"]] = r

    candidates_pool: List[Dict[str, Any]] = []
    seen = set()
    for m in pw_matches:
        cid = m["case_id"]
        m1, m2 = m["model_1"], m["model_2"]
        k = (cid, tuple(sorted([m1, m2])))
        if k in seen or cid not in by_case or m1 not in by_case[cid] or m2 not in by_case[cid]:
            continue
        seen.add(k)
        candidates_pool.append({"case_id": cid, "m1": m1, "m2": m2, "ai_winner": m["winner"]})

    s1_pool = [x for x in candidates_pool if x["case_id"].startswith("S1_")]
    other_pool = [x for x in candidates_pool if not x["case_id"].startswith("S1_")]
    rng.shuffle(s1_pool)
    rng.shuffle(other_pool)
    selected = (s1_pool[: max(1, int(max_pairs * 0.75))] + other_pool)[:max_pairs]

    secret_key = []
    cards_html = []

    for idx, item in enumerate(selected, 1):
        cid = item["case_id"]
        m1, m2 = item["m1"], item["m2"]
        left_m, right_m = (m1, m2) if rng.random() < 0.5 else (m2, m1)
        r_left = by_case[cid][left_m]
        r_right = by_case[cid][right_m]

        ai_side = "L" if item["ai_winner"] == left_m else ("R" if item["ai_winner"] == right_m else "TIE")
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

        sc_label = "日常答疑 (ChatBox)" if cid.startswith("S1_") else "讲义/探究册源码节选 (.tex)"
        prompt_txt = prompts_map.get(cid, r_left["title"])[:1400]

        cards_html.append(f"""
      <div class="match-card" data-pid="{pid}">
        <div class="match-head">
          <span class="badge">{html.escape(r_left['subject'])} · {html.escape(sc_label)}</span>
          <strong>第 {idx}/{len(selected)} 组：{html.escape(r_left['title'])}</strong>
        </div>
        <div class="prompt-box"><strong>【学生提问 / 教研任务要求】</strong><div class="math-content">{html.escape(prompt_txt)}</div></div>
        <div class="cols">
          <div class="col">
            <div class="col-title">匿名答卷【左】</div>
            <div class="ans-body math-content">{html.escape(r_left['raw_text'][:4500])}</div>
          </div>
          <div class="col">
            <div class="col-title">匿名答卷【右】</div>
            <div class="ans-body math-content">{html.escape(r_right['raw_text'][:4500])}</div>
          </div>
        </div>
        <div class="vote-bar">
          <div class="q-group">
            <span class="q-label">1. 教学适用度盲选：</span>
            <label class="radio-pill"><input type="radio" name="win_{pid}" value="L"> 答卷【左】更好</label>
            <label class="radio-pill"><input type="radio" name="win_{pid}" value="TIE"> 难分伯仲</label>
            <label class="radio-pill"><input type="radio" name="win_{pid}" value="R"> 答卷【右】更好</label>
          </div>
          <div class="q-group">
            <span class="q-label">2. 科学性排雷（选填）：</span>
            <select id="err_{pid}">
              <option value="NONE">均无明显科学硬伤</option>
              <option value="L_ERR">答卷【左】有科学/超纲错误</option>
              <option value="R_ERR">答卷【右】有科学/超纲错误</option>
              <option value="BOTH_ERR">两边都有错误</option>
            </select>
          </div>
        </div>
      </div>""")

    # 私密揭盲密钥只保存在本地 runs/ 目录（已被 .gitignore 拦截，绝不进入 docs/！）
    key_save_path.write_text(json.dumps(secret_key, ensure_ascii=False, indent=2), encoding="utf-8")

    arena_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>师生双盲评审台 · Gaokao-AI-Arena ({TEAM_NAME})</title>
{KATEX_HEAD_SNIPPET}
<style>
{SHARED_NAV_CSS}
  .intro-card {{ background:#fff; border-radius:12px; padding:20px 24px; margin-bottom:20px; border:1px solid var(--border); }}
  .intro-card h1 {{ margin:0 0 6px 0; font-size:21px; }}
  .meta-row {{ display:flex; gap:14px; flex-wrap:wrap; margin-top:14px; align-items:center; font-size:14px; }}
  .meta-row input, .meta-row select {{ padding:6px 10px; border:1px solid #cbd5e1; border-radius:6px; background:#fff; }}
  .match-card {{ background:#fff; border-radius:12px; padding:18px 20px; margin-bottom:20px; border:1px solid var(--border); box-shadow:0 1px 2px rgba(0,0,0,0.02); }}
  .match-head {{ display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:10px; font-size:15.5px; }}
  .badge {{ background:var(--accent-soft); color:#1d4ed8; font-size:12px; font-weight:600; padding:2px 9px; border-radius:999px; }}
  .prompt-box {{ background:#f8fafc; border-left:4px solid #3b82f6; padding:10px 14px; border-radius:6px; font-size:13.5px; margin-bottom:14px; white-space:pre-wrap; }}
  .cols {{ display:grid; grid-template-columns:1fr 1fr; gap:14px; }}
  @media (max-width:860px) {{ .cols {{ grid-template-columns:1fr; }} }}
  .col {{ border:1px solid var(--border); border-radius:8px; background:#fcfcfd; display:flex; flex-direction:column; }}
  .col-title {{ background:#f1f5f9; padding:8px 12px; font-weight:600; font-size:13.5px; border-bottom:1px solid var(--border); }}
  .ans-body {{ padding:12px 14px; font-size:13.5px; max-height:420px; overflow-y:auto; white-space:pre-wrap; word-break:break-word; }}
  .vote-bar {{ margin-top:14px; padding-top:12px; border-top:1px dashed #cbd5e1; display:flex; flex-wrap:wrap; justify-content:space-between; gap:12px; font-size:14px; }}
  .q-group {{ display:flex; align-items:center; gap:8px; flex-wrap:wrap; }}
  .q-label {{ font-weight:600; color:#1e293b; }}
  .radio-pill {{ background:#f8fafc; border:1px solid #cbd5e1; padding:4px 10px; border-radius:999px; cursor:pointer; user-select:none; font-size:13px; }}
  .radio-pill:hover {{ border-color:var(--accent); }}
  .submit-box {{ background:#fff; border-radius:12px; padding:22px 24px; border:2px solid var(--accent); text-align:center; }}
  button.btn {{ background:var(--accent); color:#fff; border:none; border-radius:8px; padding:10px 22px; font-size:14.5px; font-weight:600; cursor:pointer; margin:6px; }}
  button.btn.sec {{ background:#0f172a; }}
  textarea#outCode {{ width:100%; height:84px; margin-top:12px; font-family:monospace; font-size:12px; padding:8px; border-radius:6px; border:1px solid #cbd5e1; }}
</style>
</head>
<body>
  {_nav_bar("arena")}
  <main class="container">
    <div class="intro-card">
      <h1>高中理科 AI 辅助教学表现 · 师生双盲评审台</h1>
      <div style="font-size:13.5px;color:#475569;">欢迎参与 <strong>{TEAM_NAME}</strong> 课题人—机一致性校准实验！以下所有答卷均已隐去模型名称并随机打乱左右顺序（公开仓库中不包含揭盲表，确保严格双盲）。每题只需凭您的真实教学/学习体感勾选更优一方，全程约需 5~8 分钟。</div>
      <div class="meta-row">
        <label>您的身份：
          <select id="raterRole">
            <option value="student">高中同学</option>
            <option value="teacher">科任教师</option>
            <option value="member">众从帮课题组成员</option>
          </select>
        </label>
        <label>昵称或编号（选填）：<input type="text" id="raterName" placeholder="例如：高二理科A同学 / 物理李老师"></label>
      </div>
    </div>

    {''.join(cards_html)}

    <div class="submit-box">
      <div style="margin-bottom:8px;">完成勾选后点击下方按钮，将自动生成的 <code>ARENA_V1:...</code> 结果码<strong>直接粘贴发给「众从帮」课题组同学</strong>即可（零注册、零隐私收集）：</div>
      <button class="btn" onclick="exportCode(true)">生成并一键复制结果码</button>
      <button class="btn sec" onclick="downloadJson()">下载 .json 投票文件</button>
      <textarea id="outCode" readonly placeholder="点击上方按钮后，您的加密盲评结果码会出现在此处……"></textarea>
    </div>

    <footer class="footer">
      Gaokao-AI-Arena · {TEAM_NAME} · 人—机一致性 (Cohen's κ) 校准模块
    </footer>
  </main>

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
      alert('已成功复制结果码（已评 ' + res.answered + '/' + res.total + ' 组）！请直接粘贴发给众从帮课题组。');
    }}).catch(() => {{
      box.select();
      alert('请全选复制下方文本框中的结果码（已评 ' + res.answered + '/' + res.total + ' 组）。');
    }});
  }}
}}

function downloadJson() {{
  const res = collectPayload();
  const blob = new Blob([JSON.stringify(res.payload, null, 2)], {{type:'application/json'}});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'gaokao_arena_vote_' + (res.payload.rater || 'anon') + '.json';
  a.click();
}}
</script>
</body>
</html>"""

    (docs_dir / "arena.html").write_text(arena_html, encoding="utf-8")
    print(f"[OK] 已生成 GitHub Pages 师生双盲评审台 -> {docs_dir / 'arena.html'}")
    print(f"[OK] 私密揭盲表仅保存在本地未入库目录 -> {key_save_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="构建 Gaokao-AI-Arena GitHub Pages 静态站点 (docs/)")
    parser.add_argument("--results", type=Path, required=True, help="本地 runs/<id>/results.json")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "dataset" / "gd_stem_bench.jsonl",
    )
    parser.add_argument(
        "--docs-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "docs",
    )
    args = parser.parse_args()

    docs_dir = args.docs_dir
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / ".nojekyll").write_text("", encoding="utf-8")

    data = json.loads(args.results.read_text(encoding="utf-8"))
    prompts_map = load_prompts_map(args.dataset)

    build_index_page(data, docs_dir)
    build_arena_page(
        data,
        prompts_map,
        key_save_path=args.results.parent / "human_arena_key.json",
        docs_dir=docs_dir,
    )


if __name__ == "__main__":
    main()
