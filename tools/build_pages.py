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
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>师生双盲评审台 · Gaokao-AI-Arena ({TEAM_NAME})</title>
{FRONTEND_LIBS_HEAD}
<script src="./db_config.js"></script>
<style>
{SHARED_NAV_CSS}
  .arena-shell {{ display:flex; flex-direction:column; gap:16px; }}
  .header-panel {{ background:#fff; border:1px solid var(--border); border-radius:14px; padding:18px 22px; box-shadow:0 1px 3px rgba(15,23,42,0.03); }}
  .header-top {{ display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:12px; }}
  .header-top h1 {{ margin:0; font-size:20px; }}
  .header-desc {{ font-size:13.5px; color:#475569; margin-top:4px; }}
  .rater-bar {{ display:flex; gap:12px; flex-wrap:wrap; align-items:center; margin-top:14px; padding-top:12px; border-top:1px solid #f1f5f9; font-size:13.5px; }}
  .rater-bar select, .rater-bar input {{ padding:6px 10px; border:1px solid #cbd5e1; border-radius:8px; font-size:13.5px; background:#fff; }}

  /* 顶部题号胶囊进度导航 */
  .step-nav {{ display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:10px; background:#fff; border:1px solid var(--border); border-radius:12px; padding:10px 16px; }}
  .pills-wrap {{ display:flex; gap:6px; flex-wrap:wrap; align-items:center; }}
  .step-pill {{ border:1px solid #cbd5e1; background:#f8fafc; color:#334155; font-size:12.5px; font-weight:600; padding:5px 11px; border-radius:999px; cursor:pointer; transition:all 0.15s; }}
  .step-pill:hover {{ border-color:var(--accent); color:var(--accent); }}
  .step-pill.current {{ background:var(--accent); border-color:var(--accent); color:#fff; box-shadow:0 2px 6px rgba(37,99,235,0.25); }}
  .step-pill.done {{ background:#dcfce7; border-color:#86efac; color:#166534; }}
  .step-pill.done.current {{ background:var(--accent); border-color:var(--accent); color:#fff; }}
  .progress-stat {{ font-size:13px; color:var(--muted); font-weight:600; }}

  /* 题目与并排答卷主舞台 */
  .stage-card {{ background:#fff; border:1px solid var(--border); border-radius:14px; padding:20px 22px; box-shadow:0 2px 8px rgba(15,23,42,0.03); }}
  .stage-head {{ display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:10px; margin-bottom:12px; }}
  .stage-title-group {{ display:flex; align-items:center; gap:10px; flex-wrap:wrap; }}
  .badge {{ background:var(--accent-soft); color:#1d4ed8; font-size:12px; font-weight:700; padding:3px 10px; border-radius:999px; }}
  .badge.pdf {{ background:#fef3c7; color:#b45309; }}
  .stage-title {{ font-size:17px; font-weight:700; color:#0f172a; }}

  .prompt-collapse {{ background:#f8fafc; border:1px solid #e2e8f0; border-left:4px solid var(--accent); border-radius:10px; padding:12px 16px; margin-bottom:18px; }}
  .prompt-label {{ font-size:12.5px; font-weight:700; color:#1e40af; text-transform:uppercase; letter-spacing:0.03em; margin-bottom:6px; display:flex; justify-content:space-between; }}
  .prompt-body {{ font-size:14px; color:#1e293b; }}

  /* 移动端单列切换器 */
  .mobile-tabs {{ display:none; gap:8px; margin-bottom:12px; }}
  .m-tab {{ flex:1; text-align:center; padding:8px; border-radius:8px; border:1px solid #cbd5e1; background:#f8fafc; font-weight:600; font-size:13.5px; cursor:pointer; }}
  .m-tab.active {{ background:var(--accent); color:#fff; border-color:var(--accent); }}
  @media (max-width:900px) {{
    .mobile-tabs {{ display:flex; }}
    .arena-cols.mode-L .col-R {{ display:none; }}
    .arena-cols.mode-R .col-L {{ display:none; }}
  }}

  .arena-cols {{ display:grid; grid-template-columns:1fr 1fr; gap:18px; align-items:stretch; }}
  @media (max-width:900px) {{ .arena-cols {{ grid-template-columns:1fr; }} }}

  .ans-col {{ border:1.5px solid #e2e8f0; border-radius:12px; background:#ffffff; display:flex; flex-direction:column; overflow:hidden; transition:border-color 0.2s, box-shadow 0.2s; }}
  .ans-col.selected-win {{ border-color:var(--accent); box-shadow:0 0 0 3px rgba(37,99,235,0.12); }}
  .ans-col-header {{ background:#f8fafc; padding:10px 16px; border-bottom:1px solid #e2e8f0; display:flex; align-items:center; justify-content:space-between; font-weight:700; font-size:14px; color:#0f172a; }}
  .open-pdf-btn {{ font-size:12px; font-weight:600; color:var(--accent); text-decoration:none; background:#eff6ff; border:1px solid #bfdbfe; padding:3px 10px; border-radius:6px; }}
  .open-pdf-btn:hover {{ background:#dbeafe; }}

  /* 富文本 Markdown + KaTeX 精排样式 */
  .md-rendered {{ padding:18px 20px; font-size:14.5px; line-height:1.78; color:#1e293b; overflow-x:auto; }}
  .md-rendered > *:first-child {{ margin-top:0; }}
  .md-rendered > *:last-child {{ margin-bottom:0; }}
  .md-rendered h1, .md-rendered h2, .md-rendered h3, .md-rendered h4 {{ color:#0f172a; line-height:1.4; margin:1.15em 0 0.5em; font-weight:700; }}
  .md-rendered h1, .md-rendered h2 {{ font-size:16.5px; border-bottom:1px solid #f1f5f9; padding-bottom:6px; }}
  .md-rendered h3 {{ font-size:15.5px; color:#1e3a8a; }}
  .md-rendered h4 {{ font-size:14.5px; }}
  .md-rendered p {{ margin:0.65em 0; }}
  .md-rendered ul, .md-rendered ol {{ margin:0.6em 0; padding-left:1.45em; }}
  .md-rendered li {{ margin:0.32em 0; }}
  .md-rendered strong {{ color:#0f172a; font-weight:700; }}
  .md-rendered blockquote {{ margin:0.85em 0; padding:10px 14px; background:#eff6ff; border-left:4px solid #3b82f6; border-radius:0 8px 8px 0; color:#1e3a8a; font-size:13.8px; }}
  .md-rendered hr {{ border:none; border-top:2px dashed #cbd5e1; margin:1.4em 0; }}
  .md-rendered pre {{ background:#0f172a; color:#f8fafc; padding:12px 14px; border-radius:8px; overflow-x:auto; font-size:12.5px; line-height:1.5; }}
  .md-rendered code {{ background:#f1f5f9; color:#be123c; padding:1px 5px; border-radius:4px; font-size:0.9em; }}
  .md-rendered pre code {{ background:transparent; color:inherit; padding:0; }}
  .md-rendered table {{ width:100%; border-collapse:collapse; margin:0.9em 0; font-size:13.5px; }}
  .md-rendered th, .md-rendered td {{ border:1px solid #cbd5e1; padding:7px 10px; text-align:left; }}
  .md-rendered th {{ background:#f8fafc; font-weight:700; }}
  .katex-display {{ overflow-x:auto; overflow-y:hidden; padding:4px 0; margin:0.75em 0 !important; }}
  .turn2-divider {{ display:inline-block; background:#dbeafe; color:#1e40af; font-weight:700; font-size:12.5px; padding:3px 10px; border-radius:6px; margin:8px 0 4px; }}

  /* PDF 内嵌阅读窗 */
  .pdf-viewer-wrap {{ width:100%; height:720px; background:#525659; display:flex; flex-direction:column; }}
  .pdf-frame {{ width:100%; height:100%; border:none; }}

  /* 粘性底部投票操作栏 */
  .sticky-vote-bar {{ position:sticky; bottom:12px; z-index:80; background:rgba(255,255,255,0.96); backdrop-filter:blur(8px); border:1.5px solid #cbd5e1; border-radius:14px; padding:14px 20px; margin-top:18px; box-shadow:0 8px 24px rgba(15,23,42,0.10); display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px; }}
  .vote-btns {{ display:flex; gap:10px; flex-wrap:wrap; align-items:center; }}
  .v-btn {{ border:1.5px solid #cbd5e1; background:#fff; color:#0f172a; font-size:14.5px; font-weight:700; padding:9px 18px; border-radius:10px; cursor:pointer; transition:all 0.15s; }}
  .v-btn:hover {{ border-color:var(--accent); color:var(--accent); background:#f8fafc; }}
  .v-btn.active {{ background:var(--accent); border-color:var(--accent); color:#fff; box-shadow:0 3px 10px rgba(37,99,235,0.28); }}
  .err-and-nav {{ display:flex; align-items:center; gap:10px; flex-wrap:wrap; }}
  .err-select {{ padding:8px 10px; border-radius:8px; border:1px solid #cbd5e1; font-size:13px; background:#f8fafc; color:#334155; }}
  .nav-btn {{ border:1px solid #cbd5e1; background:#f1f5f9; color:#0f172a; font-weight:600; font-size:13.5px; padding:8px 14px; border-radius:8px; cursor:pointer; }}
  .nav-btn:hover:not(:disabled) {{ background:#e2e8f0; }}
  .nav-btn:disabled {{ opacity:0.45; cursor:not-allowed; }}
  .nav-btn.primary {{ background:#0f172a; color:#fff; border-color:#0f172a; }}

  /* 提交面板 */
  .submit-card {{ background:#fff; border:2px solid var(--accent); border-radius:14px; padding:24px; text-align:center; }}
  .submit-main-btn {{ background:var(--good); color:#fff; border:none; border-radius:10px; padding:12px 32px; font-size:16px; font-weight:700; cursor:pointer; box-shadow:0 4px 14px rgba(22,163,74,0.25); transition:transform 0.1s, background 0.15s; }}
  .submit-main-btn:hover {{ background:#15803d; transform:translateY(-1px); }}
  .submit-main-btn:disabled {{ opacity:0.6; cursor:wait; }}
  .status-msg {{ margin-top:12px; font-size:14px; font-weight:600; }}
  .status-msg.ok {{ color:var(--good); }}
  .status-msg.err {{ color:var(--bad); }}
</style>
</head>
<body>
  {_nav_bar("arena")}
  <main class="container">
    <div class="arena-shell">
      <div class="header-panel">
        <div class="header-top">
          <div>
            <h1>高中理科 AI 辅助教学表现 · 师生双盲评审台</h1>
            <div class="header-desc">由 <strong>{TEAM_NAME}</strong> 构建。<strong>每勾选 1 题系统都会实时自动保存到云端数据库</strong>——哪怕只答 1~4 组直接关闭微信/网页，数据也 100% 留存！推荐轻松完成 <strong>4 组</strong> 即可（系统已为您随机抽取包含答疑与 PDF 讲义的均衡题序），有余力欢迎挑战全部 12 组。</div>
          </div>
        </div>
        <div class="rater-bar">
          <label><strong>您的身份：</strong>
            <select id="raterRole" onchange="scheduleAutoSave()">
              <option value="student">高中同学</option>
              <option value="teacher">科任教师</option>
              <option value="member">众从帮课题组成员</option>
            </select>
          </label>
          <label><strong>署名/备注（选填）：</strong>
            <input type="text" id="raterName" placeholder="如：高二理科张同学 / 化学王老师" oninput="scheduleAutoSave()">
          </label>
        </div>
      </div>

      <div class="step-nav">
        <div class="pills-wrap" id="stepPills"></div>
        <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;">
          <span id="autoSaveBadge" style="font-size:12.5px;color:#16a34a;font-weight:600;">☁️ 逐题自动云端保存已开启</span>
          <div class="progress-stat" id="progressStat">已评 0 / 0 组（推荐 ≥4 组）</div>
        </div>
      </div>

      <div class="stage-card" id="stageCard">
        <div class="stage-head">
          <div class="stage-title-group">
            <span class="badge" id="stageBadge"></span>
            <span class="stage-title" id="stageTitle"></span>
          </div>
        </div>

        <div class="prompt-collapse">
          <div class="prompt-label"><span>学生提问 / 教研任务要求</span></div>
          <div class="prompt-body md-rendered" id="stagePrompt" style="padding:0;"></div>
        </div>

        <div class="mobile-tabs" id="mobileTabs">
          <div class="m-tab active" onclick="setMobileTab('BOTH')">双栏对照</div>
          <div class="m-tab" onclick="setMobileTab('L')">只看【答卷左】</div>
          <div class="m-tab" onclick="setMobileTab('R')">只看【答卷右】</div>
        </div>

        <div class="arena-cols" id="arenaCols">
          <div class="ans-col col-L" id="colLeft">
            <div class="ans-col-header">
              <span id="leftHeaderLabel">匿名答卷【左】</span>
              <a id="leftPdfLink" class="open-pdf-btn" href="#" target="_blank" style="display:none;">全屏打开 PDF ↗</a>
            </div>
            <div id="leftBody"></div>
          </div>
          <div class="ans-col col-R" id="colRight">
            <div class="ans-col-header">
              <span id="rightHeaderLabel">匿名答卷【右】</span>
              <a id="rightPdfLink" class="open-pdf-btn" href="#" target="_blank" style="display:none;">全屏打开 PDF ↗</a>
            </div>
            <div id="rightBody"></div>
          </div>
        </div>

        <div class="sticky-vote-bar">
          <div class="vote-btns">
            <button type="button" class="v-btn" id="btnWinL" onclick="castVote('L')">👈 答卷【左】更好</button>
            <button type="button" class="v-btn" id="btnWinTIE" onclick="castVote('TIE')">🤝 难分伯仲</button>
            <button type="button" class="v-btn" id="btnWinR" onclick="castVote('R')">答卷【右】更好 👉</button>
          </div>
          <div class="err-and-nav">
            <select class="err-select" id="errSelect" onchange="updateErrorFlag()">
              <option value="NONE">科学性排雷：均无明显错误</option>
              <option value="L_ERR">⚠️ 答卷【左】有科学/超纲错误</option>
              <option value="R_ERR">⚠️ 答卷【右】有科学/超纲错误</option>
              <option value="BOTH_ERR">⚠️ 两边都有科学错误</option>
            </select>
            <button type="button" class="nav-btn" id="btnPrev" onclick="goStep(currentIdx - 1)">← 上一组</button>
            <button type="button" class="nav-btn primary" id="btnNext" onclick="goStep(currentIdx + 1)">下一组 →</button>
          </div>
        </div>
      </div>

      <div class="submit-card" id="submitCard">
        <div style="font-size:15px;margin-bottom:12px;color:#1e293b;" id="submitHint">
          完成任意题目评测后，点击下方按钮即可一键提交您的盲评结果：
        </div>
        <button type="button" class="submit-main-btn" id="btnSubmitDb" onclick="submitVotes()">🚀 一键提交双盲评审结果</button>
        <div class="status-msg" id="submitStatus"></div>
      </div>
    </div>

    <footer class="footer">
      Gaokao-AI-Arena · {TEAM_NAME} · 在线富文本公式渲染与匿名 PDF 双盲评审系统
    </footer>
  </main>

<script>
const RAW_ARENA_ITEMS = {embedded_json};
let currentIdx = 0;
const STORAGE_KEY = "gaokao_ai_arena_draft_v2";
const SESSION_KEY = "gaokao_ai_arena_session_v2";
const ORDER_KEY = "gaokao_ai_arena_order_v2";
let stateVotes = {{}};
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

/**
 * 为每位同学固定生成一套『前 4 题必含 3 道答疑 + 1 道 PDF 讲义』的个性化随机题序并持久化到 localStorage
 * 这样即使大家只做前 3~4 题就关掉网页，全部 12 组题（含后排 PDF 讲义题）都能获得完全均匀的人工盲评样本！
 */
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
  const head = [];
  head.push(...s1.slice(0, Math.min(3, s1.length)));
  if (s2.length > 0) head.push(s2[0]);
  const rest = shuffleArr([...s1.slice(Math.min(3, s1.length)), ...s2.slice(1)]);
  const finalItems = [...shuffleArr(head), ...rest];
  try {{
    localStorage.setItem(ORDER_KEY, JSON.stringify(finalItems.map(it => it.pid)));
  }} catch (e) {{}}
  return finalItems;
}}

const ARENA_ITEMS = buildPersonalizedItems();

try {{
  const saved = localStorage.getItem(STORAGE_KEY);
  if (saved) stateVotes = JSON.parse(saved) || {{}};
}} catch (e) {{}}

function saveDraft() {{
  try {{ localStorage.setItem(STORAGE_KEY, JSON.stringify(stateVotes)); }} catch (e) {{}}
}}

function escapeHtml(s) {{
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}}

/**
 * 保护 LaTeX 数学公式后再交给 marked 渲染 Markdown，最后调用 KaTeX 精确排版公式
 * 彻底解决 Markdown 把 $x_1 + x_2$ 里的下划线吞成斜体 <em>、把 \\\\ 吞成单反斜杠的经典顽疾
 */
function renderMarkdownAndMath(rawText) {{
  if (!rawText) return "";
  let text = String(rawText).replace(/【第2轮追问回答】/g, '<div class="turn2-divider">💬 第 2 轮深度追问回答</div>\\n\\n');

  const codeBlocks = [];
  const mathBlocks = [];

  // 1. 保护代码块 ```...```
  text = text.replace(/```[\\s\\S]*?```/g, (m) => {{
    codeBlocks.push(m);
    return "\\x00CODE" + (codeBlocks.length - 1) + "\\x00";
  }});

  // 2. 保护行间公式 $$...$$ 与 \\[...\\]
  text = text.replace(/\\$\\$([\\s\\S]*?)\\$\\$|\\\\\\[([\\s\\S]*?)\\\\\\]/g, (m, g1, g2) => {{
    const expr = (g1 !== undefined ? g1 : g2);
    mathBlocks.push({{ expr: expr, display: true }});
    return "\\x00MATH" + (mathBlocks.length - 1) + "\\x00";
  }});

  // 3. 保护行内公式 $...$ 与 \\(...\\)
  text = text.replace(/\\$(?!\\$)((?:\\\\.|[^$\\n])+?)\\$|\\\\\\(([\\s\\S]*?)\\\\\\)/g, (m, g1, g2) => {{
    const expr = (g1 !== undefined ? g1 : g2);
    mathBlocks.push({{ expr: expr, display: false }});
    return "\\x00MATH" + (mathBlocks.length - 1) + "\\x00";
  }});

  // 4. 还原代码块并执行 Markdown 渲染
  text = text.replace(/\\x00CODE(\\d+)\\x00/g, (_, idx) => codeBlocks[Number(idx)]);
  let htmlOut = "";
  if (window.marked && typeof window.marked.parse === "function") {{
    htmlOut = window.marked.parse(text, {{ gfm: true, breaks: true }});
  }} else {{
    htmlOut = "<div style='white-space:pre-wrap'>" + escapeHtml(text) + "</div>";
  }}

  // 5. 用 KaTeX 将保护好的公式直接渲染为精美数学 HTML
  htmlOut = htmlOut.replace(/\\x00MATH(\\d+)\\x00/g, (_, idx) => {{
    const item = mathBlocks[Number(idx)];
    if (window.katex && typeof window.katex.renderToString === "function") {{
      try {{
        return window.katex.renderToString(item.expr.trim(), {{
          displayMode: item.display,
          throwOnError: false,
          strict: false
        }});
      }} catch (e) {{
        return "<code>" + escapeHtml(item.expr) + "</code>";
      }}
    }}
    return item.display ? ("$$" + escapeHtml(item.expr) + "$$") : ("$" + escapeHtml(item.expr) + "$");
  }});

  return htmlOut;
}}

function renderPills() {{
  const wrap = document.getElementById("stepPills");
  let answeredCnt = 0;
  let htmlPills = "";
  ARENA_ITEMS.forEach((it, idx) => {{
    const v = stateVotes[it.pid];
    const isDone = Boolean(v && v.choice);
    if (isDone) answeredCnt++;
    const cls = ["step-pill"];
    if (idx === currentIdx) cls.push("current");
    if (isDone) cls.push("done");
    const check = isDone ? " ✓" : "";
    htmlPills += `<button type="button" class="${{cls.join(' ')}}" onclick="goStep(${{idx}})">第${{idx + 1}}组·${{it.subject}}${{check}}</button>`;
  }});
  wrap.innerHTML = htmlPills;
  const tag = answeredCnt >= 4 ? "✓ 已达推荐题量" : "推荐完成 ≥4 组";
  document.getElementById("progressStat").textContent = `已评 ${{answeredCnt}} / ${{ARENA_ITEMS.length}} 组（${{tag}}）`;
}}

function renderSideContent(containerEl, linkEl, headerEl, sideLabel, isPdf, textVal, pdfUrl, pagesCnt) {{
  if (isPdf && pdfUrl) {{
    headerEl.textContent = `${{sideLabel}}（实机编译 PDF · 共 ${{pagesCnt}} 页）`;
    linkEl.style.display = "inline-block";
    linkEl.href = pdfUrl;
    containerEl.className = "pdf-viewer-wrap";
    containerEl.innerHTML = `<iframe class="pdf-frame" src="${{pdfUrl}}#view=FitH"></iframe>`;
  }} else {{
    headerEl.textContent = sideLabel;
    linkEl.style.display = "none";
    containerEl.className = "md-rendered";
    containerEl.innerHTML = renderMarkdownAndMath(textVal);
  }}
}}

function syncVoteButtons() {{
  const it = ARENA_ITEMS[currentIdx];
  const rec = stateVotes[it.pid] || {{ choice: null, error_flag: "NONE" }};
  document.getElementById("btnWinL").classList.toggle("active", rec.choice === "L");
  document.getElementById("btnWinTIE").classList.toggle("active", rec.choice === "TIE");
  document.getElementById("btnWinR").classList.toggle("active", rec.choice === "R");
  document.getElementById("colLeft").classList.toggle("selected-win", rec.choice === "L");
  document.getElementById("colRight").classList.toggle("selected-win", rec.choice === "R");
  document.getElementById("errSelect").value = rec.error_flag || "NONE";

  document.getElementById("btnPrev").disabled = (currentIdx === 0);
  document.getElementById("btnNext").disabled = (currentIdx >= ARENA_ITEMS.length - 1);
  renderPills();
}}

function goStep(idx) {{
  if (idx < 0 || idx >= ARENA_ITEMS.length) return;
  currentIdx = idx;
  const it = ARENA_ITEMS[idx];
  const badgeEl = document.getElementById("stageBadge");
  badgeEl.textContent = `${{it.subject}} · ${{it.scenarioLabel}}`;
  badgeEl.className = it.isPdf ? "badge pdf" : "badge";
  document.getElementById("stageTitle").textContent = `第 ${{idx + 1}}/${{ARENA_ITEMS.length}} 组：${{it.title}}`;
  document.getElementById("stagePrompt").innerHTML = renderMarkdownAndMath(it.prompt);

  renderSideContent(
    document.getElementById("leftBody"),
    document.getElementById("leftPdfLink"),
    document.getElementById("leftHeaderLabel"),
    "匿名答卷【左】",
    it.isPdf, it.leftText, it.leftPdf, it.leftPages
  );
  renderSideContent(
    document.getElementById("rightBody"),
    document.getElementById("rightPdfLink"),
    document.getElementById("rightHeaderLabel"),
    "匿名答卷【右】",
    it.isPdf, it.rightText, it.rightPdf, it.rightPages
  );

  syncVoteButtons();
  window.scrollTo({{ top: 0, behavior: "smooth" }});
}}

function castVote(choice) {{
  const it = ARENA_ITEMS[currentIdx];
  const prev = stateVotes[it.pid] || {{ error_flag: "NONE" }};
  stateVotes[it.pid] = {{ choice: choice, error_flag: prev.error_flag || "NONE" }};
  saveDraft();
  syncVoteButtons();
  scheduleAutoSave();

  // 若还没到最后一题，延迟 260ms 平滑自动翻到下一题，极大提升刷题顺滑感
  if (currentIdx < ARENA_ITEMS.length - 1) {{
    setTimeout(() => {{ goStep(currentIdx + 1); }}, 260);
  }} else {{
    document.getElementById("submitCard").scrollIntoView({{ behavior: "smooth", block: "center" }});
  }}
}}

function updateErrorFlag() {{
  const it = ARENA_ITEMS[currentIdx];
  const val = document.getElementById("errSelect").value;
  const prev = stateVotes[it.pid] || {{ choice: null }};
  stateVotes[it.pid] = {{ choice: prev.choice, error_flag: val }};
  saveDraft();
  scheduleAutoSave();
}}

function setMobileTab(mode) {{
  const cols = document.getElementById("arenaCols");
  cols.classList.remove("mode-L", "mode-R");
  if (mode === "L") cols.classList.add("mode-L");
  if (mode === "R") cols.classList.add("mode-R");
  const tabs = document.querySelectorAll("#mobileTabs .m-tab");
  tabs[0].classList.toggle("active", mode === "BOTH");
  tabs[1].classList.toggle("active", mode === "L");
  tabs[2].classList.toggle("active", mode === "R");
}}

function buildVotePayload() {{
  const answered = Object.values(stateVotes).filter(v => v && v.choice).length;
  return {{
    answered: answered,
    payload: {{
      session_id: SESSION_ID,
      role: document.getElementById("raterRole").value,
      rater: (document.getElementById("raterName").value || "anonymous").trim().slice(0, 80),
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
  const resp = await fetch(endpoint, {{
    method: "POST",
    headers: reqHeaders,
    body: JSON.stringify(payload)
  }});
  if (!resp.ok) {{
    const errTxt = await resp.text();
    throw new Error("HTTP " + resp.status + ": " + errTxt.slice(0, 140));
  }}
  return true;
}}

function scheduleAutoSave() {{
  const info = buildVotePayload();
  if (info.answered === 0) return;
  const badge = document.getElementById("autoSaveBadge");
  if (badge) {{
    badge.style.color = "#d97706";
    badge.textContent = "⏳ 正在自动同步云端…";
  }}
  if (autoSaveTimer) clearTimeout(autoSaveTimer);
  autoSaveTimer = setTimeout(async () => {{
    try {{
      const latest = buildVotePayload();
      if (latest.answered === 0) return;
      const ok = await pushToSupabase(latest.payload);
      if (ok && badge) {{
        badge.style.color = "#16a34a";
        badge.textContent = `☁️ 已自动存入云端（已保存 ${{latest.answered}} 组，随时离开不丢失）`;
      }}
    }} catch (e) {{
      if (badge) {{
        badge.style.color = "#dc2626";
        badge.textContent = "⚠️ 自动同步暂缓，请完成后点底部提交按钮";
      }}
    }}
  }}, 450);
}}

async function submitVotes() {{
  const info = buildVotePayload();
  const answered = info.answered;
  const payload = info.payload;
  const statusEl = document.getElementById("submitStatus");
  if (answered === 0) {{
    statusEl.className = "status-msg err";
    statusEl.textContent = "请至少完成 1 组题目的盲选后再提交！";
    return;
  }}

  const dbCfg = window.GAOKAO_ARENA_DB || {{}};
  if (dbCfg.supabaseUrl && dbCfg.supabaseAnonKey) {{
    if (autoSaveTimer) clearTimeout(autoSaveTimer);
    const btn = document.getElementById("btnSubmitDb");
    btn.disabled = true;
    statusEl.className = "status-msg";
    statusEl.textContent = "正在保存最终提交快照……";
    try {{
      await pushToSupabase(payload);
      const badge = document.getElementById("autoSaveBadge");
      if (badge) {{
        badge.style.color = "#16a34a";
        badge.textContent = `☁️ 已完成最终确认（共保存 ${{answered}} 组）`;
      }}
      statusEl.className = "status-msg ok";
      statusEl.innerHTML = `🎉 确认提交成功！您的 ${{answered}} 组盲评数据已安全存入「众从帮」云端数据库（如继续补答剩余题目，系统仍会自动为您更新存档），感谢支持！`;
      btn.disabled = false;
      btn.textContent = "✓ 已确认存入云端（可继续补答更新）";
      return;
    }} catch (err) {{
      btn.disabled = false;
      statusEl.className = "status-msg err";
      statusEl.textContent = "云端入库异常（" + err.message + "），已自动为您下载本地备份 JSON 文件。";
    }}
  }} else {{
    statusEl.className = "status-msg warn";
    statusEl.style.color = "#b45309";
    statusEl.textContent = "提示：云端数据库连接待激活，已自动为您导出 .json 投票文件。";
  }}

  const blob = new Blob([JSON.stringify(payload, null, 2)], {{ type: "application/json" }});
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "arena_vote_" + payload.rater + ".json";
  a.click();
}}

window.addEventListener("DOMContentLoaded", () => {{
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
