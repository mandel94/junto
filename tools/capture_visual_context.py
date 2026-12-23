"""
Cattura uno snapshot visivo completo di tutte le schermate di Junto in modalita' demo
(JUNTO_DEMO_MODE=1) su Desktop (1280x800) e Mobile (390x844), piu' un inventario
sintetico in artifacts/visual_context/ui_inventory.md.

Avvia Streamlit isolato su una porta dedicata (default 8522), senza tools/preflight.py,
senza PostgreSQL e senza Ollama, e lo termina al completamento.

Uso:
    .junto_venv\\Scripts\\python.exe tools/capture_visual_context.py
    .junto_venv\\Scripts\\python.exe tools/capture_visual_context.py --port 8522
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import Browser, Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUT_DIR = ROOT / "artifacts" / "visual_context"
DEFAULT_PORT = 8522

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


def _wait_server_ready(url: str, timeout_s: float = 30.0, proc: subprocess.Popen | None = None) -> None:
    health_url = url.rstrip("/") + "/_stcore/health"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.perf_counter() + timeout_s
    last_err = None
    while time.perf_counter() < deadline:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f"Server Streamlit demo terminato prematuramente (exit={proc.returncode})")
        try:
            with opener.open(health_url, timeout=2.0) as resp:
                if resp.status == 200:
                    return
        except Exception as exc:  # noqa: BLE001
            last_err = exc
        time.sleep(0.3)
    raise RuntimeError(f"Server Streamlit demo non pronto su {health_url}: {last_err}")


def _start_demo_server(port: int) -> subprocess.Popen:
    env = os.environ.copy()
    env["JUNTO_DEMO_MODE"] = "1"
    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(ROOT / "ui" / "app.py"),
        "--server.port",
        str(port),
        "--server.headless",
        "true",
        "--server.address",
        "127.0.0.1",
        "--browser.gatherUsageStats",
        "false",
    ]
    return subprocess.Popen(
        cmd,
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _stop_server(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass


def _wait_streamlit_settled(page: Page, timeout_ms: int = 12000) -> None:
    deadline = time.perf_counter() + timeout_ms / 1000.0
    page.wait_for_timeout(150)
    while time.perf_counter() < deadline:
        if page.locator('[data-testid="stStatusWidget"]').count() == 0:
            break
        page.wait_for_timeout(80)
    page.wait_for_timeout(200)


def _wait_main_text(page: Page, text: str, timeout_ms: int = 12000) -> None:
    page.locator('[data-testid="stMain"]').get_by_text(text, exact=False).first.wait_for(
        state="visible", timeout=timeout_ms
    )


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
        return bool(box and box["width"] > 80 and (box["x"] + box["width"]) > 120 and box["x"] >= -20)
    except Exception:
        return False


def _open_sidebar_if_needed(page: Page, retries: int = 3) -> bool:
    for attempt in range(retries):
        if _is_sidebar_open(page):
            return True
        clicked = False
        for sel in (
            '[data-testid="stExpandSidebarButton"]',
            '[data-testid="stSidebarCollapsedControl"] button',
            '[data-testid="collapsedControl"] button',
            'button[aria-label*="sidebar" i]',
            'button[aria-label*="menu" i]',
            'button[kind="headerNoPadding"]',
        ):
            btn = page.locator(sel)
            if btn.count() > 0:
                try:
                    if btn.first.is_visible():
                        btn.first.click(timeout=2000)
                        clicked = True
                        break
                except Exception:
                    continue
        page.wait_for_timeout(300 if clicked else 250 * (attempt + 1))
        if _is_sidebar_open(page):
            return True
    return _is_sidebar_open(page)


def _close_sidebar_if_mobile(page: Page) -> None:
    vp = page.viewport_size
    if not vp or vp["width"] > 500:
        return
    if not _is_sidebar_open(page):
        return
    for sel in (
        '[data-testid="stSidebarCollapseButton"] button',
        '[data-testid="stSidebar"] button[aria-label*="close" i]',
        '[data-testid="stSidebar"] button[kind="headerNoPadding"]',
    ):
        btn = page.locator(sel)
        if btn.count() > 0:
            try:
                if btn.first.is_visible():
                    btn.first.click(timeout=2000)
                    page.wait_for_timeout(250)
                    return
            except Exception:
                continue


def _click_sidebar_nav(page: Page, label: str) -> None:
    _open_sidebar_if_needed(page)
    nav_link = page.locator('[data-testid="stSidebarNav"]').get_by_text(label, exact=False)
    nav_link.first.wait_for(state="visible", timeout=8000)
    nav_link.first.click(timeout=8000)
    _wait_streamlit_settled(page, timeout_ms=10000)
    _close_sidebar_if_mobile(page)


def _ensure_at_gate(page: Page, base_url: str) -> None:
    page.goto(base_url, wait_until="domcontentloaded")
    _wait_streamlit_settled(page, timeout_ms=15000)
    if page.get_by_text("Chi sta cercando lavoro?").count() == 0:
        back_btn = page.get_by_role("button", name="← Torna alla selezione profilo")
        if back_btn.count() > 0:
            back_btn.first.click()
            _wait_streamlit_settled(page, timeout_ms=10000)
    if page.get_by_text("Chi sta cercando lavoro?").count() == 0:
        _open_sidebar_if_needed(page)
        switch_btn = page.get_by_role("button", name="🔁 Cambia profilo")
        if switch_btn.count() > 0 and switch_btn.first.is_visible():
            switch_btn.first.click()
            _wait_streamlit_settled(page, timeout_ms=10000)
    page.get_by_text("Chi sta cercando lavoro?").wait_for(timeout=15000)
    page.get_by_role("button", name="Entra").first.wait_for(state="visible", timeout=10000)
    page.mouse.move(10, 10)


def _save_shot(page: Page, filename: str) -> Path:
    page.mouse.move(10, 10)
    page.wait_for_timeout(150)
    path = OUT_DIR / filename
    page.screenshot(path=str(path), full_page=True)
    return path


def _capture_viewport(browser: Browser, base_url: str, vp: dict, suffix: str) -> list[str]:
    saved: list[str] = []
    ctx = browser.new_context(viewport=vp)
    page = ctx.new_page()
    try:
        # 01. Profile Gate
        _ensure_at_gate(page, base_url)
        page.locator(".junto-gate-title").first.wait_for(state="visible", timeout=10000)
        _wait_streamlit_settled(page)
        p = _save_shot(page, f"01_profile_gate{suffix}.png")
        saved.append(p.name)

        # 02. Wizard Step 1
        page.get_by_role("button", name="Crea").first.click()
        _wait_streamlit_settled(page, timeout_ms=10000)
        page.locator('[data-testid="stTextInput"] input').first.wait_for(state="visible", timeout=10000)
        p = _save_shot(page, f"02_wizard_step1{suffix}.png")
        saved.append(p.name)

        # Torna al Gate per entrare nel primo profilo demo
        back_btn = page.get_by_role("button", name="← Torna alla selezione profilo")
        if back_btn.count() > 0:
            back_btn.first.click()
            _wait_streamlit_settled(page, timeout_ms=10000)
        else:
            _ensure_at_gate(page, base_url)

        # 03. Digest card
        page.get_by_role("button", name="Entra").first.click()
        _wait_main_text(page, "Digest di oggi", timeout_ms=15000)
        page.locator(".junto-card-title").first.wait_for(state="visible", timeout=12000)
        _wait_streamlit_settled(page)
        _close_sidebar_if_mobile(page)
        p = _save_shot(page, f"03_digest_card{suffix}.png")
        saved.append(p.name)

        # 04. Digest card expanded
        exp = page.get_by_text("Leggi la descrizione")
        if exp.count() > 0:
            exp.first.click()
            _wait_streamlit_settled(page, timeout_ms=8000)
            page.locator(".junto-job-desc").first.wait_for(state="visible", timeout=6000)
        p = _save_shot(page, f"04_digest_expanded{suffix}.png")
        saved.append(p.name)

        # 05. Salvati
        _click_sidebar_nav(page, "Salvati")
        _wait_main_text(page, "Salvati", timeout_ms=10000)
        _wait_streamlit_settled(page)
        p = _save_shot(page, f"05_bookmarked{suffix}.png")
        saved.append(p.name)

        # 06. Storico con filtri
        _click_sidebar_nav(page, "Storico")
        _wait_main_text(page, "Storico", timeout_ms=10000)
        page.locator('[data-testid="stMultiSelect"]').first.wait_for(state="visible", timeout=8000)
        _wait_streamlit_settled(page)
        p = _save_shot(page, f"06_history{suffix}.png")
        saved.append(p.name)

        # 07. Statistiche con KPI e grafici Plotly
        _click_sidebar_nav(page, "Statistiche")
        _wait_main_text(page, "Statistiche", timeout_ms=10000)
        plotly_charts = page.locator(".js-plotly-plot")
        if plotly_charts.count() > 0:
            plotly_charts.first.wait_for(state="visible", timeout=10000)
            page.wait_for_timeout(400)
        _wait_streamlit_settled(page)
        p = _save_shot(page, f"07_stats{suffix}.png")
        saved.append(p.name)

        # 08. Profilo
        _click_sidebar_nav(page, "Profilo")
        _wait_main_text(page, "Sintesi del profilo", timeout_ms=10000)
        _wait_streamlit_settled(page)
        p = _save_shot(page, f"08_profile{suffix}.png")
        saved.append(p.name)

        # 09. Impostazioni con multiselect visibili (tab "Filtri del digest")
        _click_sidebar_nav(page, "Impostazioni")
        _wait_main_text(page, "Impostazioni", timeout_ms=10000)
        tab = page.get_by_role("tab", name="Filtri del digest")
        if tab.count() > 0:
            tab.first.click()
            _wait_streamlit_settled(page, timeout_ms=8000)
        page.locator('[data-testid="stMultiSelect"]').first.wait_for(state="visible", timeout=8000)
        _wait_streamlit_settled(page)
        p = _save_shot(page, f"09_settings{suffix}.png")
        saved.append(p.name)
    finally:
        ctx.close()
    return saved


def _generate_ui_inventory() -> Path:
    from ui.theme.tokens import DEFAULT_THEME, PRIMITIVES, SHARED, THEMES

    ui_files = sorted(
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "ui").rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    )

    css_text = (ROOT / "ui" / "theme" / "css.py").read_text(encoding="utf-8")
    css_classes = sorted(set(re.findall(r"\.(junto-[a-zA-Z0-9_-]+)", css_text)))

    py_class_refs: dict[str, set[str]] = {}
    for folder in (ROOT / "ui", ROOT / "demo", ROOT / "onboarding"):
        if not folder.exists():
            continue
        for py_file in sorted(folder.rglob("*.py")):
            if "__pycache__" in py_file.parts:
                continue
            text = py_file.read_text(encoding="utf-8", errors="ignore")
            found = sorted(set(re.findall(r"junto-[a-zA-Z0-9_-]+", text)))
            if found:
                rel = py_file.relative_to(ROOT).as_posix()
                py_class_refs[rel] = set(found)

    # Extra CSS vars defined dynamically in _glass_variables()
    glass_vars = sorted(set(re.findall(r'"([a-z0-9-]+)"\s*:', css_text)))

    lines: list[str] = [
        "# UI Inventory (Junto Demo Mode)",
        "",
        "Inventario automatico generato da `tools/capture_visual_context.py`.",
        "",
        "## 1. File in `ui/`",
        "",
    ]
    for f in ui_files:
        lines.append(f"- `{f}`")

    lines += [
        "",
        "## 2. Classi HTML/CSS custom (`.junto-*`)",
        "",
        f"Definite in `ui/theme/css.py` ({len(css_classes)} classi):",
        "",
        ", ".join(f"`.{c}`" for c in css_classes) if css_classes else "_nessuna_",
        "",
        "Utilizzi nei file Python:",
        "",
    ]
    for rel, classes in py_class_refs.items():
        if rel == "ui/theme/css.py":
            continue
        lines.append(f"- `{rel}`: " + ", ".join(f"`.{c}`" for c in sorted(classes)))

    lines += [
        "",
        "## 3. Token in `ui/theme/tokens.py`",
        "",
        f"- **Default theme:** `{DEFAULT_THEME}`",
        "",
        "### `PRIMITIVES`",
        "",
        "| Token | Valore |",
        "|---|---|",
    ]
    for k, v in PRIMITIVES.items():
        lines.append(f"| `{k}` | `{v}` |")

    lines += [
        "",
        "### `SHARED`",
        "",
        "| Token | Valore |",
        "|---|---|",
    ]
    for k, v in SHARED.items():
        lines.append(f"| `{k}` | `{v}` |")

    lines += ["", "### `THEMES` (colori semantici)", ""]
    for t_name, t_data in THEMES.items():
        lines += [
            f"#### `{t_name}` ({t_data.get('label', t_name)}, base: `{t_data.get('base', 'light')}`)",
            "",
            "| Token | Valore |",
            "|---|---|",
        ]
        for k, v in t_data.get("colors", {}).items():
            lines.append(f"| `{k}` | `{v}` |")
        lines.append("")

    lines += [
        "## 4. Variabili CSS aggiuntive in `ui/theme/css.py` (`_glass_variables`)",
        "",
        ", ".join(f"`--{v}`" for v in glass_vars) if glass_vars else "_nessuna_",
        "",
    ]

    out_path = OUT_DIR / "ui_inventory.md"
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Cattura screenshot di contesto visivo di Junto in modalita' demo.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Porta dedicata per Streamlit demo (default: 8522)")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    base_url = f"http://127.0.0.1:{args.port}"

    print(f"Avvio server Streamlit demo su {base_url}...", flush=True)
    proc = _start_demo_server(args.port)
    saved_files: list[str] = []
    try:
        _wait_server_ready(base_url, timeout_s=30.0, proc=proc)
        print("Server demo pronto. Avvio Playwright...", flush=True)

        with sync_playwright() as pw:
            browser = _launch_browser(pw)
            try:
                print("Cattura Desktop (1280x800)...", flush=True)
                saved_files.extend(_capture_viewport(browser, base_url, DESKTOP_VP, ""))
                print("Cattura Mobile (390x844)...", flush=True)
                saved_files.extend(_capture_viewport(browser, base_url, MOBILE_VP, "_mobile"))
            finally:
                browser.close()
    finally:
        print("Arresto server Streamlit demo...", flush=True)
        _stop_server(proc)

    inv_path = _generate_ui_inventory()
    saved_files.append(inv_path.name)

    print(f"\nCompletato. File salvati in {OUT_DIR.relative_to(ROOT).as_posix()}/ ({len(saved_files)}):", flush=True)
    for name in saved_files:
        print(f"  - {name}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
