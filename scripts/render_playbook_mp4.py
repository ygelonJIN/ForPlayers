#!/usr/bin/env python3
"""将 basketball-playbook-v1 剧本 JSON 直接渲染为 1080×1920 30fps MP4 成片。

包含：
1. MiMo TTS 逐拍配音（默认固定中文男声 白桦）+ 方式二自适应定格对齐
2. Playwright 1:1 渲染 4B 工程风开场封面 + 2D 舞台 + 逐帧擦除轨迹 + 掩护脉冲波纹 + 58/92px 字幕
3. 合成起动/碰撞/传球音效并与配音混音输出 MP4
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

from playwright.sync_api import sync_playwright

MIMO_TTS_PATH = Path.home() / "Desktop" / "mimo_tts.py"
DEFAULT_VOICE = "白桦"
FPS = 30
WIDTH = 1080
HEIGHT = 1920


def probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def clean_tts_text(raw: str) -> str:
    return re.sub(r"[\[\]]", "", raw or "").strip()


def run_tts(text: str, out_path: Path, voice: str, style: str) -> float:
    if not text:
        return 0.0
    if not out_path.exists():
        cmd = [
            sys.executable,
            str(MIMO_TTS_PATH),
            text,
            "--voice",
            voice,
            "--style",
            style,
            "-o",
            str(out_path),
        ]
        subprocess.run(cmd, check=True)
    return probe_duration(out_path)


def write_wav_sfx(path: Path, kind: str, sr: int = 48000) -> None:
    """用标准库生成干净的短音效 WAV，零外部依赖。"""
    import struct

    if kind == "move":
        dur = 0.17
        n = int(sr * dur)
        samples = []
        for i in range(n):
            t = i / sr
            freq = 180.0 * ((340.0 / 180.0) ** (t / dur))
            env = math.sin(math.pi * t / dur) * 0.14
            samples.append(env * math.sin(2 * math.pi * freq * t))
    elif kind == "screen":
        dur = 0.22
        n = int(sr * dur)
        samples = []
        for i in range(n):
            t = i / sr
            freq = 135.0 * ((45.0 / 135.0) ** (t / dur))
            env = math.exp(-14.0 * t) * 0.55
            samples.append(env * math.sin(2 * math.pi * freq * t))
    elif kind == "boom":
        dur = 0.65
        n = int(sr * dur)
        samples = []
        for i in range(n):
            t = i / sr
            freq = 135.0 * ((32.0 / 135.0) ** min(1.0, t / 0.28))
            env = math.exp(-5.5 * t) * 0.85
            # 叠加一层低频泛音与瞬间冲击质感
            hit = math.exp(-45.0 * t) * 0.45 * math.sin(2 * math.pi * 240.0 * t)
            samples.append(max(-0.98, min(0.98, env * math.sin(2 * math.pi * freq * t) + hit)))
    elif kind == "spark":
        dur = 0.28
        n = int(sr * dur)
        samples = []
        for i in range(n):
            t = i / sr
            env = math.exp(-12.0 * t) * 0.42
            s = 0.55 * math.sin(2 * math.pi * 880.0 * t) + 0.45 * math.sin(2 * math.pi * 1320.0 * t)
            samples.append(env * s)
    elif kind == "whoosh":
        import random
        dur = 0.30
        n = int(sr * dur)
        samples = []
        rng = random.Random(42)
        lp = 0.0
        for i in range(n):
            t = i / sr
            env = math.sin(math.pi * t / dur) * 0.26
            lp = lp * 0.75 + (rng.uniform(-1.0, 1.0)) * 0.25
            samples.append(env * lp)
    elif kind == "chime":
        dur = 0.65
        n = int(sr * dur)
        samples = []
        for i in range(n):
            t = i / sr
            env = math.exp(-5.0 * t) * 0.28
            s = 0.6 * math.sin(2 * math.pi * 523.25 * t) + 0.4 * math.sin(2 * math.pi * 659.25 * t)
            samples.append(env * s)
    else:  # pass
        dur = 0.11
        n = int(sr * dur)
        samples = []
        for i in range(n):
            t = i / sr
            freq = 540.0 * ((260.0 / 540.0) ** (t / dur))
            env = math.exp(-22.0 * t) * 0.35
            samples.append(env * math.sin(2 * math.pi * freq * t))

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = b"".join(struct.pack("<h", max(-32767, min(32767, int(s * 32767)))) for s in samples)
        wf.writeframes(frames)


def write_bgm_wav(path: Path, dur: float, sr: int = 48000) -> None:
    """生成节奏感清晰的现代篮球解说 BGM（96 BPM 鼓点 + 温暖低音律动，不抢人声）。"""
    import random
    import struct

    n = int(sr * dur)
    beat_len = 60.0 / 96.0  # 0.625s per beat
    rng = random.Random(7)
    raw_bytes = bytearray(n * 2)
    bass_notes = [55.0, 55.0, 65.41, 49.0]  # A1, A1, C2, G1

    for i in range(n):
        t = i / sr
        bar_pos = (t / beat_len) % 4.0
        beat_pos = t % beat_len
        eighth_pos = t % (beat_len / 2.0)

        # Kick on 1 & 3
        kick = 0.0
        if bar_pos < 0.35 or (2.0 <= bar_pos < 2.35):
            kt = beat_pos
            if kt < 0.18:
                kf = 110.0 * ((42.0 / 110.0) ** (kt / 0.18))
                kick = math.exp(-16.0 * kt) * 0.36 * math.sin(2 * math.pi * kf * kt)

        # Snare/clap on 2 & 4
        snare = 0.0
        if (1.0 <= bar_pos < 1.25) or (3.0 <= bar_pos < 3.25):
            st = beat_pos
            if st < 0.14:
                snare = math.exp(-24.0 * st) * 0.14 * rng.uniform(-1.0, 1.0)

        # Crisp hi-hat on 8ths
        hat = 0.0
        if eighth_pos < 0.045:
            hat = math.exp(-65.0 * eighth_pos) * 0.06 * rng.uniform(-1.0, 1.0)

        # Warm sub-bass pulse per bar
        bar_idx = int(t / (beat_len * 4.0)) % len(bass_notes)
        bf = bass_notes[bar_idx]
        bass = 0.11 * math.sin(2 * math.pi * bf * t) * (0.65 + 0.35 * math.sin(2 * math.pi * t / beat_len))

        val = max(-0.95, min(0.95, (kick + snare + hat + bass) * 0.35))
        struct.pack_into("<h", raw_bytes, i * 2, int(val * 32767))

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(raw_bytes)


def build_render_html(playbook: dict, bg_3d_uri: str | None = None) -> str:
    """生成专用于 Playwright 逐帧截图的 1080×1920 渲染页面（含 ForPlayers 品牌露出与动感转场）。"""
    pb_json = json.dumps(playbook, ensure_ascii=False)
    intro_bg_css = (
        f"background-image:url('{bg_3d_uri}');background-size:cover;background-position:center;"
        if bg_3d_uri
        else "background:#0F172A;"
    )
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1080px; height: 1920px; overflow: hidden;
    background: #CBD5E1; color: #0F172A;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Lantinghei SC", "Microsoft YaHei", sans-serif;
  }}
  .canvas-1080 {{
    width: 1080px; height: 1920px; position: relative; overflow: hidden; background: #CBD5E1;
  }}
  .canvas-1080::before {{
    content: ""; position: absolute; inset: 0;
    background-image:
      radial-gradient(circle at 18% 22%, rgba(29,78,216,0.20) 0%, transparent 48%),
      radial-gradient(circle at 82% 76%, rgba(234,88,12,0.18) 0%, transparent 52%),
      linear-gradient(to right, rgba(15,23,42,0.20) 1px, transparent 1px),
      linear-gradient(to bottom, rgba(15,23,42,0.20) 1px, transparent 1px);
    background-size: 100% 100%, 100% 100%, 56px 56px, 56px 56px;
  }}

  /* 开场/转场/片尾全屏动感层（上方压暗凸显标题、单行不换行、ForPlayers 头像同款配色） */
  #intro-layer {{
    position: absolute; inset: 0; display: flex; align-items: flex-start; justify-content: center;
    padding: 310px 44px 0; z-index: 20; {intro_bg_css}
  }}
  #intro-layer::before {{
    content: ""; position: absolute; inset: 0;
    background: linear-gradient(180deg, rgba(15,23,42,0.92) 0%, rgba(15,23,42,0.74) 36%, rgba(15,23,42,0.14) 70%, rgba(15,23,42,0.45) 100%);
  }}
  .intro-plate {{
    width: 100%; padding: 16px 20px;
    background: transparent; border: none; box-shadow: none;
    display: flex; flex-direction: column; align-items: center; text-align: center; gap: 22px;
    position: relative; z-index: 2;
  }}
  .intro-eyebrow {{
    font-size: 74px; font-weight: 900; letter-spacing: -2px; white-space: nowrap;
    color: #FFFFFF; background: transparent; border: none;
    text-shadow: 0 10px 28px rgba(0,0,0,0.65);
  }}
  .intro-eyebrow span {{ color: #EA580C; }}
  .intro-hook {{
    font-size: 50px; font-weight: 800; color: #E2E8F0; letter-spacing: 2px; white-space: nowrap;
    text-shadow: 0 6px 18px rgba(0,0,0,0.6);
  }}
  .intro-big {{
    font-size: 148px; font-weight: 900; line-height: 1.06; letter-spacing: -2px; white-space: nowrap;
    -webkit-text-stroke: 5px #0F172A; paint-order: stroke fill;
    text-shadow: 0 10px 0 #0F172A, 0 24px 52px rgba(0,0,0,0.65);
    position: relative; display: inline-block; overflow: hidden; padding: 0 12px;
  }}
  .intro-sweep {{
    position: absolute; top: 0; bottom: 0; width: 140px;
    background: linear-gradient(90deg, transparent, rgba(255,255,255,0.65), transparent);
    transform: skewX(-22deg); pointer-events: none; left: -200px;
  }}
  .intro-big .c1 {{ color: #FFFFFF; }}
  .intro-big .c2 {{ color: #EA580C; }}
  .intro-bar {{ height: 12px; border-radius: 999px; background: linear-gradient(90deg, #EA580C, #FACC15); box-shadow: 0 4px 14px rgba(0,0,0,0.35); }}
  .intro-tag {{
    font-size: 46px; font-weight: 800; color: #E2E8F0; letter-spacing: 2px; white-space: nowrap;
    text-shadow: 0 6px 18px rgba(0,0,0,0.6);
  }}
  .brand-mark {{
    position: absolute; top: 26px; right: 32px; z-index: 4;
    font-size: 30px; font-weight: 900; letter-spacing: 1px;
    color: #0F172A; -webkit-text-stroke: 2px #FFFFFF; paint-order: stroke fill;
  }}
  .brand-mark span {{ color: #EA580C; }}

  /* 正片层（去掉副标题与进度条，舞台放大至 265-1300px） */
  #main-layer {{ position: absolute; inset: 0; display: none; }}
  .v4-top {{
    position: absolute; top: 76px; left: 40px; right: 40px; height: 170px;
    display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center;
  }}
  .v4-eyebrow {{
    font-size: 28px; font-weight: 800; letter-spacing: 3px; padding: 5px 22px;
    border-radius: 8px; background: #0F172A; color: #FFFFFF; margin-bottom: 10px;
  }}
  .v4-title {{
    font-size: 92px; font-weight: 900; line-height: 1.05; white-space: nowrap;
    -webkit-text-stroke: 3.5px #FFFFFF; paint-order: stroke fill;
    text-shadow: 0 6px 0 rgba(15,23,42,0.20), 0 14px 28px rgba(15,23,42,0.12);
  }}
  .v4-title .t-main {{ color: #0F172A; }}
  .v4-title .t-acc {{ color: #EA580C; }}

  .stage {{
    position: absolute; top: 265px; left: 32px; right: 32px; height: 1035px;
    background: linear-gradient(180deg, #FFFFFF 0%, #F1F5F9 100%);
    border-radius: 20px; border: 3px solid #94A3B8;
    box-shadow: 0 26px 56px rgba(15,23,42,0.20); overflow: hidden;
  }}
  .stage::before {{
    content: ""; position: absolute; inset: 0;
    background-image:
      linear-gradient(to right, rgba(15,23,42,0.12) 1px, transparent 1px),
      linear-gradient(to bottom, rgba(15,23,42,0.12) 1px, transparent 1px);
    background-size: 32px 32px;
  }}
  .stage::after {{
    content: ""; position: absolute; inset: 10px; border-radius: 12px;
    border: 2px solid rgba(15,23,42,0.12);
  }}
  .stage-badge {{
    position: absolute; top: 26px; left: 28px; font-size: 26px; font-weight: 800;
    padding: 8px 18px; border-radius: 8px; background: rgba(255,255,255,0.95);
    color: #0F172A; border: 2px solid #94A3B8; z-index: 3;
  }}
  .subtitle-zone {{
    position: absolute; top: 1330px; left: 72px; right: 72px; height: 220px;
    padding-top: 10px; display: flex; flex-direction: column;
    align-items: center; justify-content: center; text-align: center;
  }}
  .sub-line {{
    font-size: 58px; font-weight: 900; line-height: 1.25; color: #0F172A;
    -webkit-text-stroke: 3px #FFFFFF; paint-order: stroke fill;
    text-shadow: 0 6px 14px rgba(15,23,42,0.14);
  }}
  .sub-kw {{ font-size: 92px; color: #EA580C; display: inline-block; margin: 0 4px; }}
</style>
</head>
<body>
<div class="canvas-1080">
  <div id="intro-layer">
    <div class="intro-plate" id="intro-plate">
      <div class="intro-eyebrow">篮球战术拆解</div>
      <div class="intro-hook" id="intro-hook"></div>
      <div class="intro-big"><span class="c1" id="intro-t1"></span><span class="c2" id="intro-t2"></span><div class="intro-sweep" id="intro-sweep"></div></div>
      <div class="intro-bar" id="intro-bar"></div>
      <div class="intro-tag">2D 拆解 → 3D 细节</div>
    </div>
  </div>
  <div id="main-layer">
    <div class="v4-top">
      <div class="v4-eyebrow" id="v-eyebrow"></div>
      <div class="v4-title" id="v-title"><span class="t-main" id="v-t1"></span><span class="t-acc" id="v-t2"></span></div>
    </div>
    <div class="stage">
      <div class="stage-badge" id="v-badge"></div>
      <div class="brand-mark">For<span>Players</span></div>
      <svg id="court-svg" viewBox="0 -72 1016 1035" preserveAspectRatio="xMidYMid meet" style="position:absolute;inset:0;width:100%;height:100%;"></svg>
    </div>
    <div class="subtitle-zone" id="v-subtitle"></div>
  </div>
</div>

<script>
const PB = {pb_json};
const ALL_IDS = ["O1","O2","O3","O4","O5","D1","D2","D3","D4","D5"];

function clamp01(v) {{ return Math.max(0, Math.min(1, v)); }}
function easeOutCubic(t) {{ return 1 - Math.pow(1 - clamp01(t), 3); }}
function easeInOutQuad(t) {{ t = clamp01(t); return t < 0.5 ? 2*t*t : 1 - Math.pow(-2*t+2, 2)/2; }}

function interpPlayer(p, t) {{
  if (p.pathType === "none" || t <= 0) return {{ x: p.x, y: p.y }};
  if (t >= 1) return {{ x: p.endX, y: p.endY }};
  if (p.pathType === "line") return {{ x: p.x + (p.endX - p.x) * t, y: p.y + (p.endY - p.y) * t }};
  if (p.pathType === "curve") {{
    const u = 1 - t;
    return {{ x: u*u*p.x + 2*u*t*p.cx + t*t*p.endX, y: u*u*p.y + 2*u*t*p.cy + t*t*p.endY }};
  }}
  if (p.pathType === "polyline") {{
    if (t < 0.5) {{ const k = t * 2; return {{ x: p.x + (p.viaX - p.x) * k, y: p.y + (p.viaY - p.y) * k }}; }}
    const k = (t - 0.5) * 2;
    return {{ x: p.viaX + (p.endX - p.viaX) * k, y: p.viaY + (p.endY - p.viaY) * k }};
  }}
  return {{ x: p.x, y: p.y }};
}}

function formatSubtitleHTML(raw) {{
  if (!raw) return "";
  const esc = raw.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
  return `<div class="sub-line">${{esc.replace(/\\[([^\\]]+)\\]/g, '<span class="sub-kw">$1</span>')}}</div>`;
}}

window.renderCard = function(t, eyebrow, hook, t1, t2, tag) {{
  document.getElementById("intro-layer").style.display = "flex";
  document.getElementById("main-layer").style.display = "none";
  const eb = document.querySelector(".intro-eyebrow");
  if (!eyebrow) {{
    eb.style.display = "none";
    eb.textContent = "";
  }} else {{
    eb.style.display = "block";
    if (eyebrow === "ForPlayers") {{
      eb.innerHTML = 'For<span>Players</span>';
    }} else {{
      eb.textContent = eyebrow;
    }}
  }}
  document.getElementById("intro-hook").textContent = hook || "";
  document.getElementById("intro-hook").style.display = hook ? "block" : "none";
  document.getElementById("intro-t1").textContent = t1 || "";
  document.getElementById("intro-t2").textContent = t2 || "";
  document.querySelector(".intro-tag").textContent = tag || "";
  document.querySelector(".intro-tag").style.display = tag ? "block" : "none";
  const kPlate = easeOutCubic(t / 0.24);
  document.getElementById("intro-plate").style.opacity = kPlate;
  // 大字重击回弹 + 光带扫过特效
  let slamScale = 1.0;
  if (t < 0.22) {{
    slamScale = 1.28 - 0.30 * easeOutCubic(t / 0.22);
  }} else if (t < 0.34) {{
    slamScale = 0.98 + 0.02 * ((t - 0.22) / 0.12);
  }}
  document.getElementById("intro-plate").style.transform = `scale(${{slamScale.toFixed(4)}})`;
  const sweep = document.getElementById("intro-sweep");
  if (sweep) {{
    if (t >= 0.16 && t <= 0.56) {{
      const sk = (t - 0.16) / 0.40;
      sweep.style.left = `${{-180 + sk * 1200}}px`;
      sweep.style.opacity = 1;
    }} else {{
      sweep.style.opacity = 0;
    }}
  }}
  const kBar = easeOutCubic((t - 0.18) / 0.32);
  document.getElementById("intro-bar").style.width = `${{420 * kBar}}px`;
}};

window.renderIntro = function(t) {{
  window.renderCard(t, "ForPlayers", PB.meta.introHook || "今天我们讲", PB.meta.titlePart1 || "", PB.meta.titlePart2 || "", "2D 拆解 · 3D 实景视角");
}};

window.renderOutro = function(t) {{
  window.renderCard(t, "", "", "For", "Players", "球场见");
}};

window.renderBeat = function(beatIdx, beatElapsed) {{
  document.getElementById("intro-layer").style.display = "none";
  document.getElementById("main-layer").style.display = "block";
  const b = PB.beats[beatIdx];
  document.getElementById("v-eyebrow").textContent = PB.meta.eyebrow;
  document.getElementById("v-t1").textContent = PB.meta.titlePart1;
  document.getElementById("v-t2").textContent = PB.meta.titlePart2;
  document.getElementById("v-badge").textContent = `2D 上帝视角 · 第 ${{beatIdx + 1}} 拍`;
  document.getElementById("v-subtitle").innerHTML = formatSubtitleHTML(b.subtitle);

  const isPaused = beatElapsed >= b.moveDur;
  const rawT = isPaused ? 1 : clamp01(beatElapsed / b.moveDur);
  const moveT = easeInOutQuad(rawT);
  const showPaths = !isPaused && moveT < 1;

  const svg = document.getElementById("court-svg");
  let out = `
    <defs>
      <marker id="arr-off" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#EA580C" /></marker>
      <marker id="arr-def" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#1D4ED8" /></marker>
      <marker id="arr-pass" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#0F172A" /></marker>
      <filter id="pshadow" x="-30%" y="-30%" width="160%" height="160%"><feDropShadow dx="0" dy="8" stdDeviation="6" flood-color="#0f172a" flood-opacity="0.22" /></filter>
    </defs>
    <path d="M 118 -20 L 118 270 A 390 390 0 0 0 898 270 L 898 -20 Z" fill="rgba(226,232,240,0.48)" />
    <rect x="368" y="-20" width="280" height="378" fill="rgba(29,78,216,0.13)" stroke="rgba(15,23,42,0.34)" stroke-width="4" />
    <rect x="48" y="-20" width="920" height="930" rx="10" fill="none" stroke="rgba(15,23,42,0.34)" stroke-width="5" />
    <circle cx="508" cy="358" r="105" fill="none" stroke="rgba(15,23,42,0.34)" stroke-width="4" />
    <path d="M 118 -20 L 118 270 A 390 390 0 0 0 898 270 L 898 -20" fill="none" stroke="rgba(15,23,42,0.34)" stroke-width="5" />
    <path d="M 448 118 A 60 60 0 0 0 568 118" fill="none" stroke="rgba(15,23,42,0.34)" stroke-width="4" />
    <line x1="448" y1="92" x2="568" y2="92" stroke="rgba(15,23,42,0.34)" stroke-width="7" stroke-linecap="round" />
    <circle cx="508" cy="118" r="18" fill="none" stroke="#EA580C" stroke-width="5" />
    <path d="M 408 910 A 100 100 0 0 1 608 910" fill="none" stroke="rgba(15,23,42,0.34)" stroke-width="4" />
  `;

  if (Array.isArray(b.zones)) {{
    b.zones.forEach((z, idx) => {{
      const zCol = z.color === "orange" ? "#EA580C" : "#1D4ED8";
      const zid = `zg-${{idx}}`;
      out += `<defs><radialGradient id="${{zid}}"><stop offset="0%" stop-color="${{zCol}}" stop-opacity="0.22"/><stop offset="65%" stop-color="${{zCol}}" stop-opacity="0.08"/><stop offset="100%" stop-color="${{zCol}}" stop-opacity="0"/></radialGradient></defs>`;
      out += `<circle cx="${{z.x}}" cy="${{z.y}}" r="${{(z.r || 90) * 1.4}}" fill="url(#${{zid}})" />`;
    }});
  }}

  if (Array.isArray(b.spotlight) && b.spotlight.length > 0) {{
    b.spotlight.forEach((sid, idx) => {{
      const sp = b.players[sid];
      if (!sp || !sp.active) return;
      const pos = interpPlayer(sp, moveT);
      const col = sid.startsWith("O") ? "#EA580C" : "#1D4ED8";
      const gid = `sg-${{idx}}`;
      out += `<defs><radialGradient id="${{gid}}"><stop offset="0%" stop-color="${{col}}" stop-opacity="0.24"/><stop offset="55%" stop-color="${{col}}" stop-opacity="0.08"/><stop offset="100%" stop-color="${{col}}" stop-opacity="0"/></radialGradient></defs>`;
      out += `<circle cx="${{pos.x}}" cy="${{pos.y}}" r="115" fill="url(#${{gid}})" />`;
    }});
  }}

  ALL_IDS.forEach((id) => {{
    const p = b.players[id];
    if (!p || !p.active) return;
    const isOff = id.startsWith("O");
    const col = isOff ? "#EA580C" : "#1D4ED8";
    const mk = p.isScreen ? "" : (isOff ? "url(#arr-off)" : "url(#arr-def)");
    if (showPaths && p.isScreen) {{
      const ang = (p.screenAngle !== undefined ? p.screenAngle : 45) * Math.PI / 180;
      const dx = Math.cos(ang) * 44, dy = Math.sin(ang) * 44;
      out += `<line x1="${{p.endX - dx}}" y1="${{p.endY - dy}}" x2="${{p.endX + dx}}" y2="${{p.endY + dy}}" stroke="${{col}}" stroke-width="11" stroke-linecap="round" />`;
    }}
    if (p.isScreen && moveT >= 0.88) {{
      const hitAge = beatElapsed - b.moveDur * 0.88;
      if (hitAge >= 0 && hitAge <= 0.55) {{
        const k = hitAge / 0.55;
        const op = (1 - k).toFixed(2);
        const ang = (p.screenAngle !== undefined ? p.screenAngle : 45) * Math.PI / 180;
        const dx = Math.cos(ang) * 48, dy = Math.sin(ang) * 48;
        out += `<circle cx="${{p.endX}}" cy="${{p.endY}}" r="${{36 + k*58}}" fill="none" stroke="#FACC15" stroke-width="6" opacity="${{op}}" />`;
        out += `<circle cx="${{p.endX}}" cy="${{p.endY}}" r="${{36 + k*34}}" fill="none" stroke="#EA580C" stroke-width="4" opacity="${{op}}" />`;
        out += `<line x1="${{p.endX - dx}}" y1="${{p.endY - dy}}" x2="${{p.endX + dx}}" y2="${{p.endY + dy}}" stroke="#FACC15" stroke-width="14" stroke-linecap="round" opacity="${{op}}" />`;
      }}
    }}
    if (p.pathType === "none" || !showPaths) return;
    const mkAttr = mk ? `marker-end="${{mk}}"` : "";
    if (p.pathType === "line") {{
      const cur = interpPlayer(p, moveT);
      out += `<line x1="${{cur.x}}" y1="${{cur.y}}" x2="${{p.endX}}" y2="${{p.endY}}" stroke="${{col}}" stroke-width="7" stroke-linecap="round" ${{mkAttr}} />`;
    }} else if (p.pathType === "curve") {{
      const q1x = p.cx + (p.endX - p.cx) * moveT;
      const q1y = p.cy + (p.endY - p.cy) * moveT;
      const cur = interpPlayer(p, moveT);
      out += `<path d="M ${{cur.x}} ${{cur.y}} Q ${{q1x}} ${{q1y}} ${{p.endX}} ${{p.endY}}" fill="none" stroke="${{col}}" stroke-width="7" stroke-linecap="round" ${{mkAttr}} />`;
    }} else if (p.pathType === "polyline") {{
      const cur = interpPlayer(p, moveT);
      if (moveT < 0.5) out += `<polyline points="${{cur.x}},${{cur.y}} ${{p.viaX}},${{p.viaY}} ${{p.endX}},${{p.endY}}" fill="none" stroke="${{col}}" stroke-width="7" stroke-linecap="round" stroke-linejoin="round" ${{mkAttr}} />`;
      else out += `<line x1="${{cur.x}}" y1="${{cur.y}}" x2="${{p.endX}}" y2="${{p.endY}}" stroke="${{col}}" stroke-width="7" stroke-linecap="round" ${{mkAttr}} />`;
    }}
  }});

  const holderP = b.players[b.ballHolder];
  const passP = b.passTo ? b.players[b.passTo] : null;
  let activeBallBadgeId = b.ballHolder;
  let flyingBallPos = null;
  if (b.passTo && holderP && passP) {{
    if (moveT < 0.35) activeBallBadgeId = b.ballHolder;
    else if (moveT < 0.92) {{
      activeBallBadgeId = null;
      const pt = (moveT - 0.35) / 0.57;
      const hp = interpPlayer(holderP, 0.35);
      const pp = interpPlayer(passP, 0.92);
      flyingBallPos = {{ x: hp.x + (pp.x - hp.x) * pt, y: hp.y + (pp.y - hp.y) * pt }};
    }} else activeBallBadgeId = b.passTo;
  }}

  if (!isPaused && moveT < 0.92 && holderP && holderP.active && passP && passP.active) {{
    const sp = flyingBallPos || interpPlayer(holderP, moveT);
    const pp = interpPlayer(passP, Math.max(moveT, 0.92));
    out += `<line x1="${{sp.x}}" y1="${{sp.y}}" x2="${{pp.x}}" y2="${{pp.y}}" stroke="#0F172A" stroke-width="5" stroke-dasharray="10 10" marker-end="url(#arr-pass)" />`;
  }}

  ALL_IDS.forEach((id) => {{
    const p = b.players[id];
    if (!p || !p.active) return;
    const pos = interpPlayer(p, moveT);
    const col = id.startsWith("O") ? "#EA580C" : "#1D4ED8";
    out += `
      <g filter="url(#pshadow)" transform="translate(${{pos.x}}, ${{pos.y}})">
        <circle r="36" fill="${{col}}" stroke="#FFFFFF" stroke-width="5" />
        <text y="13" text-anchor="middle" font-size="36" font-weight="900" fill="#FFFFFF">${{id.slice(1)}}</text>
        ${{activeBallBadgeId === id ? `
          <g transform="translate(30, -30)">
            <circle r="19" fill="#FFFFFF" stroke="#0F172A" stroke-width="3.5" />
            <circle r="13" fill="#F59E0B" stroke="#0F172A" stroke-width="2" />
            <path d="M -13 0 L 13 0 M 0 -13 L 0 13 M -9 -9 Q 0 0 -9 9 M 9 -9 Q 0 0 9 9" fill="none" stroke="#0F172A" stroke-width="2.2" />
          </g>
        ` : ""}}
      </g>
    `;
  }});

  if (flyingBallPos) {{
    out += `
      <g filter="url(#pshadow)" transform="translate(${{flyingBallPos.x}}, ${{flyingBallPos.y}})">
        <circle r="27" fill="#FFFFFF" stroke="#0F172A" stroke-width="4" />
        <circle r="21" fill="#F59E0B" stroke="#0F172A" stroke-width="2.5" />
        <path d="M -21 0 L 21 0 M 0 -21 L 0 21 M -14 -14 Q 0 0 -14 14 M 14 -14 Q 0 0 14 14" fill="none" stroke="#0F172A" stroke-width="2.8" />
      </g>
    `;
  }}

  if (Array.isArray(b.callouts)) {{
    b.callouts.forEach((c) => {{
      const bg = c.tone === "orange" ? "#EA580C" : (c.tone === "blue" ? "#1D4ED8" : "#FFFDF7");
      const fg = (c.tone === "orange" || c.tone === "blue") ? "#FFFFFF" : "#0F172A";
      const w = Math.max(120, c.text.length * 26 + 34);
      out += `<g filter="url(#pshadow)" transform="translate(${{c.x}}, ${{c.y}})"><rect x="${{-w/2}}" y="-20" width="${{w}}" height="40" rx="20" fill="${{bg}}" stroke="#0F172A" stroke-width="2.5" /><text y="8" text-anchor="middle" font-size="22" font-weight="800" fill="${{fg}}">${{c.text}}</text></g>`;
    }});
  }}
  svg.innerHTML = out;
}};
</script>
</body>
</html>"""


