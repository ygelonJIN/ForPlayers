#!/usr/bin/env python3
"""一键合成「先 2D 拆解 + 再 3D 实景复盘」完整版 1080×1920 30fps MP4。"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_playbook_mp4 as r2d

FPS = 30
WIDTH = 1080
HEIGHT = 1920
REPLAY_SPEED = 1.4  # 3D 实景连贯复盘倍速（紧凑看空间与掩护角度）


def main() -> int:
    parser = argparse.ArgumentParser(description="合成 2D+3D 完整版篮球战术 MP4")
    parser.add_argument("playbook", help="剧本 JSON 路径")
    parser.add_argument("-o", "--out", help="输出完整版 MP4 路径")
    args = parser.parse_args()

    pb_path = Path(args.playbook).resolve()
    pb = json.loads(pb_path.read_text(encoding="utf-8"))
    title = f"{pb['meta'].get('titlePart1','')}{pb['meta'].get('titlePart2','')}"
    out_mp4 = Path(args.out).resolve() if args.out else pb_path.parent / f"{title}_完整版.mp4"
    part2d_mp4 = pb_path.parent / f"{title}_成片.mp4"
    # 每次跑完整版时同步刷新 2D 成片（确保开场封面、ForPlayers 角标与新音效一致）
    print("渲染 2D 拆解段落（含新开场与 ForPlayers 标识）...", flush=True)
    subprocess.run([sys.executable, str(Path(__file__).parent / "render_playbook_mp4.py"), str(pb_path), "-o", str(part2d_mp4)], check=True)

    work_dir = pb_path.parent / "_render_cache"
    work_dir.mkdir(parents=True, exist_ok=True)
    voice = pb["meta"].get("voice", r2d.DEFAULT_VOICE)
    tts_style = "标准普通话，吐字清晰干脆，像专业篮球教练讲解战术。"

    # 1. 生成 3D 转场卡语音与时长
    card_mp3 = work_dir / "tts_3d_card.mp3"
    card_audio_dur = r2d.run_tts("接下来切到3D视角，再看一遍细节。", card_mp3, voice, tts_style)
    card_dur = max(1.2, card_audio_dur + 0.2)
    card_frames = int(round(card_dur * FPS))

    # 2. 计算 3D 紧凑连贯复盘时间轴（跳过每拍多余停顿，保留核心动停节奏）
    beat_timings_3d = []
    audio_events_3d = []
    sfx_move = work_dir / "sfx_move.wav"
    sfx_screen = work_dir / "sfx_screen.wav"
    sfx_pass = work_dir / "sfx_pass.wav"
    sfx_boom = work_dir / "sfx_boom.wav"
    sfx_whoosh = work_dir / "sfx_whoosh.wav"
    sfx_chime = work_dir / "sfx_chime.wav"
    sfx_spark = work_dir / "sfx_spark.wav"
    r2d.write_wav_sfx(sfx_move, "move")
    r2d.write_wav_sfx(sfx_screen, "screen")
    r2d.write_wav_sfx(sfx_pass, "pass")
    r2d.write_wav_sfx(sfx_boom, "boom")
    r2d.write_wav_sfx(sfx_whoosh, "whoosh")
    r2d.write_wav_sfx(sfx_chime, "chime")
    r2d.write_wav_sfx(sfx_spark, "spark")

    cur_t = 0.0
    for idx, b in enumerate(pb["beats"]):
        mv = round(float(b["moveDur"]) / REPLAY_SPEED, 3)
        ps = 0.45  # 3D 复盘每拍到位短停 0.45s
        dur = mv + ps
        beat_timings_3d.append({"idx": idx, "start": cur_t, "dur": dur, "moveDur": mv})
        if any(p.get("active") and p.get("pathType") != "none" for p in b["players"].values()):
            audio_events_3d.append((cur_t, sfx_move))
        if b.get("passTo"):
            audio_events_3d.append((cur_t + mv * 0.35, sfx_pass))
        if any(p.get("active") and p.get("isScreen") for p in b["players"].values()):
            audio_events_3d.append((cur_t + mv * 0.88, sfx_screen))
        cur_t += dur

    # 2b. 生成 3D 实景复盘空间总结配音（白桦）
    summary_txt = "从3D视角看，3号位和2号位的连续双掩护把防守完全拉扯开，内线顺下吸引协防，外线射手就会获得空位机会。"
    summary_mp3 = work_dir / "tts_3d_summary.mp3"
    summary_dur = r2d.run_tts(summary_txt, summary_mp3, voice, tts_style)
    audio_events_3d.insert(0, (0.15, summary_mp3))

    total_3d_dur = max(cur_t, summary_dur + 0.4)
    if total_3d_dur > cur_t:
        beat_timings_3d[-1]["dur"] += (total_3d_dur - cur_t)
    total_3d_frames = int(round(total_3d_dur * FPS))

    # 清理旧 3D 帧
    frames_3d_dir = work_dir / "frames_3d"
    if frames_3d_dir.exists():
        shutil.rmtree(frames_3d_dir)
    frames_3d_dir.mkdir(parents=True)

    timings_json = work_dir / "timings_3d_replay.json"
    timings_json.write_text(json.dumps({"total_stage_frames": total_3d_frames, "beats": beat_timings_3d}, indent=2), encoding="utf-8")

    # 3. Blender 渲染升级后的 4B 风格 3D 舞台
    print(f"启动 Blender 渲染 3D 复盘（{total_3d_dur:.2f}s，{total_3d_frames} 帧）...", flush=True)
    subprocess.run(
        [
            "blender", "-b", "-P", str(Path(__file__).parent / "render_3d_blender.py"),
            "--", "--playbook", str(pb_path), "--timings", str(timings_json), "--out", str(work_dir / "stage_3d.mp4"),
        ],
        check=True,
    )

    # 4. Playwright 渲染转场卡、3D 透明外框包装、以及 2.0s 全屏 ForPlayers 片尾
    card_dir = work_dir / "frames_3d_card"
    wrap_dir = work_dir / "frames_3d_replay_wrap"
    outro_dir = work_dir / "frames_outro"
    for d in (card_dir, wrap_dir, outro_dir):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)

    bg_4b_png = work_dir / "bg_4b.png"
    bg_3d_cand = frames_3d_dir / "frame_0060.jpg"
    bg_3d_uri = bg_3d_cand.as_uri() if bg_3d_cand.exists() else None
    html_path = work_dir / "render_stage_3d_full.html"
    html_path.write_text(r2d.build_render_html(pb, bg_3d_uri=bg_3d_uri), encoding="utf-8")

    outro_dur = 2.0
    outro_frames = int(round(outro_dur * FPS))

    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome", headless=True)
        except Exception:
            browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=1)
        page.goto(html_path.as_uri())

        # 纯 4B 底图
        page.evaluate("document.getElementById('intro-layer').style.display='none'; document.getElementById('main-layer').style.display='none';")
        page.screenshot(path=str(bg_4b_png))

        # 3D 转场卡帧
        for f_idx in range(card_frames):
            t = f_idx / FPS
            page.evaluate(
                "([t]) => window.renderCard(t, 'ForPlayers', '接下来切到', '3D', '实景复盘', '看清掩护角度与空间距离')",
                [t],
            )
            page.screenshot(path=str(card_dir / f"frame_{f_idx:05d}.jpg"), type="jpeg", quality=92)

        # 全屏 ForPlayers 片尾帧
        for f_idx in range(outro_frames):
            t = f_idx / FPS
            page.evaluate("([t]) => window.renderOutro(t)", [t])
            page.screenshot(path=str(outro_dir / f"frame_{f_idx:05d}.jpg"), type="jpeg", quality=92)

        # 3D 透明舞台外框
        page.add_style_tag(content="""
            body.transparent-main, body.transparent-main .canvas-1080 { background: transparent !important; }
            body.transparent-main .canvas-1080::before { display: none !important; }
            body.transparent-main .stage { background: transparent !important; box-shadow: none !important; }
            body.transparent-main .stage::before { display: none !important; }
        """)
        page.evaluate("document.body.classList.add('transparent-main'); document.getElementById('court-svg').style.display = 'none';")
        for f_idx in range(total_3d_frames):
            t = f_idx / FPS
            bt = next((x for x in beat_timings_3d if x["start"] <= t < x["start"] + x["dur"]), beat_timings_3d[-1])
            el = t - bt["start"]
            page.evaluate(f"window.renderBeat({bt['idx']}, {el:.4f}); document.getElementById('v-badge').textContent = '3D 实景复盘 · 第 {bt['idx']+1} 拍';")
            page.screenshot(path=str(wrap_dir / f"frame_{f_idx:05d}.png"), omit_background=True)
        browser.close()

    # 5. 合成转场卡 MP4、3D 复盘 MP4 与 ForPlayers 片尾 MP4
    part_card_mp4 = work_dir / "part_card.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-framerate", str(FPS), "-i", str(card_dir / "frame_%05d.jpg"),
            "-i", str(card_mp3), "-i", str(sfx_whoosh), "-i", str(sfx_boom),
            "-f", "lavfi", "-t", f"{card_dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
            "-filter_complex",
            "[1:a]aresample=48000,aformat=channel_layouts=stereo[a1];"
            "[2:a]aresample=48000,aformat=channel_layouts=stereo[a2];"
            "[3:a]aresample=48000,aformat=channel_layouts=stereo[a3];"
            "[4:a][a1][a2][a3]amix=inputs=4:duration=first:normalize=0[aout]",
            "-map", "0:v", "-map", "[aout]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-c:a", "aac", "-b:a", "192k", "-shortest", str(part_card_mp4),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    part_outro_mp4 = work_dir / "part_outro.mp4"
    bgm_outro_wav = work_dir / "bgm_outro.wav"
    r2d.write_bgm_wav(bgm_outro_wav, outro_dur)
    subprocess.run(
        [
            "ffmpeg", "-y", "-framerate", str(FPS), "-i", str(outro_dir / "frame_%05d.jpg"),
            "-i", str(sfx_boom), "-i", str(sfx_chime), "-i", str(bgm_outro_wav),
            "-f", "lavfi", "-t", f"{outro_dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
            "-filter_complex",
            "[1:a]aresample=48000,aformat=channel_layouts=stereo[a1];"
            "[2:a]aresample=48000,aformat=channel_layouts=stereo,adelay=180|180[a2];"
            "[3:a]aresample=48000,aformat=channel_layouts=stereo[a3];"
            "[4:a][a1][a2][a3]amix=inputs=4:duration=first:normalize=0[aout]",
            "-map", "0:v", "-map", "[aout]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-c:a", "aac", "-b:a", "192k", "-shortest", str(part_outro_mp4),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    bgm_3d_wav = work_dir / "bgm_3d.wav"
    r2d.write_bgm_wav(bgm_3d_wav, total_3d_dur)
    audio_events_3d.append((0.0, bgm_3d_wav))
    mix_3d_wav = work_dir / "master_3d_replay.wav"
    ff_inputs = ["-f", "lavfi", "-t", f"{total_3d_dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
    filter_parts = []
    mix_labels = ["[0:a]"]
    for i, (ts, apath) in enumerate(audio_events_3d, start=1):
        ff_inputs.extend(["-i", str(apath)])
        ms = int(round(ts * 1000))
        filter_parts.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms}[a{i}]")
        mix_labels.append(f"[a{i}]")
    filter_complex = ";".join(filter_parts) + f";{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0[aout]"
    subprocess.run(["ffmpeg", "-y", *ff_inputs, "-filter_complex", filter_complex, "-map", "[aout]", "-c:a", "pcm_s16le", str(mix_3d_wav)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    part_3d_mp4 = work_dir / "part_3d_replay.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-framerate", str(FPS), "-loop", "1", "-t", f"{total_3d_dur:.3f}", "-i", str(bg_4b_png),
            "-framerate", str(FPS), "-start_number", "0", "-i", str(frames_3d_dir / "frame_%04d.jpg"),
            "-framerate", str(FPS), "-i", str(wrap_dir / "frame_%05d.png"),
            "-i", str(mix_3d_wav),
            "-filter_complex", "[0:v][1:v]overlay=32:265:shortest=1[bg3d];[bg3d][2:v]overlay=0:0:shortest=1[vout]",
            "-map", "[vout]", "-map", "3:a", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-c:a", "aac", "-b:a", "192k", "-shortest", str(part_3d_mp4),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    # 6. 拼接 2D 成片 + 3D 转场卡 + 3D 复盘 + ForPlayers 片尾 -> 完整版 MP4
    concat_txt = work_dir / "concat_full.txt"
    concat_txt.write_text(f"file '{part2d_mp4}'\nfile '{part_card_mp4}'\nfile '{part_3d_mp4}'\nfile '{part_outro_mp4}'\n", encoding="utf-8")
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-c:a", "aac", "-b:a", "192k", str(out_mp4),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    print(f"OK 完整版（先2D后3D）已导出: {out_mp4}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
