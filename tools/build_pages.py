#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GitHub Pages 静态站点打包生成器 (`tools/build_pages.py` v2.2)

核心特性：
  1. `docs/index.html`  —— 「众从帮」课题实验组评测总榜 + 14 份实机编译 PDF 样卷直读
  2. `docs/arena.html`  —— 沉浸式单题分页双盲评审台：
     - S1 答疑题：**保护数学公式的 Markdown + KaTeX 在线富文本排版渲染**（彻底告别裸 `###`、`**` 与公式下划线吞字）
     - S2 讲义题：**匿名 PDF 在线并排内嵌阅读器 (`./blind_pdfs/Pxx_L.pdf`)**（彻底告别裸看 LaTeX 源码墙！）
     - 提交体验：原生内置 **Supabase 云数据库一键直交接口**（配置 `docs/db_config.js` 后彻底无结果码，点一下直接入库）
"""

from __future__ import annotations
import argparse
import html
import json
from pathlib import Path
import random
import shutil
from typing import Any, Dict, List


REPO_URL = "https://github.com/columbalab/gaokao-ai-arena"
TEAM_NAME = "「众从帮」课题实验组"


FRONTEND_LIBS_HEAD = """
<link rel="stylesheet" href="https://registry.npmmirror.com/katex/0.16.11/files/dist/katex.min.css"
      onerror="this.href='https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css'">
<script src="https://registry.npmmirror.com/marked/12.0.2/files/marked.min.js"
        onerror="var s=document.createElement('script');s.src='https://cdn.jsdelivr.net/npm/marked@12.0.2/marked.min.js';document.head.appendChild(s);"></script>
<script src="https://registry.npmmirror.com/katex/0.16.11/files/dist/katex.min.js"
        onerror="var s=document.createElement('script');s.src='https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js';document.head.appendChild(s);"></script>
