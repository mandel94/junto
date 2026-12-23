"""
Certificazione Deterministica dei Token (Livello 1 del Playbook Visual-to-Token-to-Code).

Legge `ui/themes/aurora-glass/tokens.json` come unica Source of Truth e verifica via
`window.getComputedStyle()` nel browser Playwright che i selettori reali del DOM
rispettino esattamente colori, blur, raggi, tipografia, segmenti progress bar e KPI.

Cattura inoltre gli screenshot full-page di verifica delle 4 schermate chiave su
Desktop (1280x800) e Mobile (390x844) in `artifacts/visual/aurora_glass_verify/`.

Uso (con Streamlit avviato in Demo Mode sulla porta 8520):
    .junto_venv\\Scripts\\python.exe tests/e2e_visual_tokens.py --url http://127.0.0.1:8520
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
import time

from playwright.sync_api import Browser, Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ui.themes.registry import load_vision_tokens

OUT_DIR = ROOT / "artifacts" / "visual" / "aurora_glass_verify"
DESKTOP_VP = {"width": 1280, "height": 800}
MOBILE_VP = {"width": 390, "height": 844}


def _hex_to_rgb(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
    return f"rgb({r}, {g}, {b})"


def _norm_rgba(val: str) -> str:
    return re.sub(r"\s+", " ", val.strip().lower())


def _launch_browser(pw) -> Browser:
    for channel in ("msedge", "chrome", None):
        try:
            if channel:
                return pw.chromium.launch(channel=channel, headless=True)
            return pw.chromium.launch(headless=True)
        except Exception:
            continue
    raise RuntimeError("Nessun browser Chromium/Edge/Chrome disponibile.")


def _wait_settled(page: Page, timeout_ms: int = 12000) -> None:
    deadline = time.perf_counter() + timeout_ms / 1000.0
    page.wait_for_timeout(180)
    while time.perf_counter() < deadline:
        if page.locator('[data-testid="stStatusWidget"]').count() == 0:
            break
        page.wait_for_timeout(80)
    page.wait_for_timeout(180)


def _open_sidebar_if_needed(page: Page) -> None:
    sidebar = page.locator('[data-testid="stSidebar"]')
    if sidebar.count() > 0:
        try:
            box = sidebar.first.bounding_box()
            if sidebar.first.is_visible() and box and box["width"] > 80 and box["x"] >= -20:
                return
        except Exception:
            pass
    for sel in (
        '[data-testid="stExpandSidebarButton"]',
        '[data-testid="stSidebarCollapsedControl"] button',
        'button[aria-label*="sidebar" i]',
    ):
        btn = page.locator(sel)
        if btn.count() > 0 and btn.first.is_visible():
            btn.first.click()
            page.wait_for_timeout(250)
            return


def _is_sidebar_open(page: Page) -> bool:
    sidebar = page.locator('[data-testid="stSidebar"]')
    if sidebar.count() == 0:
        return False
    try:
        if not sidebar.first.is_visible():
            return False
        if sidebar.first.get_attribute("aria-expanded") == "false":
            return False
        box = sidebar.first.bounding_box()
        return bool(box and box["width"] > 80 and (box["x"] + box["width"]) > 100 and box["x"] >= -20)
    except Exception:
        return False


def _close_sidebar_if_mobile(page: Page) -> None:
    vp = page.viewport_size
    if not vp or vp["width"] > 500 or not _is_sidebar_open(page):
        return
    for sel in (
        '[data-testid="stSidebarCollapseButton"] button',
        '[data-testid="stSidebar"] button[aria-label*="close" i]',
    ):
        btn = page.locator(sel)
        if btn.count() > 0 and btn.first.is_visible():
            try:
                btn.first.click(timeout=2000)
                page.wait_for_timeout(250)
                return
            except Exception:
                continue


def _click_nav(page: Page, label: str) -> None:
    _open_sidebar_if_needed(page)
    page.locator('[data-testid="stSidebarNav"]').get_by_text(label, exact=False).first.click()
    _wait_settled(page)
    _close_sidebar_if_mobile(page)


def _get_style(page: Page, selector: str, props: list[str]) -> dict[str, str]:
    return page.evaluate(
        """({selector, props}) => {
            const el = document.querySelector(selector);
            if (!el) return { __missing: 'true' };
            const cs = getComputedStyle(el);
            const out = {};
            for (const p of props) out[p] = cs.getPropertyValue(p).trim();
            return out;
        }""",
        {"selector": selector, "props": props},
    )


def _check(checks: list[dict], name: str, actual: str, expected: str, match_fn=None) -> None:
    ok = match_fn(actual, expected) if match_fn else (_norm_rgba(actual) == _norm_rgba(expected))
    checks.append({"name": name, "expected": expected, "actual": actual, "ok": bool(ok)})
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}: actual={actual!r} expected={expected!r}", flush=True)


def run_audit(url: str, vision: str = "aurora-glass") -> int:
    tokens_doc = load_vision_tokens(vision)
    t = tokens_doc["tokens"]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    checks: list[dict] = []

    with sync_playwright() as pw:
        browser = _launch_browser(pw)
        ctx = browser.new_context(viewport=DESKTOP_VP)
        page = ctx.new_page()

        # ── 1. Profile Gate (Desktop) ─────────────────────────────────────────
        print("\n=== 1. Profile Gate (Desktop 1280x800) ===", flush=True)
        page.goto(url, wait_until="domcontentloaded")
        page.locator(".junto-gate-title").wait_for(state="visible", timeout=15000)
        _wait_settled(page)
        # Attendi la fine dello splash (1.6s) prima dello screenshot
        page.wait_for_timeout(1800)

        root_vars = _get_style(
            page,
            ":root",
            [
                "--bg-base",
                "--glass-bg-default",
                "--glass-bg-strong",
                "--glass-blur-radius",
                "--brand-primary",
                "--text-primary",
                "--radius-card",
                "--radius-button",
                "--font-size-kpi",
                "--progress-height-discrete",
                "--progress-gap",
            ],
        )
        _check(checks, ":root --bg-base", root_vars.get("--bg-base", ""), t["colors"]["background"]["base"])
        _check(checks, ":root --glass-bg-default", root_vars.get("--glass-bg-default", ""), t["colors"]["glass"]["bg_default"])
        _check(checks, ":root --glass-bg-strong", root_vars.get("--glass-bg-strong", ""), t["colors"]["glass"]["bg_strong"])
        _check(checks, ":root --glass-blur-radius", root_vars.get("--glass-blur-radius", ""), t["colors"]["glass"]["blur_radius"])
        _check(checks, ":root --brand-primary", root_vars.get("--brand-primary", ""), t["colors"]["brand"]["primary"])
        _check(checks, ":root --radius-card", root_vars.get("--radius-card", ""), t["geometry"]["radius"]["card"])
        _check(checks, ":root --progress-height-discrete", root_vars.get("--progress-height-discrete", ""), t["geometry"]["progress_bar"]["height_discrete"])

        gate_title = _get_style(page, ".junto-gate-title", ["font-size", "color", "font-weight"])
        _check(checks, "Gate title font-size", gate_title.get("font-size", ""), t["typography"]["size"]["h1"])
        _check(checks, "Gate title color", gate_title.get("color", ""), _hex_to_rgb(t["colors"]["text"]["primary"]))

        gate_card = _get_style(
            page,
            '[class*="st-key-ag_card_"]',
            ["border-radius", "background-color", "backdrop-filter", "padding-left"],
        )
        _check(checks, "Glass card border-radius", gate_card.get("border-radius", ""), t["geometry"]["radius"]["card"])
        _check(checks, "Glass card background-color", gate_card.get("background-color", ""), t["colors"]["glass"]["bg_default"])
        _check(checks, "Glass card desktop padding", gate_card.get("padding-left", ""), t["geometry"]["padding"]["card_desktop"])
        _check(
            checks,
            "Glass card backdrop-filter",
            gate_card.get("backdrop-filter", ""),
            f"blur({t['colors']['glass']['blur_radius']})",
            match_fn=lambda a, e: e in a,
        )

        primary_btn = _get_style(
            page,
            '[data-testid="stBaseButton-primary"]',
            ["background-color", "border-radius", "color"],
        )
        _check(checks, "Primary button bg", primary_btn.get("background-color", ""), _hex_to_rgb(t["colors"]["brand"]["primary"]))
        _check(checks, "Primary button radius", primary_btn.get("border-radius", ""), t["geometry"]["radius"]["button"])
        _check(checks, "Primary button text", primary_btn.get("color", ""), _hex_to_rgb(t["colors"]["text"]["inverse"]))

        avatar_s = _get_style(page, ".junto-avatar", ["border-radius"])
        _check(checks, "Avatar radius", avatar_s.get("border-radius", ""), t["geometry"]["radius"]["avatar"])

        page.screenshot(path=str(OUT_DIR / "01_profile_gate_desktop.png"), full_page=True)

        # ── 2. Wizard (Desktop) ───────────────────────────────────────────────
        print("\n=== 2. Wizard (Desktop 1280x800) ===", flush=True)
        page.get_by_role("button", name="Crea").first.click()
        page.locator(".junto-progress-segment").first.wait_for(state="visible", timeout=10000)
        _wait_settled(page)

        wiz_seg_count = page.locator(".junto-progress-segment").count()
        _check(checks, "Wizard discrete segments count", str(wiz_seg_count), "5")
        wiz_input = _get_style(page, '[data-testid="stTextInput"] [data-baseweb="input"]', ["border-radius"])
        _check(checks, "Wizard input radius", wiz_input.get("border-radius", ""), t["geometry"]["radius"]["input"])
        page.screenshot(path=str(OUT_DIR / "04_wizard_desktop.png"), full_page=True)

        # Torna al Gate
        page.get_by_role("button", name="← Torna alla selezione profilo").first.click()
        page.locator(".junto-gate-title").wait_for(state="visible", timeout=10000)
        _wait_settled(page)

        # ── 3. Digest (Desktop) ───────────────────────────────────────────────
        print("\n=== 3. Digest (Desktop 1280x800) ===", flush=True)
        page.get_by_role("button", name="Entra").first.click()
        page.locator(".junto-card-title").first.wait_for(state="visible", timeout=15000)
        _wait_settled(page)

        seg_count = page.locator(".junto-progress-segment").count()
        _check(checks, "Digest discrete segments count", str(seg_count), "10")
        seg_style = _get_style(page, ".junto-progress-segment", ["height", "border-radius"])
        _check(checks, "Digest segment height", seg_style.get("height", ""), t["geometry"]["progress_bar"]["height_discrete"])
        _check(checks, "Digest segment radius", seg_style.get("border-radius", ""), t["geometry"]["progress_bar"]["radius"])
        seg_wrap = _get_style(page, ".junto-progress-segments", ["column-gap"])
        _check(checks, "Digest segment gap", seg_wrap.get("column-gap", ""), t["geometry"]["progress_bar"]["gap"])

        card_title = _get_style(page, ".junto-card-title", ["font-size", "color"])
        _check(checks, "Job card title font-size", card_title.get("font-size", ""), t["typography"]["size"]["h2"])
        _check(checks, "Job card title color", card_title.get("color", ""), _hex_to_rgb(t["colors"]["text"]["primary"]))

        badge_style = _get_style(page, ".junto-badge", ["border-radius"])
        _check(checks, "Match badge radius", badge_style.get("border-radius", ""), t["geometry"]["radius"]["badge"])

        sidebar_style = _get_style(
            page,
            '[data-testid="stSidebar"] > div:first-child',
            ["background-color", "backdrop-filter"],
        )
        _check(checks, "Sidebar frosted bg", sidebar_style.get("background-color", ""), t["colors"]["glass"]["bg_strong"])
        _check(
            checks,
            "Sidebar backdrop-filter",
            sidebar_style.get("backdrop-filter", ""),
            f"blur({t['colors']['glass']['blur_radius']})",
            match_fn=lambda a, e: e in a,
        )

        page.screenshot(path=str(OUT_DIR / "02_digest_desktop.png"), full_page=True)

        # ── 4. Statistiche (Desktop) ──────────────────────────────────────────
        print("\n=== 4. Statistiche (Desktop 1280x800) ===", flush=True)
        _click_nav(page, "Statistiche")
        page.locator(".junto-kpi-value").first.wait_for(state="visible", timeout=12000)
        _wait_settled(page)

        kpi_val = _get_style(page, ".junto-kpi-value", ["font-size", "color", "font-weight"])
        _check(checks, "KPI value font-size", kpi_val.get("font-size", ""), t["typography"]["size"]["kpi"])
        _check(checks, "KPI value color", kpi_val.get("color", ""), _hex_to_rgb(t["colors"]["text"]["primary"]))
        kpi_card = _get_style(page, ".junto-kpi-card", ["border-radius", "background-color"])
        _check(checks, "KPI card radius", kpi_card.get("border-radius", ""), t["geometry"]["radius"]["card"])
        _check(checks, "KPI card bg", kpi_card.get("background-color", ""), t["colors"]["glass"]["bg_default"])

        page.screenshot(path=str(OUT_DIR / "03_stats_desktop.png"), full_page=True)

        # ── 5. Mobile snapshots (390x844) ─────────────────────────────────────
        print("\n=== 5. Mobile 390x844 snapshots ===", flush=True)
        page.set_viewport_size(MOBILE_VP)
        _close_sidebar_if_mobile(page)
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT_DIR / "03_stats_mobile.png"), full_page=True)

        _click_nav(page, "Digest di oggi")
        page.locator(".junto-card-title").first.wait_for(state="visible", timeout=12000)
        _close_sidebar_if_mobile(page)
        page.wait_for_timeout(300)
        card_mob = _get_style(page, '[class*="st-key-ag_card_"]', ["padding-left"])
        _check(checks, "Mobile card padding", card_mob.get("padding-left", ""), t["geometry"]["padding"]["card_mobile"])
        page.screenshot(path=str(OUT_DIR / "02_digest_mobile.png"), full_page=True)

        browser.close()

    failed = [c for c in checks if not c["ok"]]
    report = {
        "vision": vision,
        "checks_total": len(checks),
        "passed": len(checks) - len(failed),
        "failed": len(failed),
        "status": "PASS" if not failed else "FAIL",
        "checks": checks,
    }
    report_path = OUT_DIR / "token_contract_report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[TOKEN CONTRACT] status={report['status']} passed={report['passed']}/{report['checks_total']} report={report_path}", flush=True)
    return 0 if not failed else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8520")
    parser.add_argument("--vision", default="aurora-glass")
    args = parser.parse_args()
    return run_audit(args.url, args.vision)


if __name__ == "__main__":
    sys.exit(main())
