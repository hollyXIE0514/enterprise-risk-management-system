"""编辑台端到端验证（P5）。

覆盖：加载 → 加锁 → 改正文 → 自动保存 → 守卫 → 违规拦截。
前置：uvicorn(8010) + worker 运行中；任务 TASK-EDIT-DEMO 已生成。
"""

from __future__ import annotations

import urllib.parse
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8010"
TASK = "TASK-EDIT-DEMO"
OUT = Path("docs/plan")


def unlock(owner: str) -> None:
    try:
        req = urllib.request.Request(
            f"{BASE}/api/tasks/{TASK}/lock?owner={urllib.parse.quote(owner)}", method="DELETE"
        )
        urllib.request.urlopen(req, timeout=5).read()
    except Exception:
        pass


def run() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for owner in ("alice", "张三", "李四"):
        unlock(owner)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
        ctx.add_init_script("localStorage.clear()")
        page = ctx.new_page()

        console_errors: list[str] = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)

        page.goto(f"{BASE}/editor/{TASK}", wait_until="networkidle")
        page.wait_for_selector(".doc .chapter", timeout=30_000)

        paras = page.locator(".para-wrap").count()
        chips = page.locator(".chip").count()
        tables = page.locator(".table-block").count()
        figs = page.locator(".fig").count()
        empty_chips = page.evaluate(
            "() => Array.from(document.querySelectorAll('.chip')).filter(e => e.textContent.trim() === '—').length"
        )
        print(f"[load] paragraphs={paras} chips={chips} empty_chips={empty_chips} tables={tables} figures={figs}")
        assert chips > 0 and empty_chips == 0, "chip 未带展示值（catalog 未生效）"
        page.screenshot(path=str(OUT / "p5-editor-load.png"), full_page=False)

        # 1) 加锁
        page.fill("input.name", "张三")
        page.get_by_role("button", name="申请编辑").click()
        page.wait_for_selector(".lock.on", timeout=15_000)
        print("[lock]", page.locator(".lock").inner_text())

        # 2) 改正文 → 自动保存
        rev_before = page.evaluate("window.__dr.revision")
        first = page.locator(".para-wrap .tiptap").first
        first.click()
        page.keyboard.press("End")
        page.keyboard.insert_text("（编辑台验证：本段由张三修改。）")
        page.wait_for_function("() => window.__dr.save === 'saved'", timeout=120_000)

        model_ok = page.evaluate(
            "() => (window.__dr.blocks.find(b=>b.type==='paragraph')?.segments||[]).map(s=>s.v||'').join('').includes('编辑台验证')"
        )
        rev_after = page.evaluate("window.__dr.revision")
        print(f"[save] model_has_text={model_ok} revision {rev_before} -> {rev_after}")
        assert model_ok, "模型未收到编辑内容"
        assert rev_after != rev_before, "revision 未变化"
        page.screenshot(path=str(OUT / "p5-editor-saved.png"), full_page=False)

        # 3) 守卫面板
        page.get_by_role("button", name="守卫").first.click()
        page.wait_for_timeout(600)
        print("[guard]", page.locator(".guard header").inner_text().replace("\n", " "))
        page.screenshot(path=str(OUT / "p5-editor-guard.png"), full_page=False)

        # 4) 违规：手写数字
        page.get_by_role("button", name="印刷预览").first.click()
        first.click()
        page.keyboard.press("End")
        page.keyboard.insert_text(" 增长率达到 52.3%。")
        page.wait_for_function(
            "() => window.__dr.save === 'error' || document.querySelector('.banner.error')",
            timeout=120_000,
        )
        page.get_by_role("button", name="守卫").first.click()
        page.wait_for_timeout(800)
        findings = page.locator(".findings li").all_inner_texts()
        joined = " ".join(findings)
        print("[blocked] findings:", findings[:2])
        assert "E01" in joined, f"未出现 E01 拦截：{findings}"
        page.screenshot(path=str(OUT / "p5-editor-blocked.png"), full_page=False)

        browser.close()

    if console_errors:
        print("[console errors]", len(console_errors))
        for e in console_errors[:5]:
            print("  -", e)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