"""


SHARED_NAV_CSS = """
  :root { --bg:#f1f5f9; --card:#ffffff; --ink:#0f172a; --muted:#64748b; --accent:#2563eb; --accent-hover:#1d4ed8; --accent-soft:#dbeafe; --good:#16a34a; --warn:#d97706; --bad:#dc2626; --border:#e2e8f0; }
  * { box-sizing:border-box; }
  body { font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif; background:var(--bg); color:var(--ink); margin:0; line-height:1.68; }
  .topbar { background:#0f172a; color:#fff; padding:12px 24px; position:sticky; top:0; z-index:100; box-shadow:0 2px 10px rgba(15,23,42,0.15); }
  .topbar-inner { max-width:1360px; margin:0 auto; display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px; }
  .brand { display:flex; align-items:center; gap:10px; font-weight:700; font-size:16px; letter-spacing:0.01em; }
  .brand-tag { background:#2563eb; color:#fff; font-size:12px; padding:2px 9px; border-radius:999px; font-weight:600; }
  .nav-links { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
  .nav-links a { color:#cbd5e1; text-decoration:none; font-size:13.5px; padding:6px 12px; border-radius:8px; transition:all 0.15s; }
  .nav-links a:hover { color:#fff; background:rgba(255,255,255,0.1); }
  .nav-links a.active { color:#fff; background:#2563eb; font-weight:600; }
  .container { max-width:1360px; margin:0 auto; padding:24px 20px 64px; }
  .footer { text-align:center; color:var(--muted); font-size:12.5px; padding:24px 12px; border-top:1px solid var(--border); margin-top:36px; }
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
        <a href="./arena.html" class="{arn_cls}">师生双盲评审台</a>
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
            mp[obj["id"]] = "\n\n---\n**【追问 / 第二视角】**\n".join(turns)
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

        raw_notes = r.get("judge_comments", []) + r.get("verify_notes", []) + r.get("tex_errors", [])[:2]
        clean_notes = [str(n) for n in raw_notes if ":\\" not in str(n) and "Users" not in str(n)]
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
  h2 {{ margin:0 0 14px 0; font-size:17.5px; }}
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
    blind_pdfs_dir = docs_dir / "blind_pdfs"
    if blind_pdfs_dir.exists():
        shutil.rmtree(blind_pdfs_dir)
    blind_pdfs_dir.mkdir(parents=True, exist_ok=True)

    # 若 db_config.js 尚不存在，生成一个空模板（绝不覆盖已填好的 Supabase URL/Key）
    db_cfg_file = docs_dir / "db_config.js"
    if not db_cfg_file.exists():
        db_cfg_file.write_text(
            'window.GAOKAO_ARENA_DB = {\n  supabaseUrl: "",\n  supabaseAnonKey: "",\n  tableName: "arena_votes"\n};\n',
            encoding="utf-8",
        )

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
        # S2 讲义题优先挑选两边都成功编译出 PDF 的对比组，确保师生直接并排阅读精美 PDF 成品！
        if cid.startswith("S2_"):
            p1 = by_case[cid][m1].get("pdf_path")
            p2 = by_case[cid][m2].get("pdf_path")
            if not (p1 and Path(p1).exists() and p2 and Path(p2).exists()):
                continue
        seen.add(k)
        candidates_pool.append({"case_id": cid, "m1": m1, "m2": m2, "ai_winner": m["winner"]})

    s1_pool = [x for x in candidates_pool if x["case_id"].startswith("S1_")]
    s2_pool = [x for x in candidates_pool if x["case_id"].startswith("S2_")]
    rng.shuffle(s1_pool)
    rng.shuffle(s2_pool)
    s1_quota = min(len(s1_pool), max(1, int(max_pairs * 0.67)))
    s2_quota = min(len(s2_pool), max_pairs - s1_quota)
    selected = s1_pool[:s1_quota] + s2_pool[:s2_quota]

    secret_key = []
    client_items = []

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

        is_s2 = cid.startswith("S2_")
        left_pdf_rel = ""
        right_pdf_rel = ""
        if is_s2:
            lp = Path(r_left["pdf_path"]) if r_left.get("pdf_path") else None
            rp = Path(r_right["pdf_path"]) if r_right.get("pdf_path") else None
            if lp and lp.exists():
                shutil.copy2(lp, blind_pdfs_dir / f"{pid}_L.pdf")
                left_pdf_rel = f"./blind_pdfs/{pid}_L.pdf"
            if rp and rp.exists():
                shutil.copy2(rp, blind_pdfs_dir / f"{pid}_R.pdf")
                right_pdf_rel = f"./blind_pdfs/{pid}_R.pdf"

        # 对 S2 的题干要求做精简友好展示（去掉冗长的 LaTeX 宏包工程硬性指令尾巴，让评审师生一眼看清教研主题）
        raw_prompt = prompts_map.get(cid, r_left["title"])
        if "【XeLaTeX 工程交付硬性规范" in raw_prompt:
            raw_prompt = raw_prompt.split("【XeLaTeX 工程交付硬性规范", 1)[0].strip()

        client_items.append({
            "pid": pid,
            "idx": idx,
            "subject": r_left["subject"],
            "isPdf": is_s2,
            "scenarioLabel": "讲义/探究册 PDF 成品对比" if is_s2 else "ChatBox 日常答疑排版对比",
            "title": r_left["title"].replace(" (.tex)", ""),
            "prompt": raw_prompt,
            "leftText": "" if is_s2 else r_left["raw_text"],
            "rightText": "" if is_s2 else r_right["raw_text"],
            "leftPdf": left_pdf_rel,
            "rightPdf": right_pdf_rel,
            "leftPages": r_left.get("page_count", 0),
            "rightPages": r_right.get("page_count", 0),
        })

    key_save_path.write_text(json.dumps(secret_key, ensure_ascii=False, indent=2), encoding="utf-8")
    embedded_json = json.dumps(client_items, ensure_ascii=False).replace("</", "<\\/")

    arena_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, viewport-fit=cover">
<title>理科 AI 双盲评测 · {TEAM_NAME}</title>
{FRONTEND_LIBS_HEAD}
<script src="./db_config.js"></script>
<style>
  :root {{
    --bg: #ffffff;
    --surface: #f8fafc;
    --ink: #0f172a;
    --body-ink: #1e293b;
    --muted: #64748b;
    --accent: #2563eb;
    --accent-soft: #eff6ff;
    --good: #16a34a;
    --border: #e2e8f0;
  }}
  * {{ box-sizing: border-box; -webkit-tap-highlight-color: transparent; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    background: var(--bg);
    color: var(--ink);
    margin: 0;
    line-height: 1.72;
    -webkit-font-smoothing: antialiased;
  }}
  @media (min-width: 900px) {{
    body {{ background: #f1f5f9; }}
  }}

  /* 1. 极简 46px 单行顶栏（绝不折行） */
  .app-bar {{
    position: sticky;
    top: 0;
    z-index: 90;
    height: 48px;
    background: rgba(255,255,255,0.94);
    backdrop-filter: blur(10px);
    border-bottom: 1px solid var(--border);
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 12px;
    gap: 8px;
  }}
  .bar-left, .bar-right {{ display: flex; align-items: center; gap: 6px; flex-shrink: 0; }}
  .icon-btn {{
    border: 1px solid var(--border);
    background: #fff;
    color: var(--ink);
    width: 32px;
    height: 32px;
    border-radius: 8px;
    font-size: 16px;
    font-weight: 600;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    cursor: pointer;
    padding: 0;
  }}
  .icon-btn:disabled {{ opacity: 0.32; cursor: not-allowed; }}
  .q-picker-btn {{
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--ink);
    height: 32px;
    padding: 0 10px;
    border-radius: 8px;
    font-size: 13.5px;
    font-weight: 700;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    cursor: pointer;
    white-space: nowrap;
  }}
  .subj-dot {{ color: var(--accent); font-weight: 700; }}
  .sync-tag {{
    font-size: 12px;
    color: var(--muted);
    font-weight: 600;
    white-space: nowrap;
  }}
  .sync-tag.ok {{ color: var(--good); }}
  .progress-track {{
    position: fixed;
    top: 47px;
    left: 0;
    right: 0;
    height: 2px;
    background: transparent;
    z-index: 91;
    pointer-events: none;
  }}
  .progress-fill {{
    height: 100%;
    background: var(--accent);
    width: 0%;
    transition: width 0.25s ease;
  }}

  /* 2. 阅读主画布（移动端零多余外框，宽屏双栏卡片） */
  .reader-wrap {{
    max-width: 1320px;
    margin: 0 auto;
    padding: 14px 16px calc(92px + env(safe-area-inset-bottom, 0px));
  }}
  @media (min-width: 900px) {{
    .reader-wrap {{ padding: 22px 24px 104px; }}
  }}

  .q-title {{
    font-size: 17px;
    font-weight: 700;
    line-height: 1.42;
    margin: 2px 0 10px;
    color: var(--ink);
  }}
  @media (min-width: 900px) {{
    .q-title {{ font-size: 19px; margin-bottom: 12px; }}
  }}

  /* 可一键折叠的原题卡片 */
  details.q-prompt {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    margin-bottom: 14px;
    overflow: hidden;
  }}
  details.q-prompt summary {{
    list-style: none;
    padding: 9px 13px;
    font-size: 12.5px;
    font-weight: 700;
    color: #334155;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: space-between;
    user-select: none;
  }}
  details.q-prompt summary::-webkit-details-marker {{ display: none; }}
  details.q-prompt summary::after {{ content: "收起 ▴"; font-weight: 600; color: var(--muted); font-size: 12px; }}
  details.q-prompt:not([open]) summary::after {{ content: "展开原题 ▾"; color: var(--accent); }}
  .q-prompt-body {{
    padding: 0 13px 12px;
    font-size: 13.8px;
    color: #334155;
    border-top: 1px dashed var(--border);
    padding-top: 10px;
  }}

  /* 移动端吸顶 A/B 分段切换器（仅手机显示，单栏专注阅读不串行） */
  .ab-seg-wrap {{
    position: sticky;
    top: 48px;
    z-index: 80;
    background: rgba(255,255,255,0.96);
    backdrop-filter: blur(8px);
    padding: 6px 0 8px;
    margin-bottom: 6px;
  }}
  .ab-seg {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    background: #f1f5f9;
    padding: 3px;
    border-radius: 10px;
  }}
  .ab-tab {{
    border: none;
    background: transparent;
    color: #475569;
    font-size: 13.5px;
    font-weight: 700;
    padding: 7px 0;
    border-radius: 8px;
    cursor: pointer;
    transition: all 0.15s;
  }}
  .ab-tab.active {{
    background: #fff;
    color: var(--ink);
    box-shadow: 0 1px 3px rgba(15,23,42,0.1);
  }}
  @media (min-width: 900px) {{
    .ab-seg-wrap {{ display: none; }}
  }}

  /* 答卷容器：手机单栏无框清爽流，电脑双栏并排卡片 */
  .ans-grid {{ display: block; }}
  .ans-pane.hidden-mobile {{ display: none; }}
  .pane-desktop-head {{ display: none; }}

  @media (min-width: 900px) {{
    .ans-grid {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 18px;
      align-items: stretch;
    }}
    .ans-pane.hidden-mobile {{ display: flex !important; }}
    .ans-pane {{
      background: #fff;
      border: 1.5px solid var(--border);
      border-radius: 12px;
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }}
    .ans-pane.picked {{ border-color: var(--accent); box-shadow: 0 0 0 3px rgba(37,99,235,0.10); }}
    .pane-desktop-head {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 10px 18px;
      background: var(--surface);
      border-bottom: 1px solid var(--border);
      font-weight: 700;
      font-size: 14px;
    }}
  }}

  /* Markdown + KaTeX 精排阅读区 */
  .md-rendered {{
    font-size: 15px;
    line-height: 1.78;
    color: var(--body-ink);
    overflow-x: auto;
    padding: 4px 0;
  }}
  @media (min-width: 900px) {{
    .md-rendered {{ padding: 18px 20px; font-size: 14.5px; }}
  }}
  .md-rendered > *:first-child {{ margin-top: 0; }}
  .md-rendered > *:last-child {{ margin-bottom: 0; }}
  .md-rendered h1, .md-rendered h2, .md-rendered h3, .md-rendered h4 {{
    color: var(--ink);
    line-height: 1.4;
    margin: 1.1em 0 0.45em;
    font-weight: 700;
  }}
  .md-rendered h1, .md-rendered h2 {{ font-size: 16.5px; }}
  .md-rendered h3 {{ font-size: 15.5px; color: #1e3a8a; }}
  .md-rendered h4 {{ font-size: 14.8px; }}
  .md-rendered p {{ margin: 0.65em 0; }}
  .md-rendered ul, .md-rendered ol {{ margin: 0.55em 0; padding-left: 1.35em; }}
  .md-rendered li {{ margin: 0.3em 0; }}
  .md-rendered blockquote {{
    margin: 0.8em 0;
    padding: 9px 13px;
    background: var(--accent-soft);
    border-left: 3.5px solid #3b82f6;
    border-radius: 0 8px 8px 0;
    color: #1e3a8a;
    font-size: 14px;
  }}
  .md-rendered hr {{ border: none; border-top: 1px dashed #cbd5e1; margin: 1.25em 0; }}
  .md-rendered pre {{ background: #0f172a; color: #f8fafc; padding: 11px 13px; border-radius: 8px; overflow-x: auto; font-size: 12.5px; }}
  .md-rendered code {{ background: #f1f5f9; color: #be123c; padding: 1px 5px; border-radius: 4px; font-size: 0.88em; }}
  .md-rendered pre code {{ background: transparent; color: inherit; padding: 0; }}
  .md-rendered table {{ width: 100%; border-collapse: collapse; margin: 0.85em 0; font-size: 13.2px; }}
  .md-rendered th, .md-rendered td {{ border: 1px solid #cbd5e1; padding: 6px 9px; text-align: left; }}
  .md-rendered th {{ background: var(--surface); font-weight: 700; }}
  .katex-display {{ overflow-x: auto; overflow-y: hidden; padding: 4px 0; margin: 0.65em 0 !important; }}
  .turn2-divider {{ display: inline-block; background: #dbeafe; color: #1e40af; font-weight: 700; font-size: 12.5px; padding: 2px 9px; border-radius: 6px; margin: 6px 0 2px; }}

  /* PDF 讲义展示卡（手机端清爽大按钮跳原生阅读器，电脑端并排内嵌） */
  .pdf-mobile-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 22px 16px;
    text-align: center;
    margin: 8px 0;
  }}
  .pdf-open-cta {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    background: var(--accent);
    color: #fff;
    text-decoration: none;
    font-weight: 700;
    font-size: 14.5px;
    padding: 11px 20px;
    border-radius: 10px;
    margin-top: 10px;
    width: 100%;
    max-width: 280px;
  }}
  .pdf-desktop-frame {{ display: none; }}
  @media (min-width: 900px) {{
    .pdf-mobile-card {{ display: none; }}
    .pdf-desktop-frame {{ display: block; width: 100%; height: 700px; border: none; background: #525659; }}
  }}

  /* 3. 底部固定单行投票栏（高度仅 58px，绝不换行遮挡屏幕！） */
  .bottom-dock {{
    position: fixed;
    bottom: 0;
    left: 0;
    right: 0;
    z-index: 95;
    background: rgba(255,255,255,0.96);
    backdrop-filter: blur(12px);
    border-top: 1px solid var(--border);
    padding: 8px 12px calc(8px + env(safe-area-inset-bottom, 0px));
  }}
  .dock-inner {{
    max-width: 680px;
    margin: 0 auto;
    display: flex;
    align-items: center;
    gap: 8px;
  }}
  .vote-pill {{
    flex: 1;
    height: 40px;
    border-radius: 10px;
    border: 1.5px solid #cbd5e1;
    background: #fff;
    color: var(--ink);
    font-size: 14px;
    font-weight: 700;
    cursor: pointer;
    white-space: nowrap;
    padding: 0 6px;
    transition: all 0.15s;
  }}
  .vote-pill.active {{
    background: var(--accent);
    border-color: var(--accent);
    color: #fff;
    box-shadow: 0 2px 8px rgba(37,99,235,0.28);
  }}
  .flag-btn {{
    width: 40px;
    height: 40px;
    flex-shrink: 0;
    border-radius: 10px;
    border: 1.5px solid var(--border);
    background: var(--surface);
    color: #475569;
    font-size: 15px;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }}
  .flag-btn.flagged {{ border-color: #f59e0b; background: #fef3c7; color: #b45309; }}

  /* 科学性错误轻弹出条（默认隐藏，点小旗子才展开一行） */
  .flag-popover {{
    display: none;
    max-width: 680px;
    margin: 0 auto 8px;
    background: #f8fafc;
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 6px 8px;
    gap: 6px;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    font-size: 12.5px;
  }}
  .flag-popover.open {{ display: flex; }}
  .flag-opt {{
    border: 1px solid #cbd5e1;
    background: #fff;
    border-radius: 6px;
    padding: 4px 8px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    color: #334155;
  }}
  .flag-opt.active {{ background: #fef3c7; border-color: #f59e0b; color: #b45309; }}

  /* 4. 首次欢迎与题号抽屉浮层（平时完全隐藏，不占阅读空间） */
  .modal-mask {{
    display: none;
    position: fixed;
    inset: 0;
    z-index: 120;
    background: rgba(15,23,42,0.45);
    backdrop-filter: blur(3px);
    align-items: center;
    justify-content: center;
    padding: 18px;
  }}
  .modal-mask.open {{ display: flex; }}
  .modal-sheet {{
    background: #fff;
    width: 100%;
    max-width: 400px;
    border-radius: 16px;
    padding: 22px 20px;
    box-shadow: 0 16px 40px rgba(15,23,42,0.18);
  }}
  .sheet-tag {{ display: inline-block; background: var(--accent-soft); color: var(--accent); font-size: 12px; font-weight: 700; padding: 2px 9px; border-radius: 999px; margin-bottom: 8px; }}
  .modal-sheet h2 {{ margin: 0 0 6px; font-size: 18px; }}
  .modal-sheet p {{ margin: 0 0 14px; font-size: 13.5px; color: var(--muted); line-height: 1.55; }}
  .role-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-bottom: 12px; }}
  .role-opt {{
    border: 1.5px solid var(--border);
    background: var(--surface);
    padding: 8px 4px;
    border-radius: 9px;
    text-align: center;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    color: #334155;
  }}
  .role-opt.active {{ border-color: var(--accent); background: var(--accent-soft); color: var(--accent); }}
  .name-input {{
    width: 100%;
    padding: 9px 12px;
    border: 1px solid #cbd5e1;
    border-radius: 9px;
    font-size: 14px;
    margin-bottom: 14px;
  }}
  .primary-full-btn {{
    width: 100%;
    background: var(--accent);
    color: #fff;
    border: none;
    border-radius: 10px;
    padding: 11px;
    font-size: 15px;
    font-weight: 700;
    cursor: pointer;
  }}
  .q-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin: 12px 0 16px; }}
  .q-cell {{
    border: 1px solid var(--border);
    background: var(--surface);
    border-radius: 8px;
    padding: 8px 4px;
    text-align: center;
    font-size: 12.5px;
    font-weight: 600;
    cursor: pointer;
    color: #334155;
  }}
  .q-cell.done {{ background: #dcfce7; border-color: #86efac; color: #166534; }}
  .q-cell.current {{ border: 2px solid var(--accent); }}
</style>
</head>
<body>

  <!-- 48px 极简阅读顶栏 -->
  <header class="app-bar">
    <div class="bar-left">
      <button type="button" class="icon-btn" id="btnPrev" onclick="goStep(currentIdx - 1)" aria-label="上一题">‹</button>
      <button type="button" class="q-picker-btn" onclick="openDrawer('picker')">
        <span id="navStepText">1 / 12</span>
        <span>·</span>
        <span class="subj-dot" id="navSubjText">理科</span>
        <span style="font-size:11px;color:#64748b;">▾</span>
      </button>
      <button type="button" class="icon-btn" id="btnNext" onclick="goStep(currentIdx + 1)" aria-label="下一题">›</button>
    </div>
    <div class="bar-right">
      <span class="sync-tag" id="autoSaveBadge">☁️ 自动保存</span>
      <button type="button" class="icon-btn" onclick="openDrawer('welcome')" title="身份与进度" style="font-size:13.5px;">👤</button>
    </div>
  </header>
  <div class="progress-track"><div class="progress-fill" id="progressFill"></div></div>

  <!-- 纯净阅读区 -->
  <main class="reader-wrap">
    <h1 class="q-title" id="stageTitle">加载题目中…</h1>

    <details class="q-prompt" id="promptBox" open>
      <summary>题目与提问背景</summary>
      <div class="q-prompt-body md-rendered" id="stagePrompt"></div>
    </details>

    <!-- 仅手机显示：A / B 单栏秒切标签 -->
    <div class="ab-seg-wrap">
      <div class="ab-seg">
        <button type="button" class="ab-tab active" id="tabBtnA" onclick="switchMobilePane('L')">答卷 A</button>
        <button type="button" class="ab-tab" id="tabBtnB" onclick="switchMobilePane('R')">答卷 B</button>
      </div>
    </div>

    <!-- 答卷展示区（手机单栏切换，桌面双栏并排） -->
    <div class="ans-grid">
      <section class="ans-pane" id="paneA">
        <div class="pane-desktop-head">
          <span id="headA">答卷 A</span>
          <a id="deskPdfLinkA" href="#" target="_blank" style="display:none;font-size:12.5px;color:#2563eb;text-decoration:none;">新窗口打开 PDF ↗</a>
        </div>
        <div id="bodyA"></div>
      </section>

      <section class="ans-pane hidden-mobile" id="paneB">
        <div class="pane-desktop-head">
          <span id="headB">答卷 B</span>
          <a id="deskPdfLinkB" href="#" target="_blank" style="display:none;font-size:12.5px;color:#2563eb;text-decoration:none;">新窗口打开 PDF ↗</a>
        </div>
        <div id="bodyB"></div>
      </section>
    </div>
  </main>

  <!-- 56px 单行固定底栏（绝不堆叠遮挡正文） -->
  <footer class="bottom-dock">
    <div class="flag-popover" id="flagPopover">
      <span style="font-weight:700;color:#475569;">科学性排雷：</span>
      <div style="display:flex;gap:5px;flex-wrap:wrap;">
        <button type="button" class="flag-opt" data-err="NONE" onclick="pickErr('NONE')">无硬伤</button>
        <button type="button" class="flag-opt" data-err="L_ERR" onclick="pickErr('L_ERR')">A 有错</button>
        <button type="button" class="flag-opt" data-err="R_ERR" onclick="pickErr('R_ERR')">B 有错</button>
        <button type="button" class="flag-opt" data-err="BOTH_ERR" onclick="pickErr('BOTH_ERR')">都有错</button>
      </div>
    </div>
    <div class="dock-inner">
      <button type="button" class="vote-pill" id="btnWinL" onclick="castVote('L')">A 更好</button>
      <button type="button" class="vote-pill" id="btnWinTIE" onclick="castVote('TIE')">差不多</button>
      <button type="button" class="vote-pill" id="btnWinR" onclick="castVote('R')">B 更好</button>
      <button type="button" class="flag-btn" id="btnFlag" onclick="toggleFlagPopover()" title="标记科学性错误">⚑</button>
    </div>
  </footer>

  <!-- 首次进入欢迎弹窗（点开始后彻底收起） -->
  <div class="modal-mask" id="welcomeModal">
    <div class="modal-sheet">
      <span class="sheet-tag">{TEAM_NAME} · 盲评问卷</span>
      <h2>高中理科 AI 教学表现对比</h2>
      <p>每选 1 题系统实时自动保存至云端，随做随停（<strong>推荐完成 4 题</strong>即可，无需全部答完）。</p>
      <div class="role-grid" id="roleGrid">
        <div class="role-opt active" data-role="student" onclick="pickRole('student')">高中同学</div>
        <div class="role-opt" data-role="teacher" onclick="pickRole('teacher')">科任教师</div>
        <div class="role-opt" data-role="member" onclick="pickRole('member')">课题组成员</div>
      </div>
      <input type="text" class="name-input" id="raterName" placeholder="昵称或备注（选填，可直接开始）" oninput="saveProfile()">
      <button type="button" class="primary-full-btn" onclick="closeModals(true)">开始阅读盲评</button>
    </div>
  </div>

  <!-- 题号快速跳转弹窗 -->
  <div class="modal-mask" id="pickerModal" onclick="if(event.target===this)closeModals(false)">
    <div class="modal-sheet">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <h2 style="margin:0;font-size:16.5px;">题目导航与完成进度</h2>
        <span id="pickerStat" style="font-size:12.5px;color:#16a34a;font-weight:700;"></span>
      </div>
      <div class="q-grid" id="qGrid"></div>
      <button type="button" class="primary-full-btn" onclick="closeModals(false)">返回继续阅读</button>
    </div>
  </div>

<script>
const RAW_ARENA_ITEMS = {embedded_json};
let currentIdx = 0;
let mobileSide = "L";
const STORAGE_KEY = "gaokao_ai_arena_draft_v2";
const SESSION_KEY = "gaokao_ai_arena_session_v2";
const ORDER_KEY = "gaokao_ai_arena_order_v2";
const PROFILE_KEY = "gaokao_ai_arena_profile_v2";
let stateVotes = {{}};
let userProfile = {{ role: "student", name: "", started: false }};
let autoSaveTimer = null;

function getOrCreateSessionId() {{
  try {{
    let sid = localStorage.getItem(SESSION_KEY);
    if (sid && sid.length >= 12) return sid;
    const rand = (window.crypto && crypto.randomUUID)
      ? crypto.randomUUID()
      : (Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 12));
    sid = "sess_" + rand;
    localStorage.setItem(SESSION_KEY, sid);
    return sid;
  }} catch (e) {{
    return "sess_ephemeral_" + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  }}
}}
const SESSION_ID = getOrCreateSessionId();

function shuffleArr(arr) {{
  const a = arr.slice();
  for (let i = a.length - 1; i > 0; i--) {{
    const j = Math.floor(Math.random() * (i + 1));
    const tmp = a[i]; a[i] = a[j]; a[j] = tmp;
  }}
  return a;
}}

function buildPersonalizedItems() {{
  const byPid = {{}};
  RAW_ARENA_ITEMS.forEach(it => {{ byPid[it.pid] = it; }});
  try {{
    const savedOrder = JSON.parse(localStorage.getItem(ORDER_KEY) || "null");
    if (Array.isArray(savedOrder) && savedOrder.length === RAW_ARENA_ITEMS.length && savedOrder.every(p => byPid[p])) {{
      return savedOrder.map(p => byPid[p]);
    }}
  }} catch (e) {{}}
  const s1 = shuffleArr(RAW_ARENA_ITEMS.filter(it => !it.isPdf));
  const s2 = shuffleArr(RAW_ARENA_ITEMS.filter(it => it.isPdf));
  const head = [...s1.slice(0, Math.min(3, s1.length))];
  if (s2.length > 0) head.push(s2[0]);
  const rest = shuffleArr([...s1.slice(Math.min(3, s1.length)), ...s2.slice(1)]);
  const finalItems = [...shuffleArr(head), ...rest];
  try {{ localStorage.setItem(ORDER_KEY, JSON.stringify(finalItems.map(it => it.pid))); }} catch (e) {{}}
  return finalItems;
}}
const ARENA_ITEMS = buildPersonalizedItems();

try {{
  const saved = localStorage.getItem(STORAGE_KEY);
  if (saved) stateVotes = JSON.parse(saved) || {{}};
  const prof = localStorage.getItem(PROFILE_KEY);
  if (prof) userProfile = Object.assign(userProfile, JSON.parse(prof));
}} catch (e) {{}}

function saveDraft() {{
  try {{ localStorage.setItem(STORAGE_KEY, JSON.stringify(stateVotes)); }} catch (e) {{}}
}}

function saveProfile() {{
  userProfile.name = (document.getElementById("raterName").value || "").trim();
  try {{ localStorage.setItem(PROFILE_KEY, JSON.stringify(userProfile)); }} catch (e) {{}}
  scheduleAutoSave();
}}

function pickRole(role) {{
  userProfile.role = role;
  document.querySelectorAll("#roleGrid .role-opt").forEach(el => {{
    el.classList.toggle("active", el.dataset.role === role);
  }});
  saveProfile();
}}

function openDrawer(which) {{
  if (which === "picker") {{
    let htmlGrid = "";
    let cnt = 0;
    ARENA_ITEMS.forEach((it, idx) => {{
      const done = Boolean(stateVotes[it.pid] && stateVotes[it.pid].choice);
      if (done) cnt++;
      const cls = ["q-cell"];
      if (done) cls.push("done");
      if (idx === currentIdx) cls.push("current");
      htmlGrid += `<div class="${{cls.join(' ')}}" onclick="closeModals(false);goStep(${{idx}})">第${{idx+1}}题<br><small>${{it.subject}}${{done?' ✓':''}}</small></div>`;
    }});
    document.getElementById("qGrid").innerHTML = htmlGrid;
    document.getElementById("pickerStat").textContent = `已存 ${{cnt}} / ${{ARENA_ITEMS.length}} 题`;
    document.getElementById("pickerModal").classList.add("open");
  }} else {{
    document.getElementById("welcomeModal").classList.add("open");
  }}
}}

function closeModals(markStarted) {{
  if (markStarted) {{
    userProfile.started = true;
    saveProfile();
  }}
  document.getElementById("welcomeModal").classList.remove("open");
  document.getElementById("pickerModal").classList.remove("open");
}}

function escapeHtml(s) {{
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}}

function renderMarkdownAndMath(rawText) {{
  if (!rawText) return "";
  let text = String(rawText).replace(/【第2轮追问回答】/g, '<div class="turn2-divider">💬 第 2 轮追问回答</div>\\n\\n');
  const codeBlocks = [];
  const mathBlocks = [];

  text = text.replace(/```[\\s\\S]*?```/g, (m) => {{
    codeBlocks.push(m);
    return "\\x00CODE" + (codeBlocks.length - 1) + "\\x00";
  }});
  text = text.replace(/\\$\\$([\\s\\S]*?)\\$\\$|\\\\\\[([\\s\\S]*?)\\\\\\]/g, (m, g1, g2) => {{
    mathBlocks.push({{ expr: (g1 !== undefined ? g1 : g2), display: true }});
    return "\\x00MATH" + (mathBlocks.length - 1) + "\\x00";
  }});
  text = text.replace(/\\$(?!\\$)((?:\\\\.|[^$\\n])+?)\\$|\\\\\\(([\\s\\S]*?)\\\\\\)/g, (m, g1, g2) => {{
    mathBlocks.push({{ expr: (g1 !== undefined ? g1 : g2), display: false }});
    return "\\x00MATH" + (mathBlocks.length - 1) + "\\x00";
  }});

  text = text.replace(/\\x00CODE(\\d+)\\x00/g, (_, idx) => codeBlocks[Number(idx)]);
  let htmlOut = (window.marked && typeof window.marked.parse === "function")
    ? window.marked.parse(text, {{ gfm: true, breaks: true }})
    : ("<div style='white-space:pre-wrap'>" + escapeHtml(text) + "</div>");

  htmlOut = htmlOut.replace(/\\x00MATH(\\d+)\\x00/g, (_, idx) => {{
    const item = mathBlocks[Number(idx)];
    if (window.katex && typeof window.katex.renderToString === "function") {{
      try {{
        return window.katex.renderToString(item.expr.trim(), {{ displayMode: item.display, throwOnError: false, strict: false }});
      }} catch (e) {{
        return "<code>" + escapeHtml(item.expr) + "</code>";
      }}
    }}
    return item.display ? ("$$" + escapeHtml(item.expr) + "$$") : ("$" + escapeHtml(item.expr) + "$");
  }});
  return htmlOut;
}}

function switchMobilePane(side) {{
  mobileSide = side;
  document.getElementById("tabBtnA").classList.toggle("active", side === "L");
  document.getElementById("tabBtnB").classList.toggle("active", side === "R");
  document.getElementById("paneA").classList.toggle("hidden-mobile", side !== "L");
  document.getElementById("paneB").classList.toggle("hidden-mobile", side !== "R");
}}

function renderPane(bodyEl, headEl, linkEl, label, isPdf, textVal, pdfUrl, pagesCnt) {{
  if (isPdf && pdfUrl) {{
    headEl.textContent = `${{label}}（编译讲义 PDF · 共 ${{pagesCnt}} 页）`;
    linkEl.style.display = "inline";
    linkEl.href = pdfUrl;
    bodyEl.className = "";
    bodyEl.innerHTML = `
      <div class="pdf-mobile-card">
        <div style="font-size:28px;margin-bottom:4px;">📄</div>
        <div style="font-weight:700;font-size:15px;">${{label}} · 实机编译 PDF 讲义</div>
        <div style="font-size:12.5px;color:#64748b;margin-top:2px;">共 ${{pagesCnt}} 页高清排版文档，点击下方全屏翻阅</div>
        <a class="pdf-open-cta" href="${{pdfUrl}}" target="_blank">打开阅读 ${{label}} (PDF) ↗</a>
      </div>
      <iframe class="pdf-desktop-frame" src="${{pdfUrl}}#view=FitH"></iframe>`;
  }} else {{
    headEl.textContent = label;
    linkEl.style.display = "none";
    bodyEl.className = "md-rendered";
    bodyEl.innerHTML = renderMarkdownAndMath(textVal);
  }}
}}

function syncUIState() {{
  const it = ARENA_ITEMS[currentIdx];
  const rec = stateVotes[it.pid] || {{ choice: null, error_flag: "NONE" }};
  const answeredCnt = Object.values(stateVotes).filter(v => v && v.choice).length;

  document.getElementById("navStepText").textContent = `${{currentIdx + 1}} / ${{ARENA_ITEMS.length}}`;
  document.getElementById("navSubjText").textContent = it.subject;
  document.getElementById("btnPrev").disabled = (currentIdx === 0);
  document.getElementById("btnNext").disabled = (currentIdx >= ARENA_ITEMS.length - 1);

  const pct = Math.min(100, Math.round((answeredCnt / Math.max(1, ARENA_ITEMS.length)) * 100));
  document.getElementById("progressFill").style.width = pct + "%";

  document.getElementById("btnWinL").classList.toggle("active", rec.choice === "L");
  document.getElementById("btnWinTIE").classList.toggle("active", rec.choice === "TIE");
  document.getElementById("btnWinR").classList.toggle("active", rec.choice === "R");
  document.getElementById("paneA").classList.toggle("picked", rec.choice === "L");
  document.getElementById("paneB").classList.toggle("picked", rec.choice === "R");

  const errVal = rec.error_flag || "NONE";
  document.getElementById("btnFlag").classList.toggle("flagged", errVal !== "NONE");
  document.querySelectorAll("#flagPopover .flag-opt").forEach(btn => {{
    btn.classList.toggle("active", btn.dataset.err === errVal);
  }});

  document.getElementById("tabBtnA").textContent = rec.choice === "L" ? "答卷 A ✓" : "答卷 A";
  document.getElementById("tabBtnB").textContent = rec.choice === "R" ? "答卷 B ✓" : "答卷 B";
}}

function goStep(idx) {{
  if (idx < 0 || idx >= ARENA_ITEMS.length) return;
  currentIdx = idx;
  const it = ARENA_ITEMS[idx];
  document.getElementById("flagPopover").classList.remove("open");
  document.getElementById("stageTitle").textContent = it.title;
  document.getElementById("stagePrompt").innerHTML = renderMarkdownAndMath(it.prompt);
  document.getElementById("promptBox").open = true;

  renderPane(document.getElementById("bodyA"), document.getElementById("headA"), document.getElementById("deskPdfLinkA"), "答卷 A", it.isPdf, it.leftText, it.leftPdf, it.leftPages);
  renderPane(document.getElementById("bodyB"), document.getElementById("headB"), document.getElementById("deskPdfLinkB"), "答卷 B", it.isPdf, it.rightText, it.rightPdf, it.rightPages);

  switchMobilePane("L");
  syncUIState();
  window.scrollTo({{ top: 0, behavior: "smooth" }});
}}

function toggleFlagPopover() {{
  document.getElementById("flagPopover").classList.toggle("open");
}}

function pickErr(errCode) {{
  const it = ARENA_ITEMS[currentIdx];
  const prev = stateVotes[it.pid] || {{ choice: null }};
  stateVotes[it.pid] = {{ choice: prev.choice, error_flag: errCode }};
  saveDraft();
  syncUIState();
  document.getElementById("flagPopover").classList.remove("open");
  scheduleAutoSave();
}}

function castVote(choice) {{
  const it = ARENA_ITEMS[currentIdx];
  const prev = stateVotes[it.pid] || {{ error_flag: "NONE" }};
  stateVotes[it.pid] = {{ choice: choice, error_flag: prev.error_flag || "NONE" }};
  saveDraft();
  syncUIState();
  scheduleAutoSave();

  if (currentIdx < ARENA_ITEMS.length - 1) {{
    setTimeout(() => {{ goStep(currentIdx + 1); }}, 240);
  }}
}}

function buildVotePayload() {{
  const answered = Object.values(stateVotes).filter(v => v && v.choice).length;
  return {{
    answered: answered,
    payload: {{
      session_id: SESSION_ID,
      role: userProfile.role || "student",
      rater: (userProfile.name || "anonymous").slice(0, 80),
      answered_count: answered,
      total_count: ARENA_ITEMS.length,
      votes: stateVotes,
      user_agent: navigator.userAgent.slice(0, 180)
    }}
  }};
}}

async function pushToSupabase(payload) {{
  const dbCfg = window.GAOKAO_ARENA_DB || {{}};
  if (!dbCfg.supabaseUrl || !dbCfg.supabaseAnonKey) return false;
  const endpoint = dbCfg.supabaseUrl.replace(/\\/+$/, "") + "/rest/v1/" + (dbCfg.tableName || "arena_votes");
  const reqHeaders = {{
    "Content-Type": "application/json",
    "apikey": dbCfg.supabaseAnonKey,
    "Prefer": "return=minimal"
  }};
  if (!String(dbCfg.supabaseAnonKey).startsWith("sb_")) {{
    reqHeaders["Authorization"] = "Bearer " + dbCfg.supabaseAnonKey;
  }}
  const resp = await fetch(endpoint, {{ method: "POST", headers: reqHeaders, body: JSON.stringify(payload) }});
  if (!resp.ok) throw new Error("HTTP " + resp.status);
  return true;
}}

function scheduleAutoSave() {{
  const info = buildVotePayload();
  if (info.answered === 0) return;
  const badge = document.getElementById("autoSaveBadge");
  badge.className = "sync-tag";
  badge.textContent = "⏳ 保存中…";
  if (autoSaveTimer) clearTimeout(autoSaveTimer);
  autoSaveTimer = setTimeout(async () => {{
    try {{
      const latest = buildVotePayload();
      if (latest.answered === 0) return;
      const ok = await pushToSupabase(latest.payload);
      if (ok) {{
        badge.className = "sync-tag ok";
        badge.textContent = `☁️ 已存 ${{latest.answered}} 题`;
      }}
    }} catch (e) {{
      badge.className = "sync-tag";
      badge.textContent = "⚠️ 待重试";
    }}
  }}, 380);
}}

window.addEventListener("DOMContentLoaded", () => {{
  document.getElementById("raterName").value = userProfile.name || "";
  document.querySelectorAll("#roleGrid .role-opt").forEach(el => {{
    el.classList.toggle("active", el.dataset.role === (userProfile.role || "student"));
  }});
  const answeredCnt = Object.values(stateVotes).filter(v => v && v.choice).length;
  if (answeredCnt > 0) {{
    const badge = document.getElementById("autoSaveBadge");
    badge.className = "sync-tag ok";
    badge.textContent = `☁️ 已存 ${{answeredCnt}} 题`;
  }}
  if (!userProfile.started && answeredCnt === 0) {{
    document.getElementById("welcomeModal").classList.add("open");
  }}
  if (ARENA_ITEMS.length > 0) goStep(0);
}});
</script>
</body>
</html>"""

    (docs_dir / "arena.html").write_text(arena_html, encoding="utf-8")
    print(f"[OK] 已生成沉浸式富文本+PDF内嵌版双盲评审台 -> {docs_dir / 'arena.html'} (含 {len(s2_pool[:s2_quota])*2} 份盲化 PDF)")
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
