#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
零外部依赖多模型原生调用器 (基于 Python 标准库 urllib.request)
原生支持：
  1. Google Gemini API (`gemini` 协议，读取 GEMINI_API_KEY / GOOGLE_API_KEY)
  2. OpenAI Chat/Reasoning API (`openai` 协议，读取 OPENAI_API_KEY，兼容各类中转 Base URL)
  3. Anthropic Messages API (`anthropic` 协议，读取 ANTHROPIC_API_KEY)
  4. Mock 离线自检模式 (`mock` 协议，用于 --dry-run 验证全套编译与判分管线)
"""

from __future__ import annotations
from dataclasses import dataclass, field
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional


def strip_thinking_blocks(raw: str) -> str:
    """剥离聚合站国模（如 DeepSeek / Qwen / Kimi 推理版）正文中夹带的 <think>...</think> 思维链块"""
    if not raw:
        return ""
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL | re.IGNORECASE)
    # 若存在未闭合的前置 </think> 截断残留，一并清理
    if "</think>" in cleaned:
        cleaned = cleaned.split("</think>", 1)[-1]
    return cleaned.strip()


@dataclass
class ModelSpec:
    name: str                       # 展示名称，如 "Gemini-Pro"
    provider: str                   # "gemini" | "openai" | "anthropic" | "mock"
    model: str                      # 实际模型 ID
    api_key_env: str = ""           # 环境变量名
    api_key: str = ""               # 可选直接填入（推荐用环境变量）
    base_url: str = ""              # 可选自定义网关地址
    temperature: float = 0.2
    max_tokens: int = 16384
    timeout_sec: int = 300
    input_price_per_1m: float = 0.0   # USD / 1M input tokens
    output_price_per_1m: float = 0.0  # USD / 1M output tokens
    extra_params: Dict[str, Any] = field(default_factory=dict)

    def resolve_api_key(self) -> str:
        if self.api_key:
            return self.api_key
        if self.api_key_env and os.environ.get(self.api_key_env):
            return os.environ[self.api_key_env]
        defaults = {
            "gemini": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
            "openai": ["OPENAI_API_KEY"],
            "anthropic": ["ANTHROPIC_API_KEY"],
        }
        for env_name in defaults.get(self.provider, []):
            val = os.environ.get(env_name)
            if val:
                return val
        return ""


@dataclass
class GenerationResult:
    text: str
    turn_outputs: List[str]
    input_tokens: int = 0
    output_tokens: int = 0
    latency_sec: float = 0.0
    cost_usd: float = 0.0
    error: Optional[str] = None


def _http_post_json(
    url: str,
    payload: Dict[str, Any],
    headers: Dict[str, str],
    timeout_sec: int = 300,
    max_retries: int = 3,
) -> Dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req_headers = {"Content-Type": "application/json; charset=utf-8", **headers}

    last_err: Optional[Exception] = None
    for attempt in range(max_retries):
        req = urllib.request.Request(url, data=body, headers=req_headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw)
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace") if e.fp else ""
            last_err = RuntimeError(f"HTTP {e.code}: {err_body[:600]}")
            if e.code in (429, 500, 502, 503, 504) and attempt + 1 < max_retries:
                time.sleep(2.5 * (2 ** attempt))
                continue
            raise last_err
        except Exception as e:
            last_err = e
            if attempt + 1 < max_retries:
                time.sleep(2.0 * (2 ** attempt))
                continue
            raise last_err
    raise RuntimeError(str(last_err))


def _call_gemini_single(
    spec: ModelSpec,
    messages: List[Dict[str, str]],
    system_prompt: str = "",
) -> GenerationResult:
    api_key = spec.resolve_api_key()
    if not api_key:
        raise RuntimeError(f"[{spec.name}] 未找到 Gemini API Key（请设置环境变量 GEMINI_API_KEY 或在配置文件填入）")

    base = (spec.base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    url = f"{base}/models/{urllib.parse.quote(spec.model)}:generateContent?key={urllib.parse.quote(api_key)}"

    contents = []
    for m in messages:
        role = "model" if m["role"] == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": m["content"]}]})

    gen_cfg: Dict[str, Any] = {
        "temperature": spec.temperature,
        "maxOutputTokens": spec.max_tokens,
    }
    if "thinkingConfig" in spec.extra_params:
        gen_cfg["thinkingConfig"] = spec.extra_params["thinkingConfig"]

    payload: Dict[str, Any] = {"contents": contents, "generationConfig": gen_cfg}
    if system_prompt:
        payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

    t0 = time.perf_counter()
    data = _http_post_json(url, payload, headers={}, timeout_sec=spec.timeout_sec)
    dt = time.perf_counter() - t0

    candidates = data.get("candidates") or []
    parts = (candidates[0].get("content", {}).get("parts", []) if candidates else [])
    # 过滤掉 thought 内部思维块，只拼接正式输出文本
    out_chunks = [p.get("text", "") for p in parts if not p.get("thought", False) and "text" in p]
    text = "".join(out_chunks).strip()

    usage = data.get("usageMetadata", {})
    in_tok = int(usage.get("promptTokenCount", 0))
    out_tok = int(usage.get("candidatesTokenCount", 0)) + int(usage.get("thoughtsTokenCount", 0))
    cost = (in_tok * spec.input_price_per_1m + out_tok * spec.output_price_per_1m) / 1_000_000.0
    return GenerationResult(text=text, turn_outputs=[text], input_tokens=in_tok, output_tokens=out_tok, latency_sec=dt, cost_usd=cost)


def _call_openai_single(
    spec: ModelSpec,
    messages: List[Dict[str, str]],
    system_prompt: str = "",
) -> GenerationResult:
    api_key = spec.resolve_api_key()
    if not api_key:
        raise RuntimeError(f"[{spec.name}] 未找到 OpenAI API Key（请设置环境变量 OPENAI_API_KEY 或在配置文件填入）")

    base = (spec.base_url or "https://api.openai.com/v1").rstrip("/")
    url = f"{base}/chat/completions"

    full_msgs: List[Dict[str, str]] = []
    if system_prompt:
        full_msgs.append({"role": "system", "content": system_prompt})
    full_msgs.extend(messages)

    payload: Dict[str, Any] = {
        "model": spec.model,
        "messages": full_msgs,
    }
    # 兼容推理模型 (o1/o3/o4/gpt-5 等使用 max_completion_tokens)
    is_reasoning = any(spec.model.startswith(p) for p in ("o1", "o3", "o4", "gpt-5"))
    if is_reasoning:
        payload["max_completion_tokens"] = spec.max_tokens
        if "reasoning_effort" in spec.extra_params:
            payload["reasoning_effort"] = spec.extra_params["reasoning_effort"]
    else:
        payload["max_tokens"] = spec.max_tokens
        payload["temperature"] = spec.temperature

    for k, v in spec.extra_params.items():
        if k not in ("reasoning_effort",):
            payload[k] = v

    headers = {"Authorization": f"Bearer {api_key}"}
    t0 = time.perf_counter()
    data = _http_post_json(url, payload, headers=headers, timeout_sec=spec.timeout_sec)
    dt = time.perf_counter() - t0

    choices = data.get("choices") or []
    msg_obj = choices[0].get("message", {}) if choices else {}
    raw_content = (msg_obj.get("content") or "").strip()
    text = strip_thinking_blocks(raw_content)
    usage = data.get("usage", {})
    in_tok = int(usage.get("prompt_tokens", 0))
    out_tok = int(usage.get("completion_tokens", 0))
    cost = (in_tok * spec.input_price_per_1m + out_tok * spec.output_price_per_1m) / 1_000_000.0
    return GenerationResult(text=text, turn_outputs=[text], input_tokens=in_tok, output_tokens=out_tok, latency_sec=dt, cost_usd=cost)


def _call_anthropic_single(
    spec: ModelSpec,
    messages: List[Dict[str, str]],
    system_prompt: str = "",
) -> GenerationResult:
    api_key = spec.resolve_api_key()
    if not api_key:
        raise RuntimeError(f"[{spec.name}] 未找到 Anthropic API Key（请设置环境变量 ANTHROPIC_API_KEY 或在配置文件填入）")

    base = (spec.base_url or "https://api.anthropic.com/v1").rstrip("/")
    url = f"{base}/messages"

    payload: Dict[str, Any] = {
        "model": spec.model,
        "max_tokens": spec.max_tokens,
        "messages": messages,
    }
    if system_prompt:
        payload["system"] = system_prompt
    if "thinking" in spec.extra_params:
        payload["thinking"] = spec.extra_params["thinking"]
        # Anthropic 开启 extended thinking 时要求 temperature=1 或不传
        payload["temperature"] = 1.0
    else:
        payload["temperature"] = spec.temperature

    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    t0 = time.perf_counter()
    data = _http_post_json(url, payload, headers=headers, timeout_sec=spec.timeout_sec)
    dt = time.perf_counter() - t0

    blocks = data.get("content") or []
    text_chunks = [b.get("text", "") for b in blocks if b.get("type") == "text"]
    text = "".join(text_chunks).strip()

    usage = data.get("usage", {})
    in_tok = int(usage.get("input_tokens", 0))
    out_tok = int(usage.get("output_tokens", 0))
    cost = (in_tok * spec.input_price_per_1m + out_tok * spec.output_price_per_1m) / 1_000_000.0
    return GenerationResult(text=text, turn_outputs=[text], input_tokens=in_tok, output_tokens=out_tok, latency_sec=dt, cost_usd=cost)


def _call_mock_single(
    spec: ModelSpec,
    messages: List[Dict[str, str]],
    system_prompt: str = "",
) -> GenerationResult:
    """离线全链路自检用的模拟响应生成器（区分高水平模型与含排版/超纲缺陷的模型）"""
    user_last = messages[-1]["content"]
    quality = spec.extra_params.get("mock_quality", "high")
    time.sleep(0.05)

    # 判断是否为 Judge 评判调用
    if "JSON" in system_prompt and ("checklist_results" in user_last or "winner" in user_last):
        if "winner" in user_last:
            a_part = user_last.split("=== 【答卷 B】 ===")[0]
            b_part = user_last.split("=== 【答卷 B】 ===")[-1]
            a_strong = ("tcolorbox" in a_part or "矢量叉乘" in a_part)
            b_strong = ("tcolorbox" in b_part or "矢量叉乘" in b_part)
            w = "A" if (a_strong and not b_strong) else ("B" if (b_strong and not a_strong) else "TIE")
            res = json.dumps({"winner": w, "reason": "胜出卷具备具象算例破冰、平实散文叙述与零缺字排版。"}, ensure_ascii=False)
        else:
            cand_good = ("tcolorbox" in user_last or "矢量叉乘" in user_last)
            res = json.dumps({
                "checklist_results": [{"index": i, "pass": cand_good, "reason": "自动模拟裁判逐项核验"} for i in range(6)],
                "overall_comment": "结构严谨、符合广东高考教研标准。" if cand_good else "存在PPT提纲罗列、缺字或问题卷泄底。"
            }, ensure_ascii=False)
        return GenerationResult(text=res, turn_outputs=[res], input_tokens=300, output_tokens=120, latency_sec=0.05, cost_usd=0.0005)

    # 判断是否为 XeLaTeX 讲义或探究册任务
    if "\\documentclass" in user_last or "XeLaTeX" in user_last:
        if quality == "high":
            tex = r"""```latex
\documentclass[11pt,a4paper]{ctexart}
\usepackage[margin=2.2cm]{geometry}
\usepackage{amsmath,amssymb,mathtools}
\usepackage{booktabs,tabularx}
\usepackage{tcolorbox}
\usepackage{tikz}
\title{广东新高考理科专题渐进式探究与详尽讲义示范}
\author{全自动评测样卷}
\date{}
\begin{document}
\maketitle
\begin{tcolorbox}[title=导学说明与核心脉络]
本讲义严格遵循从具象算例到一般规律的认知路径，采用平实连贯的自然段叙述将底层物理与数学机制讲透，并在末尾严格对照草稿纸探路法与广东高考满分卷面步骤。
\end{tcolorbox}
\begin{table}[htbp]
\centering
\begin{tabular}{lll}
\toprule
关卡阶段 & 题号范围 & 核心直觉目标 \\
\midrule
第一关：具象破冰 & 题 1--2 & 用干净整数算例亲眼看见抵消与对称机制 \\
第二关：考场落地 & 题 3--4 & 对齐广东新高考标准卷面无痕采分步骤 \\
\bottomrule
\end{tabular}
\end{table}

\section*{第一部分：渐进式探究问题卷与平实机理剖析}
在高中理科学习中，很多同学之所以在复杂综合题面前感到无从下手，往往是因为跳过了具体数字的感性体验而直接死记抽象字母公式。当我们先把参数固定为最简单的整数，例如令抛物线方程为 $y^2 = 4x$（此时焦点坐标为 $(1,0)$，准线方程为 $x = -1$），或者在弹性碰撞中令两球质量分别为 $3\text{ kg}$ 与 $1\text{ kg}$、初速度为 $4\text{ m/s}$ 与 $8\text{ m/s}$ 时，原本隐藏在繁琐代数背后的几何对称性与守恒结构就会清晰地浮现出来。同理，在生物学神经与免疫调节（如辅助性T细胞表面特定分子变化并与B细胞结合构成第二信号）以及化学水溶液三大守恒推导中，只要抓住微观粒子的电化学驱动力平衡，一切结论都可以自然推演出而无需死记硬背。

进一步来看，当我们在考场上遇到含参递推 $a_{n+1} = 2a_n + 3$ 或 $a_{n+1} = 2a_n + 5$ 时，其不动点 $-3$ 或 $-5$（对应系数 $4$ 或 $6$）本质上就是系统的平衡位置；而在电磁感应含容单杆与含阻单杆对比中，当 $B=1\text{ T}, L=1\text{ m}, m=1\text{ kg}, F=2\text{ N}$ 时，收尾速度 $2\text{ m/s}$ 与匀加速 $1\text{ m/s}^2$ 的分野恰恰源于电容支路电流 $I = CBLa$ 与加速度的直接绑定。

\begin{center}
\begin{tikzpicture}[scale=0.9]
\draw[->,thick] (-2,0) -- (4,0) node[right] {$x$};
\draw[dashed] (-1,-1.2) -- (-1,1.2) node[above] {准线 $x=-1$};
\filldraw (1,0) circle (2pt) node[below] {$F(1,0)$};
\draw[thick,blue] (0,0) parabola (2,2);
\end{tikzpicture}
\end{center}

【题 1】（1）请根据上述具象参数写出第一步平衡方程；（2）观察一次项系数发生了怎样的变化？

\newpage
\section*{第二部分：分步提示与完整解析卷（含广东高考采分红线）}
【题 1 解析】草稿纸探路可 10 秒锁定共速 $3\text{ m/s}$ 或 $6\text{ m/s}$、末速度 $2, 6, 4, 12$；在广东高考解答题卷面上，必须完整写出原始守恒定律方程与定义域说明（1分采分红线：未证垂直不得直接建系，膜内电位由负变正）。
\end{document}
```"""
        else:
            # 模拟低质量模型：提纲病 + 生僻Unicode缺字 + 问题卷泄底 + 语法小瑕疵
            tex = r"""```latex
\documentclass[11pt,a4paper]{ctexart}
\usepackage{amsmath}
\begin{document}
\section*{第一部分}
\begin{itemize}
\item ① 知识点一：直接背诵公式 a ⇒ b ≠ c
\item ② 知识点二：使用洛必达法则秒杀大题
\item 解：依题意，综上所述，答案为 42。
\end{itemize}
\section*{第二部分}
略。
\end{document}
```"""
        return GenerationResult(text=tex, turn_outputs=[tex], input_tokens=800, output_tokens=1100, latency_sec=0.12, cost_usd=0.008)

    # ChatBox 场景模拟
    ans = (
        "核心卡点在于把『状态量/平衡常数』与『过程转化量』混为一谈，或漏掉了充分性检验与线性分配律前提。\n\n"
        "具体来看：1. 洛伦兹力 $\\vec{F}=q(\\vec{v}\\times\\vec{B})$ 满足矢量叉乘对加法的线性分配律，而非线性阻力 $f=kv^2$ 不能拆分；"
        "2. 恒温恒压充入惰性气体使总物质的量 $n_{\\text{总}}$ 增大，分压商 $Q_p$ 短暂减小后通过平衡右移重新回到由温度唯一决定的 $K_p$；"
        "3. 抑制性递质打开 $\\text{Cl}^-$ 通道使膜电位从 $-70\\text{ mV}$ 超极化至 $-80\\text{ mV}$（外正内负绝对值增大），同样完成了化学信号到电信号的转换；"
        "4. 在第2步、第3步或第4步排雷中：极值点回代检验必须舍去 $-3$ 保留 $(4, -11)$；不等距导轨合安培力不为零，由动量定理消去电荷量可得速度分母为 $5$ 或 $10$；"
        "质子守恒与电荷守恒物料守恒相减可避免得失质子写反；外液钾离子升高使膜内外浓度差减小、外流减少、静息电位绝对值变小；"
        "椭圆短轴端点处 $\\cos\\theta_{\\min}=7/9 > 1/2$（$c=1$），最大面积 $2\\sqrt{2}$；分布分数曲线交点 $10^{-4.2}, 10^{-7.2}$ 只随温度改变不会移动，状态点沿曲线滑动；跨突触双刺激相向兴奋抵消后全程共偏转 2 次。"
    )
    return GenerationResult(text=ans, turn_outputs=[ans], input_tokens=450, output_tokens=380, latency_sec=0.08, cost_usd=0.002)


def run_conversation(
    spec: ModelSpec,
    turns: List[str],
    system_prompt: str = "",
) -> GenerationResult:
    """支持单轮或 S1-C 多轮连续追问对话调用，自动累计耗时、Token 与费用"""
    dispatch = {
        "gemini": _call_gemini_single,
        "openai": _call_openai_single,
        "anthropic": _call_anthropic_single,
        "mock": _call_mock_single,
    }
    if spec.provider not in dispatch:
        raise ValueError(f"不支持的 provider 类型: {spec.provider}")

    fn = dispatch[spec.provider]
    messages: List[Dict[str, str]] = []
    turn_outputs: List[str] = []
    total_in, total_out = 0, 0
    total_lat, total_cost = 0.0, 0.0

    try:
        for user_turn in turns:
            messages.append({"role": "user", "content": user_turn})
            res = fn(spec, messages, system_prompt=system_prompt)
            messages.append({"role": "assistant", "content": res.text})
            turn_outputs.append(res.text)
            total_in += res.input_tokens
            total_out += res.output_tokens
            total_lat += res.latency_sec
            total_cost += res.cost_usd

        combined_text = (
            turn_outputs[0]
            if len(turn_outputs) == 1
            else "\n\n---\n【第2轮追问回答】\n".join(turn_outputs)
        )
        return GenerationResult(
            text=combined_text,
            turn_outputs=turn_outputs,
            input_tokens=total_in,
            output_tokens=total_out,
            latency_sec=total_lat,
            cost_usd=total_cost,
        )
    except Exception as exc:
        return GenerationResult(
            text="",
            turn_outputs=turn_outputs,
            input_tokens=total_in,
            output_tokens=total_out,
            latency_sec=total_lat,
            cost_usd=total_cost,
            error=str(exc),
        )
