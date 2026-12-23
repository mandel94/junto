"""
Suite E2E Livello 1 (Playwright): verifica delle invarianti visive sul Catalogo Componenti.

Avvia automaticamente tests/fixtures/component_catalog_app.py su una porta dedicata
(default 8521), attraversa gli stati di interazione (riposo, hover, focus-visible da
tastiera, dropdown aperti, expander, tab, sidebar) su Desktop (1280x800) e Mobile
(390x844), salva il report in artifacts/visual/component_audit.json e gli screenshot
ritagliati delle sole anomalie in artifacts/visual/.

Uso:
    .junto_venv\\Scripts\\python.exe tests/e2e_visual_components.py
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import Browser, Locator, Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.visual_invariants import VisualAuditResult, audit_visual_invariants

CATALOG_APP = ROOT / "tests" / "fixtures" / "component_catalog_app.py"
VISUAL_DIR = ROOT / "artifacts" / "visual"
DEFAULT_OUT = VISUAL_DIR / "component_audit.json"

DESKTOP_VP = {"width": 1280, "height": 800}
MOBILE_VP = {"width": 390, "height": 844}


def _launch_browser(pw) -> Browser:
    for channel in ("msedge", "chrome", None):
        try:
            if channel:
                return pw.chromium.launch(channel=channel, headless=True)
            return pw.chromium.launch(headless=True)
        except Exception:
            continue
    raise RuntimeError("Nessun browser Chromium/Edge/Chrome disponibile per Playwright.")


def _wait_server_ready(url: str, timeout_s: float = 25.0, proc: subprocess.Popen | None = None) -> None:
    health_url = url.rstrip("/") + "/_stcore/health"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.perf_counter() + timeout_s
    last_err = None
    while time.perf_counter() < deadline:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f"Server Streamlit del catalogo terminato prematuramente (exit={proc.returncode})")
        try:
            with opener.open(health_url, timeout=2.0) as resp:
                if resp.status == 200:
                    return
        except Exception as exc:  # noqa: BLE001
            last_err = exc
        time.sleep(0.3)
    raise RuntimeError(f"Server Streamlit del catalogo non pronto su {health_url}: {last_err}")


def _start_catalog_server(port: int) -> subprocess.Popen:
    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(CATALOG_APP),
        "--server.port",
        str(port),
        "--server.headless",
        "true",
        "--server.address",
        "127.0.0.1",
        "--browser.gatherUsageStats",
        "false",
    ]
    proc = subprocess.Popen(
        cmd,
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return proc


def _wait_settled(page: Page, timeout_ms: int = 8000) -> None:
    deadline = time.perf_counter() + timeout_ms / 1000.0
    page.wait_for_timeout(120)
    while time.perf_counter() < deadline:
        if page.locator('[data-testid="stStatusWidget"]').count() == 0:
            break
        page.wait_for_timeout(60)
    page.wait_for_timeout(120)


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


def _open_sidebar(page: Page) -> bool:
    for _ in range(3):
        if _is_sidebar_open(page):
            return True
        for sel in (
            '[data-testid="stExpandSidebarButton"]',
            '[data-testid="stSidebarCollapsedControl"] button',
            'button[aria-label*="sidebar" i]',
        ):
            btn = page.locator(sel)
            if btn.count() > 0 and btn.first.is_visible():
                try:
                    btn.first.click(timeout=2000)
                    page.wait_for_timeout(250)
                    break
                except Exception:
                    continue
    return _is_sidebar_open(page)


def _close_sidebar(page: Page) -> None:
    if not _is_sidebar_open(page):
        return
    for sel in (
        '[data-testid="stSidebarCollapseButton"] button',
        '[data-testid="stSidebar"] button[aria-label*="close" i]',
        '[data-testid="stSidebar"] button[kind="headerNoPadding"]',
    ):
        btn = page.locator(sel)
        if btn.count() > 0 and btn.first.is_visible():
            try:
                btn.first.click(timeout=2000)
                page.wait_for_timeout(250)
                return
            except Exception:
                continue


def _keyboard_focus(page: Page, target: Locator) -> bool:
    """
    Porta il focus in modalita' tastiera sull'elemento target per attivare davvero
    :focus-visible in Chromium (usando Shift+Tab -> Tab dopo focus diretto).
    """
    try:
        target.evaluate("el => el.scrollIntoView({block: 'center', inline: 'nearest'})")
        page.wait_for_timeout(100)
        # Attiva la modalita' tastiera in Chromium e posiziona il focus sequenziale
        target.focus(timeout=3000)
        page.keyboard.press("Shift+Tab")
        page.wait_for_timeout(60)
        page.keyboard.press("Tab")
        page.wait_for_timeout(120)
        # Se Tab non e' tornato esattamente sul target (es. elementi intermedi dinamici), rifocalizza dopo input tastiera
        is_same = target.evaluate("el => document.activeElement === el")
        if not is_same:
            target.focus(timeout=3000)
            page.keyboard.press("Shift")
            page.wait_for_timeout(100)
        return True
    except Exception:
        return False


def _reset_focus_and_popovers(page: Page) -> None:
    try:
        page.keyboard.press("Escape")
        page.wait_for_timeout(80)
        page.evaluate("() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); }")
        page.mouse.move(4, 4)
        page.wait_for_timeout(80)
    except Exception:
        pass


def _run_viewport_suite(
    page: Page,
    url: str,
    vp_label: str,
    vp: dict[str, int],
    results: list[VisualAuditResult],
) -> None:
    is_mobile = vp["width"] <= 500
    page.set_viewport_size(vp)
    page.goto(url, wait_until="domcontentloaded")
    page.get_by_text("Catalogo componenti UI").wait_for(state="visible", timeout=15000)
    page.locator('[data-testid="stTabs"]').first.wait_for(state="visible", timeout=15000)
    _wait_settled(page)

    if is_mobile:
        _close_sidebar(page)
    else:
        _open_sidebar(page)

    def _audit(step: str, scope: str | None = None) -> None:
        res = audit_visual_invariants(
            page,
            context_label=f"{vp_label}/{step}",
            scope_selector=scope,
            screenshot_dir=VISUAL_DIR,
            capture_screenshots=True,
        )
        results.append(res)
        status = "PASS" if res.critical_count == 0 else "FAIL"
        print(
            f"  [{status}] {vp_label}/{step}: checked={res.elements_checked} "
            f"critical={res.critical_count} warning={res.warning_count}",
            flush=True,
        )
        for anom in res.anomalies:
            print(
                f"      - ({anom.severity}) {anom.rule_id} on {anom.selector} "
                f"[{anom.element_text[:30]}]: {anom.details_px}",
                flush=True,
            )

    # 1. Stato a riposo iniziale (tutti i widget visibili)
    _reset_focus_and_popovers(page)
    _audit("rest_initial")

    # 2. Hover su multiselect con molti tag
    ms_many = page.locator('[data-testid="stMain"] [data-testid="stMultiSelect"]').nth(2)
    if ms_many.count() > 0:
        ms_many.scroll_into_view_if_needed()
        ms_many.hover()
        page.wait_for_timeout(120)
        _audit("hover_multiselect_many", scope='[data-testid="stMain"]')

    # 3. Focus da tastiera (:focus-visible) su multiselect vuoto
    ms_empty_input = page.locator('[data-testid="stMain"] [data-testid="stMultiSelect"]').nth(0).locator("input").first
    if ms_empty_input.count() > 0:
        _keyboard_focus(page, ms_empty_input)
        _audit("focus_multiselect_empty", scope='[data-testid="stMain"]')
        _reset_focus_and_popovers(page)

    # 4. Focus da tastiera (:focus-visible) su multiselect con 6+ tag lunghi
    ms_many_input = ms_many.locator("input").first
    if ms_many_input.count() > 0:
        _keyboard_focus(page, ms_many_input)
        _audit("focus_multiselect_many", scope='[data-testid="stMain"]')

        # 5. Apertura dropdown del multiselect
        ms_many.locator('[data-baseweb="select"]').first.click()
        page.wait_for_timeout(200)
        _audit("dropdown_multiselect_open", scope='[data-testid="stMain"]')
        _reset_focus_and_popovers(page)

    # 6. Selectbox: focus da tastiera + dropdown aperto
    sb_main = page.locator('[data-testid="stMain"] [data-testid="stSelectbox"]').first
    if sb_main.count() > 0:
        sb_input = sb_main.locator("input").first
        if sb_input.count() > 0:
            _keyboard_focus(page, sb_input)
            _audit("focus_selectbox", scope='[data-testid="stMain"]')
        sb_main.locator('[data-baseweb="select"]').first.click()
        page.wait_for_timeout(200)
        _audit("dropdown_selectbox_open", scope='[data-testid="stMain"]')
        _reset_focus_and_popovers(page)

    # 7. Text input: focus da tastiera
    ti_main = page.locator('[data-testid="stMain"] [data-testid="stTextInput"] input').first
    if ti_main.count() > 0:
        _keyboard_focus(page, ti_main)
        _audit("focus_text_input", scope='[data-testid="stMain"]')
        _reset_focus_and_popovers(page)

    # 8. Text area: focus da tastiera
    ta_main = page.locator('[data-testid="stMain"] [data-testid="stTextArea"] textarea').first
    if ta_main.count() > 0:
        _keyboard_focus(page, ta_main)
        _audit("focus_text_area", scope='[data-testid="stMain"]')
        _reset_focus_and_popovers(page)

    # 9. Pulsante primario: hover + focus da tastiera
    btn_primary = page.locator('[data-testid="stMain"] [data-testid="stBaseButton-primary"]').first
    if btn_primary.count() > 0:
        btn_primary.scroll_into_view_if_needed()
        btn_primary.hover()
        page.wait_for_timeout(120)
        _keyboard_focus(page, btn_primary)
        _audit("focus_primary_button", scope='[data-testid="stMain"]')
        _reset_focus_and_popovers(page)

    # 10. Expander: focus header + apertura con multiselect interno
    exp_summary = page.locator('[data-testid="stMain"] [data-testid="stExpander"] summary').first
    if exp_summary.count() > 0:
        _keyboard_focus(page, exp_summary)
        _audit("focus_expander_summary", scope='[data-testid="stMain"]')
        exp_summary.click()
        page.wait_for_timeout(250)
        _reset_focus_and_popovers(page)
        _audit("expander_open", scope='[data-testid="stMain"]')

    # 11. Tabs: focus da tastiera su tab + cambio tab + audit form interno
    tabs = page.locator('[data-testid="stMain"] button[role="tab"]')
    if tabs.count() >= 2:
        _keyboard_focus(page, tabs.nth(0))
        _audit("focus_tab_first", scope='[data-testid="stMain"]')
        tabs.nth(1).click()
        page.wait_for_timeout(250)
        _reset_focus_and_popovers(page)
        _audit("tab_second_active", scope='[data-testid="stMain"]')
        # Torna al primo tab (contiene form con multiselect)
        tabs.nth(0).click()
        page.wait_for_timeout(250)
        _reset_focus_and_popovers(page)

    # 12. Sidebar stretta con multiselect (Desktop gia' aperta, Mobile apriamo il drawer)
    if is_mobile:
        _open_sidebar(page)
        page.wait_for_timeout(250)
    if _is_sidebar_open(page):
        sb_ms_input = page.locator('[data-testid="stSidebar"] [data-testid="stMultiSelect"] input').first
        if sb_ms_input.count() > 0:
            _keyboard_focus(page, sb_ms_input)
        _audit("sidebar_multiselect_focus", scope='[data-testid="stSidebar"]')
        _reset_focus_and_popovers(page)
        if is_mobile:
            _close_sidebar(page)


def main() -> int:
    parser = argparse.ArgumentParser(description="Verifica invarianti visive Livello 1 sul catalogo componenti Junto.")
    parser.add_argument("--port", type=int, default=8521)
    parser.add_argument("--url", default=None, help="Usa un server del catalogo gia' avviato")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()

    VISUAL_DIR.mkdir(parents=True, exist_ok=True)
    # Rimuovi vecchi screenshot di anomalie prima del nuovo run
    for old_png in VISUAL_DIR.glob("*.png"):
        try:
            old_png.unlink()
        except OSError:
            pass

    proc: subprocess.Popen | None = None
    target_url = args.url or f"http://127.0.0.1:{args.port}"
    results: list[VisualAuditResult] = []

    try:
        if not args.url:
            print(f"Avvio catalogo componenti su {target_url}...", flush=True)
            proc = _start_catalog_server(args.port)
            _wait_server_ready(target_url, timeout_s=30.0, proc=proc)
            print("Catalogo pronto.", flush=True)

        with sync_playwright() as pw:
            browser = _launch_browser(pw)
            context = browser.new_context(viewport=DESKTOP_VP)
            page = context.new_page()

            print("\n=== Desktop 1280x800 ===", flush=True)
            _run_viewport_suite(page, target_url, "desktop_1280x800", DESKTOP_VP, results)

            print("\n=== Mobile 390x844 ===", flush=True)
            _run_viewport_suite(page, target_url, "mobile_390x844", MOBILE_VP, results)

            browser.close()
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    critical_total = sum(r.critical_count for r in results)
    warning_total = sum(r.warning_count for r in results)
    anomalies_total = sum(len(r.anomalies) for r in results)
    report = {
        "target_url": target_url,
        "viewports": ["1280x800", "390x844"],
        "checkpoints_total": len(results),
        "anomalies_total": anomalies_total,
        "critical_count": critical_total,
        "warning_count": warning_total,
        "status": "PASS" if critical_total == 0 else "FAIL",
        "checkpoints": [r.to_dict() for r in results],
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(
        f"\n[SUMMARY] status={report['status']} checkpoints={report['checkpoints_total']} "
        f"critical={critical_total} warning={warning_total} report={out_path}",
        flush=True,
    )
    return 0 if critical_total == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