def main() -> int:
    parser = argparse.ArgumentParser(description="直接导出篮球战术 MP4 视频")
    parser.add_argument("playbook", help="剧本 JSON 路径")
    parser.add_argument("-o", "--out", help="输出 MP4 路径")
    parser.add_argument("--voice", default=DEFAULT_VOICE, help="MiMo TTS 音色（默认 白桦）")
    args = parser.parse_args()

    pb_path = Path(args.playbook).resolve()
    pb = json.loads(pb_path.read_text(encoding="utf-8"))
    out_mp4 = Path(args.out).resolve() if args.out else pb_path.parent / f"{pb['meta'].get('titlePart1','')}{pb['meta'].get('titlePart2','')}_成片.mp4"

    work_dir = pb_path.parent / "_render_cache"
    work_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = work_dir / "frames"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True)

    voice = args.voice or pb["meta"].get("voice", DEFAULT_VOICE)
    tts_style = "标准普通话，吐字清晰干脆，像专业篮球教练讲解战术。"

    # 1. 生成开场与每拍 TTS 配音，并按方式二计算每段真实时长
    intro_text = f"{pb['meta'].get('introHook', '今天我们讲')}，{pb['meta'].get('titlePart1', '')}{pb['meta'].get('titlePart2', '')}。"
    intro_mp3 = work_dir / "tts_intro.mp3"
    intro_audio_dur = run_tts(intro_text, intro_mp3, voice, tts_style)
    intro_dur = max(1.05, intro_audio_dur + 0.15)

    audio_events = [(0.0, intro_mp3)]
    beat_timings = []
    cur_t = intro_dur

    sfx_move = work_dir / "sfx_move.wav"
    sfx_screen = work_dir / "sfx_screen.wav"
    sfx_pass = work_dir / "sfx_pass.wav"
    sfx_boom = work_dir / "sfx_boom.wav"
    sfx_whoosh = work_dir / "sfx_whoosh.wav"
    sfx_spark = work_dir / "sfx_spark.wav"
    write_wav_sfx(sfx_move, "move")
    write_wav_sfx(sfx_screen, "screen")
    write_wav_sfx(sfx_pass, "pass")
    write_wav_sfx(sfx_boom, "boom")
    write_wav_sfx(sfx_whoosh, "whoosh")
    write_wav_sfx(sfx_spark, "spark")
    audio_events.append((0.0, sfx_boom))
    audio_events.append((0.12, sfx_spark))

    card_timings = []
    for idx, b in enumerate(pb["beats"]):
        cc = b.get("chapterCard")
        if cc:
            cc_txt = f"{cc.get('title', '')}，{cc.get('sub', '')}。".strip("，。")
            cc_mp3 = work_dir / f"tts_card_{idx+1}.mp3"
            cc_audio_dur = run_tts(cc_txt, cc_mp3, voice, tts_style) if cc_txt else 0.0
            cc_dur = max(1.05, cc_audio_dur + 0.15)
            card_timings.append({"start": cur_t, "dur": cc_dur, "card": cc})
            audio_events.append((cur_t, sfx_whoosh))
            if cc_audio_dur > 0:
                audio_events.append((cur_t, cc_mp3))
            cur_t += cc_dur

        sub_txt = clean_tts_text(b.get("subtitle", ""))
        b_mp3 = work_dir / f"tts_beat_{idx+1}.mp3"
        b_audio_dur = run_tts(sub_txt, b_mp3, voice, tts_style) if sub_txt else 0.0
        base_dur = float(b["moveDur"]) + float(b["pauseDur"])
        # 方式二：若配音更长，自动延展定格时长
        final_dur = max(base_dur, b_audio_dur + 0.25)
        beat_timings.append({"idx": idx, "start": cur_t, "dur": final_dur, "moveDur": float(b["moveDur"])})

        if b_audio_dur > 0:
            audio_events.append((cur_t, b_mp3))
        if any(p.get("active") and p.get("pathType") != "none" for p in b["players"].values()):
            audio_events.append((cur_t, sfx_move))
        if b.get("passTo"):
            audio_events.append((cur_t + float(b["moveDur"]) * 0.35, sfx_pass))
        if any(p.get("active") and p.get("isScreen") for p in b["players"].values()):
            audio_events.append((cur_t + float(b["moveDur"]) * 0.88, sfx_screen))

        cur_t += final_dur

    total_dur = cur_t
    total_frames = int(round(total_dur * FPS))
    print(f"总时长 {total_dur:.2f}s（{total_frames} 帧），音色={voice}，开始渲染帧...")

    # 2. Playwright 逐帧渲染
    bg_3d_cand = pb_path.parent / "_render_cache" / "frames_3d" / "frame_0060.jpg"
    bg_3d_uri = bg_3d_cand.as_uri() if bg_3d_cand.exists() else None
    html_path = work_dir / "render_stage.html"
    html_path.write_text(build_render_html(pb, bg_3d_uri=bg_3d_uri), encoding="utf-8")

    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome", headless=True)
        except Exception:
            browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=1)
        page.goto(html_path.as_uri())

        for f_idx in range(total_frames):
            t = f_idx / FPS
            if t < intro_dur:
                page.evaluate(f"window.renderIntro({t:.4f})")
            else:
                ct = next((x for x in card_timings if x["start"] <= t < x["start"] + x["dur"]), None)
                if ct:
                    c = ct["card"]
                    page.evaluate(
                        "([t, e, h, t1, t2, tag]) => window.renderCard(t, e, h, t1, t2, tag)",
                        [t - ct["start"], c.get("eyebrow", "战术变式"), "", c.get("title", ""), c.get("sub", ""), ""],
                    )
                else:
                    bt = next((x for x in beat_timings if x["start"] <= t < x["start"] + x["dur"]), beat_timings[-1])
                    page.evaluate(f"window.renderBeat({bt['idx']}, {t - bt['start']:.4f})")
            page.screenshot(path=str(frames_dir / f"frame_{f_idx:05d}.jpg"), type="jpeg", quality=92)
        browser.close()

    # 3. 混音所有 TTS + SFX + 律动 BGM 到一条音轨
    bgm_wav = work_dir / "bgm_track.wav"
    write_bgm_wav(bgm_wav, total_dur)
    audio_events.append((0.0, bgm_wav))

    mix_wav = work_dir / "master_audio.wav"
    ff_inputs = ["-f", "lavfi", "-t", f"{total_dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
    filter_parts = []
    mix_labels = ["[0:a]"]
    for i, (ts, apath) in enumerate(audio_events, start=1):
        ff_inputs.extend(["-i", str(apath)])
        ms = int(round(ts * 1000))
        filter_parts.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms}[a{i}]")
        mix_labels.append(f"[a{i}]")

    filter_complex = ";".join(filter_parts) + f";{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0[aout]"
    subprocess.run(
        ["ffmpeg", "-y", *ff_inputs, "-filter_complex", filter_complex, "-map", "[aout]", "-c:a", "pcm_s16le", str(mix_wav)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    # 4. 合成最终 1080×1920 30fps MP4
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-framerate",
            str(FPS),
            "-i",
            str(frames_dir / "frame_%05d.jpg"),
            "-i",
            str(mix_wav),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "18",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            str(out_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    print(f"OK 成片已导出: {out_mp4}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
