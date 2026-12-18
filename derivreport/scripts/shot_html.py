"""把本地 HTML 截成长图（开发用）：python scripts/shot_html.py <html> <out.png> [width]。"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> int:
    if len(sys.argv) < 3:
        print("用法: shot_html.py <input.html> <output.png> [width=960]")
        return 2
    src = Path(sys.argv[1]).resolve()
    out = Path(sys.argv[2]).resolve()
    width = int(sys.argv[3]) if len(sys.argv) > 3 else 960
    scale = float(sys.argv[4]) if len(sys.argv) > 4 else 1.5
    if not src.exists():
        print(f"not found: {src}")
        return 1

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 1200}, device_scale_factor=scale)
        page.goto(src.as_uri())
        page.wait_for_timeout(500)
        page.screenshot(path=str(out), full_page=True)
        height = page.evaluate("document.body.scrollHeight")
        browser.close()

    print(f"OK {out} ({out.stat().st_size / 1024:.0f} KB, height={height}px)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
