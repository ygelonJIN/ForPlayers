#!/usr/bin/env python3
"""使用 Playwright 2x 超采样生成 ForPlayers 极简品牌头像、个人背景与封面（无白卡片、无圆角按钮）。"""
from __future__ import annotations

from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent


def render_png(html: str, width: int, height: int, out_path: Path) -> None:
    tmp = out_path.parent / f"_tmp_{out_path.stem}.html"
    tmp.write_text(html, encoding="utf-8")
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome", headless=True)
        except Exception:
            browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=2)
        page.goto(tmp.as_uri())
        page.screenshot(path=str(out_path))
        browser.close()
    tmp.unlink(missing_ok=True)
    print("OK", out_path)


def avatar_html() -> str:
    """头像：与个人背景完全同款 4B 深色工程网格 + 纯粹 ForPlayers（去掉多余篮球线条）。"""
    return """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
    *{margin:0;padding:0;box-sizing:border-box}
    body{width:1080px;height:1080px;background:#0F172A;display:flex;align-items:center;justify-content:center;
    font-family:-apple-system,BlinkMacSystemFont,"SF Pro Display","PingFang SC",sans-serif;position:relative;overflow:hidden}
    .grid{position:absolute;inset:0;background-image:
      radial-gradient(circle at 22% 25%,rgba(234,88,12,0.28),transparent 54%),
      radial-gradient(circle at 78% 76%,rgba(29,78,216,0.32),transparent 54%),
      linear-gradient(to right,rgba(255,255,255,0.07) 1px,transparent 1px),
      linear-gradient(to bottom,rgba(255,255,255,0.07) 1px,transparent 1px);
      background-size:100% 100%,100% 100%,64px 64px,64px 64px;}
    .title{position:relative;z-index:2;font-size:184px;font-weight:900;letter-spacing:-5px;line-height:1;color:#FFFFFF;
      text-shadow:0 16px 40px rgba(0,0,0,0.55);}
    .title span{color:#EA580C;}
    </style></head><body><div class="grid"></div>
    <div class="title">For<span>Players</span></div>
    </body></html>"""


def banner_html() -> str:
    """个人主页背景：无白卡片，纯工程网格底 + 单纯字母 ForPlayers。"""
    return """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
    *{margin:0;padding:0;box-sizing:border-box}
    body{width:1920px;height:1080px;background:#0F172A;display:flex;align-items:center;justify-content:center;
    font-family:-apple-system,BlinkMacSystemFont,"SF Pro Display","PingFang SC",sans-serif;position:relative;overflow:hidden}
    .grid{position:absolute;inset:0;background-image:
      radial-gradient(circle at 22% 28%,rgba(234,88,12,0.24),transparent 52%),
      radial-gradient(circle at 78% 72%,rgba(29,78,216,0.28),transparent 52%),
      linear-gradient(to right,rgba(255,255,255,0.06) 1px,transparent 1px),
      linear-gradient(to bottom,rgba(255,255,255,0.06) 1px,transparent 1px);
      background-size:100% 100%,100% 100%,64px 64px,64px 64px;}
    .content{position:relative;z-index:2;display:flex;flex-direction:column;align-items:center;text-align:center;gap:24px;}
    .title{font-size:184px;font-weight:900;letter-spacing:-4px;line-height:1;color:#FFFFFF;
      text-shadow:0 16px 40px rgba(0,0,0,0.45);}
    .title span{color:#EA580C;}
    .desc{font-size:44px;font-weight:700;color:#CBD5E1;letter-spacing:4px;}
    </style></head><body><div class="grid"></div>
    <div class="content">
      <div class="title">For<span>Players</span></div>
      <div class="desc">2D 逐拍拆解 · 3D 实景视角</div>
    </div></body></html>"""


def cover_html(t1: str, t2: str, bg_3d_uri: str | None) -> str:
    """9:16 竖屏封面：上方压暗渐变凸显标题、标题单行不换行、ForPlayers 同款头像配色。"""
    bg_css = f"background-image:url('{bg_3d_uri}');background-size:cover;background-position:center;" if bg_3d_uri else "background:#0F172A;"
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
    *{{margin:0;padding:0;box-sizing:border-box}}
    body{{width:1080px;height:1920px;{bg_css}display:flex;flex-direction:column;align-items:center;justify-content:flex-start;
    padding:320px 44px 0;font-family:-apple-system,BlinkMacSystemFont,"SF Pro Display","PingFang SC",sans-serif;position:relative;overflow:hidden}}
    .scrim{{position:absolute;inset:0;background:linear-gradient(180deg,rgba(15,23,42,0.92) 0%,rgba(15,23,42,0.74) 36%,rgba(15,23,42,0.14) 70%,rgba(15,23,42,0.45) 100%);}}
    .top{{position:relative;z-index:2;display:flex;flex-direction:column;align-items:center;gap:26px;text-align:center;width:100%;}}
    .brand{{font-size:84px;font-weight:900;letter-spacing:-2px;color:#FFFFFF;white-space:nowrap;
      text-shadow:0 10px 28px rgba(0,0,0,0.65);}}
    .brand span{{color:#EA580C;}}
    .title{{font-size:152px;font-weight:900;line-height:1.06;color:#FFFFFF;white-space:nowrap;
      -webkit-text-stroke:5px #0F172A;paint-order:stroke fill;
      text-shadow:0 10px 0 #0F172A,0 24px 52px rgba(0,0,0,0.65);}}
    .title span{{color:#EA580C;}}
    .sub{{font-size:48px;font-weight:800;color:#E2E8F0;letter-spacing:2px;white-space:nowrap;
      text-shadow:0 6px 18px rgba(0,0,0,0.6);}}
    </style></head><body><div class="scrim"></div>
    <div class="top">
      <div class="brand">For<span>Players</span></div>
      <div class="title">{t1}<span>{t2}</span></div>
      <div class="sub">2D 拆解 · 3D 实景视角</div>
    </div></body></html>"""


if __name__ == "__main__":
    render_png(avatar_html(), 1080, 1080, ROOT / "ForPlayers_头像.png")
    render_png(banner_html(), 1920, 1080, ROOT / "ForPlayers_个人背景.png")
    bg_3d = ROOT / "产出" / "西班牙挡拆" / "_render_cache" / "frames_3d" / "frame_0060.jpg"
    bg_uri = bg_3d.as_uri() if bg_3d.exists() else None
    render_png(cover_html("西班牙", "挡拆", bg_uri), 1080, 1920, ROOT / "产出" / "西班牙挡拆" / "ForPlayers_西班牙挡拆_封面.png")
