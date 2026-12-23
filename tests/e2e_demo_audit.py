"""
Audit E2E automatizzato (Playwright) per la Modalita' Demo (`JUNTO_DEMO_MODE=1`) di Junto.

Struttura a grafo pesato (`D0-1` .. `D0-7`) + isolamento multi-sessione + audit WCAG/overflow
su Desktop (`1280x800`) e Mobile (`390x844`) + Stateful Monkey Fuzzer.

Avviare Streamlit in modalita' demo isolata (senza PostgreSQL ne' Ollama):
    $env:JUNTO_DEMO_MODE='1'; .junto_venv\\Scripts\\python.exe -m streamlit run ui/app.py --server.port 8520

Poi eseguire:
    .junto_venv\\Scripts\\python.exe tests/e2e_demo_audit.py
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import heapq
import json
from pathlib import Path
import random
import re
import sys
import time
from typing import Callable

from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.visual_invariants import audit_visual_invariants

ARTIFACTS_DIR = ROOT / "artifacts" / "uat"
VISUAL_PASSIVE_DIR = ROOT / "artifacts" / "visual" / "demo_passive"
DEFAULT_URL = "http://localhost:8520"

WARN_MS = 1500.0
FAIL_MS = 4000.0
SWITCH_MAX_MS = 1500.0
DEMO_REFRESH_MAX_MS = 6500.0
WIZARD_SAVE_MAX_MS = 25000.0
COLD_ENTER_MAX_MS = 6500.0

DESKTOP_VP = {"width": 1280, "height": 800}
MOBILE_VP = {"width": 390, "height": 844}


@dataclass
class ActionMeasurement:
    flow: str
    step: str
    response_time_ms: float
    status: str  # PASS | WARNING | FAIL
    has_progress: bool = False
    note: str = ""


@dataclass
class FlowResult:
    id: str
    name: str
    criticality_index: int  # Rischio (1-5) * Frequenza (1-5)
    status: str  # PASS | WARNING | FAIL
    avg_ms: float
    max_ms: float
    measurements: list[ActionMeasurement] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


# Modello a grafo diretto pesato degli stati Demo UI (criticita' = rischio * frequenza)
DEMO_STATE_GRAPH: list[tuple[int, str, str, str]] = [
    (25, "D0-1", "GATE (Demo) -> Entra -> Cambia profilo immediato -> Rientra", "Interruzione stato & Gate"),
    (25, "D0-2", "Contesto A (Vota) vs Contesto B (Invariato)", "Isolamento multi-sessione"),
    (20, "D0-3", "DIGEST -> Espandi -> Vota -> Annulla -> Salva -> Rimanda -> Cerca nuovi annunci", "Core Digest & Live Rocchio"),
    (20, "D0-4", "GATE -> Wizard libero -> Sintesi deterministica -> Digest -> Profilo", "Onboarding Demo & Trasparenza"),
    (16, "D0-5", "Salvati -> Storico (pag) -> Impostazioni (3 tab) -> Statistiche -> Profilo", "Navigazione & Persistenza"),
    (12, "D0-6", "Azioni utente -> Ripristina demo -> Verifica stato pulito al Gate", "Reset sessione Demo"),
    (12, "D0-7", "WCAG 2.1 AA, overflow e copy su Desktop (1280x800) e Mobile (390x844)", "Qualita' visiva & Accessibilita'"),
]


def _launch_browser(pw) -> Browser:
    for channel in ("msedge", "chrome", None):
        try:
            if channel:
                return pw.chromium.launch(channel=channel, headless=True)
            return pw.chromium.launch(headless=True)
        except Exception:
            continue
    raise RuntimeError("Nessun browser Chromium/Edge/Chrome disponibile per Playwright.")


_IGNORED_OFFLINE_CONSOLE_PATTERNS = (
    "Failed to fetch metrics config",
    "Undefined metrics config - deactivating metrics tracking",
    "net::ERR_NAME_NOT_RESOLVED",
)


def _is_ignored_console_error(text: str) -> bool:
    return any(pat in text for pat in _IGNORED_OFFLINE_CONSOLE_PATTERNS)


def _attach_listeners(page: Page, console_errors: list[str], http_5xx: list[str]) -> None:
    page.on(
        "console",
        lambda msg: console_errors.append(msg.text)
        if msg.type == "error" and not _is_ignored_console_error(msg.text)
        else None,
    )
    page.on("pageerror", lambda err: console_errors.append(str(err)))
    page.on("response", lambda r: http_5xx.append(f"{r.status} {r.url}") if r.status >= 500 else None)


def _save_anomaly_screenshot(page: Page, flow_id: str, step_name: str) -> str:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", f"{flow_id}_{step_name}")[:60].strip("_")
    path = ARTIFACTS_DIR / f"demo_anomaly_{safe}.png"
    try:
        page.screenshot(path=str(path))
    except Exception:
        pass
    return path.name


def _wait_streamlit_settled(page: Page, timeout_ms: int = 12000) -> bool:
    """Attende che lo spinner di stato Streamlit scompaia. True se vista almeno una progress bar."""
    deadline = time.perf_counter() + timeout_ms / 1000.0
    saw_progress = False
    page.wait_for_timeout(150)
    while time.perf_counter() < deadline:
        if page.locator('[role="progressbar"]').count() > 0:
            saw_progress = True
        running = page.locator('[data-testid="stStatusWidget"]').count()
        if running == 0:
            break
        page.wait_for_timeout(60)
    # Piccola stabilizzazione DOM post-rerun
    page.wait_for_timeout(120)
    if page.locator('[role="progressbar"]').count() > 0:
        saw_progress = True
    return saw_progress


def _wait_main_text(page: Page, text: str, timeout_ms: int = 10000) -> None:
    page.locator('[data-testid="stMain"]').get_by_text(text, exact=False).first.wait_for(
        state="visible", timeout=timeout_ms
    )


def _wait_for_demo_refresh_completion(page: Page, timeout_ms: int = 8000) -> bool:
    """Attende la fine della simulazione di 'Cerca nuovi annunci' (~1.65s + rerun)."""
    deadline = time.perf_counter() + timeout_ms / 1000.0
    saw_progress = False
    saw_running_or_bar = False
    while time.perf_counter() < deadline:
        bar_texts = page.locator('[data-testid="stProgress"] [role="progressbar"]')
        status_running = page.locator('[data-testid="stStatusWidget"]').count() > 0
        body_text = ""
        try:
            body_text = page.evaluate("() => document.body.innerText || ''")
        except Exception:
            pass
        refreshing_text = (
            "Avvio ricerca nel catalogo demo" in body_text
            or "Analizzo il tuo profilo aggiornato" in body_text
            or "Cerco nuovi annunci nel catalogo dimostrativo" in body_text
            or "Ordino le proposte per affinit" in body_text
            or "Ricerca completata" in body_text
        )
        # Attenzione: il digest ha sempre una progress bar ("Annuncio X di Y");
        # distinguiamo la simulazione di refresh tramite testo dedicato.
        if refreshing_text:
            saw_progress = True
            saw_running_or_bar = True
        elif bar_texts.count() > 1:
            saw_progress = True
            saw_running_or_bar = True
        if saw_running_or_bar and not refreshing_text and not status_running:
            break
        page.wait_for_timeout(120)
    # Ulteriore breve attesa per il completamento del rerun post-campionamento
    _wait_streamlit_settled(page, timeout_ms=5000)
    return saw_progress


def _check_sensors(page: Page, console_errors: list[str], http_5xx: list[str],
                   flow_id: str, step_name: str) -> list[str]:
    issues: list[str] = []
    if page.locator('[data-testid="stException"]').count() > 0:
        exc_text = page.locator('[data-testid="stException"]').first.inner_text()[:300]
        issues.append(f"Streamlit exception in {flow_id}/{step_name}: {exc_text}")
    body_len = page.evaluate("() => (document.body.innerText || '').trim().length")
    if body_len < 15:
        issues.append(f"Blank screen detected in {flow_id}/{step_name} (body_len={body_len})")
    if console_errors:
        issues.extend(f"Console error in {flow_id}/{step_name}: {e}" for e in console_errors)
        console_errors.clear()
    if http_5xx:
        issues.extend(f"HTTP 5xx in {flow_id}/{step_name}: {e}" for e in http_5xx)
        http_5xx.clear()
    if issues:
        _save_anomaly_screenshot(page, flow_id, step_name)
    return issues


def _reset_demo_from_anywhere(page: Page, base_url: str) -> None:
    """Premi 'Ripristina demo' dalla sidebar o dal Gate e attendi stabilizzazione del Gate."""
    if page.get_by_text("Chi sta cercando lavoro?").count() > 0:
        btn = page.get_by_role("button", name="↺ Ripristina demo")
        if btn.count() > 0:
            btn.first.click()
            _wait_streamlit_settled(page, timeout_ms=10000)
            page.get_by_role("button", name="Entra").first.wait_for(state="visible", timeout=10000)
            # Sposta il cursore via dal pulsante per evitare tooltip persistenti negli screenshot
            page.mouse.move(10, 10)
            return
    _open_sidebar_if_needed(page)
    btn = page.get_by_role("button", name="↺ Ripristina demo")
    if btn.count() > 0 and btn.first.is_visible():
        btn.first.click()
        _wait_streamlit_settled(page, timeout_ms=10000)
        page.get_by_text("Chi sta cercando lavoro?").wait_for(timeout=15000)
        page.get_by_role("button", name="Entra").first.wait_for(state="visible", timeout=10000)
        page.mouse.move(10, 10)
        return
    _ensure_at_gate(page, base_url)
    page.get_by_role("button", name="↺ Ripristina demo").first.click()
    _wait_streamlit_settled(page, timeout_ms=10000)
    page.get_by_role("button", name="Entra").first.wait_for(state="visible", timeout=10000)
    page.mouse.move(10, 10)


def _measure_action(page: Page, flow_id: str, step_name: str, action: Callable[[], None],
                    console_errors: list[str], http_5xx: list[str],
                    max_allowed_ms: float = FAIL_MS,
                    custom_wait: Callable[[Page], bool] | None = None,
                    note: str = "") -> tuple[ActionMeasurement, list[str]]:
    t0 = time.perf_counter()
    action()
    has_progress = custom_wait(page) if custom_wait else _wait_streamlit_settled(page)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    issues = _check_sensors(page, console_errors, http_5xx, flow_id, step_name)
    status = "PASS"
    if issues or elapsed_ms > max_allowed_ms:
        status = "FAIL"
    elif elapsed_ms > WARN_MS and not has_progress:
        status = "WARNING"
    return ActionMeasurement(flow_id, step_name, elapsed_ms, status, has_progress, note), issues


def _is_sidebar_open(page: Page) -> bool:
    sidebar = page.locator('[data-testid="stSidebar"]')
    if sidebar.count() == 0:
        return False
    try:
        if not sidebar.first.is_visible():
            return False
        aria_expanded = sidebar.first.get_attribute("aria-expanded")
        if aria_expanded == "false":
            return False
        box = sidebar.first.bounding_box()
        if not box:
            return False
        return box["width"] > 80 and (box["x"] + box["width"]) > 120 and box["x"] >= -20
    except Exception:
        return False


def _open_sidebar_if_needed(page: Page, retries: int = 3) -> bool:
    """Riapre la sidebar quando collassata (essenziale su mobile 390x844 e dopo go_back)."""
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
    """Chiude il drawer sidebar su mobile (390x844) cosi' non copre card/expander/tab nel main."""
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
                    page.wait_for_timeout(200)
                    return
            except Exception:
                continue


def _dismiss_page_not_found_modal(page: Page) -> bool:
    """Chiude il dialog Streamlit 'Page not found' se compare dopo page.go_back() su st.navigation."""
    dialog = page.locator('[role="dialog"]').filter(has_text="Page not found")
    if dialog.count() > 0:
        try:
            close_btn = dialog.first.locator('button[aria-label*="close" i], button').first
            close_btn.click(timeout=2000)
            page.wait_for_timeout(250)
            return True
        except Exception:
            try:
                page.keyboard.press("Escape")
                page.wait_for_timeout(200)
                return True
            except Exception:
                pass
    return False


def _click_sidebar_nav(page: Page, label: str) -> None:
    _dismiss_page_not_found_modal(page)
    if page.locator('[data-testid="stSidebarNav"]').count() == 0:
        ent = page.get_by_role("button", name="Entra")
        if ent.count() > 0:
            ent.first.click()
            page.locator('[data-testid="stSidebarNav"]').wait_for(state="attached", timeout=8000)
            _wait_streamlit_settled(page)
    _open_sidebar_if_needed(page)
    nav_link = page.locator('[data-testid="stSidebarNav"]').get_by_text(label, exact=False)
    nav_link.first.wait_for(state="visible", timeout=5000)
    nav_link.first.click(timeout=5000)
    _wait_streamlit_settled(page, timeout_ms=8000)
    _close_sidebar_if_mobile(page)


def _ensure_at_gate(page: Page, base_url: str) -> None:
    page.goto(base_url, wait_until="domcontentloaded")
    _wait_streamlit_settled(page, timeout_ms=15000)
    if page.get_by_text("Chi sta cercando lavoro?").count() > 0:
        page.get_by_role("button", name="Entra").first.wait_for(state="visible", timeout=10000)
        return
    back_btn = page.get_by_role("button", name="← Torna alla selezione profilo")
    if back_btn.count() > 0:
        back_btn.first.click()
        _wait_streamlit_settled(page, timeout_ms=10000)
    if page.get_by_text("Chi sta cercando lavoro?").count() == 0:
        _open_sidebar_if_needed(page)
        switch_btn = page.get_by_role("button", name="Cambia profilo")
        if switch_btn.count() > 0 and switch_btn.first.is_visible():
            switch_btn.first.click()
            _wait_streamlit_settled(page, timeout_ms=10000)
    page.get_by_text("Chi sta cercando lavoro?").wait_for(timeout=15000)
    page.get_by_role("button", name="Entra").first.wait_for(state="visible", timeout=10000)


def _read_card_title(page: Page) -> str:
    loc = page.locator(".junto-card-title")
    if loc.count() == 0:
        return ""
    return loc.first.inner_text().strip()


def _read_progress_text(page: Page) -> str:
    main = page.locator('[data-testid="stMain"]')
    if main.count() == 0:
        return ""
    txt = main.first.inner_text()
    m = re.search(r"Annuncio\s+\d+\s+di\s+\d+(?:\s+di\s+questo\s+digest)?", txt)
    return m.group(0).strip() if m else ""


def _wait_digest_ready(page: Page, expected_prefix: str = "Annuncio ", timeout_ms: int = 12000) -> None:
    _wait_main_text(page, "Digest di oggi", timeout_ms=timeout_ms)
    _wait_main_text(page, expected_prefix, timeout_ms=timeout_ms)
    page.locator(".junto-card-title").first.wait_for(state="visible", timeout=timeout_ms)
    _wait_streamlit_settled(page, timeout_ms=timeout_ms)


def _record_passive_visual(
    page: Page,
    sink: list[dict] | None,
    context_label: str,
) -> None:
    """Sensore passivo Livello 2: esegue le invarianti visive senza alterare i tempi dei flussi."""
    if sink is None:
        return
    try:
        res = audit_visual_invariants(
            page,
            context_label=context_label,
            screenshot_dir=VISUAL_PASSIVE_DIR,
            capture_screenshots=True,
        )
        sink.append(res.to_dict())
    except Exception as exc:  # noqa: BLE001
        sink.append(
            {
                "context": context_label,
                "viewport": "",
                "elements_checked": 0,
                "critical_count": 0,
                "warning_count": 1,
                "anomalies": [
                    {
                        "rule_id": "SENSOR-ERROR",
                        "severity": "warning",
                        "selector": "document",
                        "element_text": "",
                        "viewport": "",
                        "context": context_label,
                        "details_px": {"error": str(exc)},
                        "screenshot_path": None,
                    }
                ],
            }
        )


def _summarize_flow(fid: str, name: str, crit: int, ms: list[ActionMeasurement], errs: list[str]) -> FlowResult:
    times = [m.response_time_ms for m in ms]
    status = "PASS"
    if errs or any(m.status == "FAIL" for m in ms):
        status = "FAIL"
    elif any(m.status == "WARNING" for m in ms):
        status = "WARNING"
    return FlowResult(
        id=fid,
        name=name,
        criticality_index=crit,
        status=status,
        avg_ms=round(sum(times) / max(len(times), 1), 1),
        max_ms=max(times, default=0.0),
        measurements=ms,
        errors=errs,
    )


# ─── Flussi D0-1 .. D0-7 ──────────────────────────────────────────────────────

def run_d0_1(
    page: Page,
    base_url: str,
    ce: list[str],
    h5: list[str],
    visual_sink: list[dict] | None = None,
) -> FlowResult:
    """D0-1: Gate Demo (banner, sidebar nascosta) -> Entra -> Cambia profilo immediato -> Rientra."""
    fid = "D0-1"
    ms, errs = [], []
    _ensure_at_gate(page, base_url)
    _reset_demo_from_anywhere(page, base_url)

    def _verify_gate():
        assert page.locator(".junto-demo-pill").count() > 0, "Pill DEMO INTERATTIVA assente sul Gate"
        assert page.get_by_role("button", name="↺ Ripristina demo").count() > 0, "Pulsante Ripristina demo assente sul Gate"
        # Sidebar e toggle devono essere nascosti sul Profile Gate
        sidebar = page.locator('[data-testid="stSidebar"]')
        if sidebar.count() > 0:
            disp = sidebar.first.evaluate("el => getComputedStyle(el).display")
            assert disp == "none", f"Sidebar visibile sul Gate (display={disp})"
        enter_count = page.get_by_role("button", name="Entra").count()
        assert enter_count >= 2, f"Attesi almeno 2 profili demo sul Gate, trovati {enter_count}"

    m0, e0 = _measure_action(page, fid, "Verifica Gate Demo & sidebar nascosta", _verify_gate, ce, h5, note="Banner Demo ok, sidebar nascosta")
    ms.append(m0); errs.extend(e0)
    _record_passive_visual(page, visual_sink, "D0-1/desktop_gate")

    m1, e1 = _measure_action(
        page, fid, "Entra in profilo 1",
        lambda: page.get_by_role("button", name="Entra").first.click(),
        ce, h5, max_allowed_ms=COLD_ENTER_MAX_MS,
    )
    ms.append(m1); errs.extend(e1)

    def _switch():
        _open_sidebar_if_needed(page)
        page.get_by_role("button", name="Cambia profilo").first.click()
        page.locator(".junto-gate-title").wait_for(timeout=5000)

    m2, e2 = _measure_action(page, fid, "Cambia profilo immediato (<1.5s)", _switch, ce, h5, max_allowed_ms=SWITCH_MAX_MS)
    ms.append(m2); errs.extend(e2)

    enter_btns = page.get_by_role("button", name="Entra")
    idx = 1 if enter_btns.count() > 1 else 0
    m3, e3 = _measure_action(
        page, fid, "Rientra in profilo 2",
        lambda: enter_btns.nth(idx).click(),
        ce, h5, max_allowed_ms=COLD_ENTER_MAX_MS,
    )
    ms.append(m3); errs.extend(e3)

    return _summarize_flow(fid, "Gate Demo, sidebar nascosta e Cambia profilo immediato", 25, ms, errs)


def run_d0_2(browser: Browser, base_url: str) -> tuple[FlowResult, dict]:
    """D0-2: Isolamento multi-sessione tra 2 contesti browser indipendenti."""
    fid = "D0-2"
    ms, errs = [], []
    ce_a, h5_a = [], []
    ce_b, h5_b = [], []

    ctx_a: BrowserContext = browser.new_context(viewport=DESKTOP_VP)
    ctx_b: BrowserContext = browser.new_context(viewport=DESKTOP_VP)
    page_a = ctx_a.new_page()
    page_b = ctx_b.new_page()
    _attach_listeners(page_a, ce_a, h5_a)
    _attach_listeners(page_b, ce_b, h5_b)

    isolation_details: dict = {
        "session_a_card_before": "",
        "session_a_card_after_vote": "",
        "session_a_progress_after_vote": "",
        "session_b_card_initial": "",
        "session_b_progress_initial": "",
        "session_b_card_after_a_reset": "",
        "isolated": False,
    }

    try:
        def _open_both():
            _ensure_at_gate(page_a, base_url)
            _ensure_at_gate(page_b, base_url)
            page_a.get_by_role("button", name="Entra").first.click()
            page_b.get_by_role("button", name="Entra").first.click()
            _wait_main_text(page_a, "Digest di oggi", timeout_ms=15000)
            _wait_main_text(page_b, "Digest di oggi", timeout_ms=15000)
            page_a.locator(".junto-card-title").first.wait_for(state="visible", timeout=10000)
            page_b.locator(".junto-card-title").first.wait_for(state="visible", timeout=10000)
            page_a.get_by_role("button", name=re.compile(r"\b5$")).first.wait_for(state="visible", timeout=10000)
            _wait_streamlit_settled(page_a, timeout_ms=15000)
            _wait_streamlit_settled(page_b, timeout_ms=15000)

        m1, e1 = _measure_action(page_a, fid, "Avvio parallelo Sessione A e B", _open_both, ce_a, h5_a, max_allowed_ms=25000.0)
        ms.append(m1); errs.extend(e1)

        title_a0 = _read_card_title(page_a)
        title_b0 = _read_card_title(page_b)
        prog_b0 = _read_progress_text(page_b)
        isolation_details["session_a_card_before"] = title_a0
        isolation_details["session_b_card_initial"] = title_b0
        isolation_details["session_b_progress_initial"] = prog_b0

        def _mutate_a():
            rate_btn = page_a.get_by_role("button", name=re.compile(r"\b5$"))
            assert rate_btn.count() > 0, "Pulsante voto 5 non trovato in Sessione A"
            rate_btn.first.scroll_into_view_if_needed()
            rate_btn.first.click()
            _wait_main_text(page_a, "Annuncio 2 di", timeout_ms=15000)

        m2, e2 = _measure_action(page_a, fid, "Sessione A vota annuncio (5)", _mutate_a, ce_a, h5_a, max_allowed_ms=15000.0)
        ms.append(m2); errs.extend(e2)

        title_a1 = _read_card_title(page_a)
        prog_a1 = _read_progress_text(page_a)
        isolation_details["session_a_card_after_vote"] = title_a1
        isolation_details["session_a_progress_after_vote"] = prog_a1

        def _check_b_untouched():
            # Non usiamo page_b.reload() perche' in Streamlit ricaricare la pagina crea una
            # nuova sessione WebSocket azzerando st.session_state. Interagiamo invece con B
            # (navigazione Salvati -> Digest) per forzare un rerun reale nella stessa sessione B.
            _click_sidebar_nav(page_b, "Salvati")
            _wait_main_text(page_b, "Salvati", timeout_ms=8000)
            _wait_streamlit_settled(page_b, timeout_ms=8000)
            _click_sidebar_nav(page_b, "Digest di oggi")
            _wait_digest_ready(page_b, expected_prefix="Annuncio 1 di", timeout_ms=10000)
            title_b1 = _read_card_title(page_b)
            prog_b1 = _read_progress_text(page_b)
            assert "Annuncio 1 di" in prog_b1, f"Sessione B avanzata indebitamente: {prog_b1}"
            assert title_b1 == title_b0, f"Sessione B alterata: '{title_b0}' -> '{title_b1}'"

        m3, e3 = _measure_action(page_b, fid, "Verifica Sessione B invariata dopo voto A", _check_b_untouched, ce_b, h5_b, max_allowed_ms=8000.0)
        ms.append(m3); errs.extend(e3)

        def _reset_a_verify_b():
            _reset_demo_from_anywhere(page_a, base_url)
            assert page_a.get_by_text("Chi sta cercando lavoro?").count() > 0, "Reset A non ha riportato al Gate"
            # B deve restare dentro al proprio profilo con lo stesso annuncio 1
            title_b2 = _read_card_title(page_b)
            isolation_details["session_b_card_after_a_reset"] = title_b2
            assert title_b2 == title_b0, f"Reset A ha interferito con Sessione B: '{title_b0}' -> '{title_b2}'"

        m4, e4 = _measure_action(page_a, fid, "Reset Sessione A senza impatto su Sessione B", _reset_a_verify_b, ce_a, h5_a, max_allowed_ms=8000.0)
        ms.append(m4); errs.extend(e4)

        isolation_details["isolated"] = (not errs) and ("Annuncio 2 di" in prog_a1)
        if not isolation_details["isolated"] and not errs:
            errs.append(f"Isolamento non confermato: progress Sessione A dopo voto = {prog_a1!r}")
    except Exception as exc:  # noqa: BLE001
        errs.append(f"Errore D0-2: {exc}")
        _save_anomaly_screenshot(page_a, fid, "session_a_error")
        _save_anomaly_screenshot(page_b, fid, "session_b_error")
    finally:
        ctx_a.close()
        ctx_b.close()

    return _summarize_flow(fid, "Isolamento multi-sessione tra 2 contesti browser indipendenti", 25, ms, errs), isolation_details


def run_d0_3(page: Page, base_url: str, ce: list[str], h5: list[str]) -> FlowResult:
    """D0-3: Flusso Core Digest (Espandi, Vota, Annulla, Salva, Rimanda, Cerca nuovi annunci ~1.5-2s)."""
    fid = "D0-3"
    ms, errs = [], []
    _ensure_at_gate(page, base_url)
    _reset_demo_from_anywhere(page, base_url)
    page.get_by_role("button", name="Entra").first.click()
    _wait_main_text(page, "Digest di oggi", timeout_ms=12000)
    _wait_streamlit_settled(page)
    page.locator(".junto-card-title").first.wait_for(state="visible", timeout=10000)

    first_title = _read_card_title(page)
    badge_loc = page.locator(".junto-badge")
    badge_loc.first.wait_for(state="visible", timeout=5000)
    first_badge = badge_loc.first.inner_text().strip()

    exp = page.get_by_text("Leggi la descrizione")
    if exp.count() > 0:
        m1, e1 = _measure_action(page, fid, "Espandi descrizione Digest", lambda: exp.first.click(), ce, h5)
        ms.append(m1); errs.extend(e1)

    def _rate_5():
        page.get_by_role("button", name=re.compile(r"\b5$")).first.click()
        _wait_main_text(page, "Annuncio 2 di", timeout_ms=8000)

    m2, e2 = _measure_action(
        page, fid, "Vota annuncio (5)",
        _rate_5,
        ce, h5, note=f"Prima card: {first_title[:35]} ({first_badge})",
    )
    ms.append(m2); errs.extend(e2)

    undo_btn = page.get_by_role("button", name="Annulla l'ultimo voto")
    undo_btn.first.wait_for(state="visible", timeout=5000)
    def _undo():
        undo_btn.first.click()
        _wait_main_text(page, "Annuncio 1 di", timeout_ms=8000)

    m3, e3 = _measure_action(page, fid, "Annulla ultimo voto", _undo, ce, h5)
    ms.append(m3); errs.extend(e3)

    save_btn = page.get_by_role("button", name=re.compile(r"\bSalva$"))
    if save_btn.count() > 0:
        m4, e4 = _measure_action(page, fid, "Salva annuncio", lambda: save_btn.first.click(), ce, h5)
        ms.append(m4); errs.extend(e4)

    skip_btn = page.get_by_role("button", name="Rimanda")
    if skip_btn.count() > 0:
        def _skip():
            skip_btn.first.click()
            _wait_main_text(page, "Annuncio 2 di", timeout_ms=8000)

        m5, e5 = _measure_action(page, fid, "Rimanda annuncio", _skip, ce, h5)
        ms.append(m5); errs.extend(e5)

    # Accortezza richiesta: attendere il completamento della simulazione di "Cerca nuovi annunci"
    # (~1.5-2s con barra di avanzamento) prima di navigare altrove.
    refresh_btn = page.get_by_role("button", name="Cerca nuovi annunci")
    if refresh_btn.count() > 0 and refresh_btn.first.is_enabled():
        m6, e6 = _measure_action(
            page, fid, "Cerca nuovi annunci (attesa simulazione completa)",
            lambda: refresh_btn.first.click(),
            ce, h5,
            max_allowed_ms=DEMO_REFRESH_MAX_MS,
            custom_wait=_wait_for_demo_refresh_completion,
            note="Atteso completamento barra simulazione (~1.65s + rerun)",
        )
        ms.append(m6); errs.extend(e6)
    else:
        errs.append("Pulsante 'Cerca nuovi annunci' non disponibile o disabilitato in demo.")

    return _summarize_flow(fid, "Core Digest: Espandi, Vota, Annulla, Salva, Rimanda, Cerca nuovi annunci", 20, ms, errs)


def run_d0_4(
    page: Page,
    base_url: str,
    ce: list[str],
    h5: list[str],
    visual_sink: list[dict] | None = None,
) -> FlowResult:
    """D0-4: Onboarding Wizard libero + avvisi trasparenza Demo vs Produzione + sintesi deterministica."""
    fid = "D0-4"
    ms, errs = [], []
    _ensure_at_gate(page, base_url)
    _reset_demo_from_anywhere(page, base_url)

    def _open_wizard():
        page.get_by_role("button", name="Crea").first.click()
        page.get_by_text("Catalogo dimostrativo ristretto").wait_for(timeout=8000)

    m1, e1 = _measure_action(page, fid, "Apri Wizard + verifica avviso catalogo ristretto", _open_wizard, ce, h5, max_allowed_ms=6000.0)
    ms.append(m1); errs.extend(e1)
    _record_passive_visual(page, visual_sink, "D0-4/wizard_step_a")

    def _step_a():
        inputs = page.locator('[data-testid="stTextInput"] input')
        inputs.nth(0).wait_for(state="visible", timeout=8000)
        inputs.nth(0).fill("Audit Demo Profile")
        inputs.nth(0).press("Tab")
        inputs.nth(1).fill("Data Engineer")
        inputs.nth(1).press("Tab")
        page.wait_for_timeout(350)
        _wait_streamlit_settled(page, timeout_ms=5000)
        page.get_by_role("button", name="Avanti →").first.click()
        page.get_by_role("heading", name="B. Competenze").wait_for(timeout=8000)

    m2, e2 = _measure_action(page, fid, "Wizard Step A (Identita')", _step_a, ce, h5)
    ms.append(m2); errs.extend(e2)

    def _step_b():
        inputs = page.locator('[data-testid="stTextInput"] input')
        inputs.nth(0).wait_for(state="visible", timeout=8000)
        inputs.nth(0).fill("Python, SQL, Spark, Airflow, Docker")
        inputs.nth(0).press("Tab")
        page.wait_for_timeout(350)
        _wait_streamlit_settled(page, timeout_ms=5000)
        page.get_by_role("button", name="Avanti →").first.click()
        page.get_by_role("heading", name="C. Preferenze lavorative").wait_for(timeout=8000)

    m3, e3 = _measure_action(page, fid, "Wizard Step B (Competenze)", _step_b, ce, h5)
    ms.append(m3); errs.extend(e3)

    def _step_c():
        page.get_by_role("button", name="Avanti →").first.click()
        page.get_by_role("heading", name="D. Filtri negativi").wait_for(timeout=8000)

    m4, e4 = _measure_action(page, fid, "Wizard Step C (Preferenze)", _step_c, ce, h5)
    ms.append(m4); errs.extend(e4)

    def _step_d():
        page.get_by_role("button", name="Completa onboarding →").first.click()
        page.get_by_role("button", name="Salva profilo e inizia").wait_for(timeout=6000)

    m5, e5 = _measure_action(page, fid, "Wizard Step D (Filtri negativi -> Riepilogo)", _step_d, ce, h5)
    ms.append(m5); errs.extend(e5)

    def _wait_wizard_save(p: Page) -> bool:
        saw_bar = False
        deadline = time.perf_counter() + (WIZARD_SAVE_MAX_MS / 1000.0)
        while time.perf_counter() < deadline:
            if p.locator('[role="progressbar"]').count() > 0:
                saw_bar = True
            if p.get_by_text("Il tuo profilo è pronto").count() > 0:
                break
            p.wait_for_timeout(150)
        p.get_by_text("Il tuo profilo è pronto").wait_for(timeout=5000)
        return saw_bar

    def _save_profile():
        page.get_by_role("button", name="Salva profilo e inizia").first.click()

    m6, e6 = _measure_action(
        page, fid, "Salva profilo (sintesi deterministica + e5-base)",
        _save_profile, ce, h5,
        max_allowed_ms=WIZARD_SAVE_MAX_MS,
        custom_wait=_wait_wizard_save,
    )
    ms.append(m6); errs.extend(e6)

    def _check_done_notice_and_open():
        assert page.get_by_text("DEMO VS PRODUZIONE").count() > 0, "Avviso DEMO VS PRODUZIONE assente a fine Wizard"
        assert page.get_by_text("modello deterministico").count() > 0, "Avviso modello deterministico assente a fine Wizard"
        page.get_by_role("button", name="Apri il Daily Digest →").first.click()
        _wait_main_text(page, "Digest di oggi", timeout_ms=10000)

    m7, e7 = _measure_action(page, fid, "Verifica avviso sintesi e apri Digest", _check_done_notice_and_open, ce, h5, max_allowed_ms=8000.0)
    ms.append(m7); errs.extend(e7)

    # Ripristina subito la demo per non lasciare il profilo fittizio nelle fasi successive
    _reset_demo_from_anywhere(page, base_url)
    return _summarize_flow(fid, "Onboarding Wizard libero, avvisi trasparenza e sintesi deterministica", 20, ms, errs)


def run_d0_5(
    page: Page,
    base_url: str,
    ce: list[str],
    h5: list[str],
    visual_sink: list[dict] | None = None,
) -> FlowResult:
    """D0-5: Navigazione completa (Salvati, Storico + pag, Impostazioni 3 tab, Statistiche, Profilo)."""
    fid = "D0-5"
    ms, errs = [], []
    _ensure_at_gate(page, base_url)
    page.get_by_role("button", name="Entra").first.click()
    _wait_main_text(page, "Digest di oggi", timeout_ms=12000)
    _wait_streamlit_settled(page)

    expected_headings = {
        "Salvati": "Salvati",
        "Storico": "Storico",
        "Impostazioni": "Impostazioni",
        "Statistiche": "Statistiche",
        "Profilo": "Sintesi del profilo",
    }
    for lbl in ("Salvati", "Storico", "Impostazioni", "Statistiche", "Profilo"):
        def _nav_and_wait(l=lbl):
            _click_sidebar_nav(page, l)
            _wait_main_text(page, expected_headings[l], timeout_ms=10000)

        m, e = _measure_action(page, fid, f"Apri {lbl}", _nav_and_wait, ce, h5)
        ms.append(m); errs.extend(e)
        _record_passive_visual(page, visual_sink, f"D0-5/{lbl.lower()}")
        if lbl == "Storico":
            more_btn = page.get_by_role("button", name="Mostra altre")
            if more_btn.count() > 0:
                mp, ep = _measure_action(page, fid, "Paginazione Storico", lambda: more_btn.first.click(), ce, h5)
                ms.append(mp); errs.extend(ep)
        elif lbl == "Impostazioni":
            for tab_name in ("Dati del profilo", "Nome", "Filtri del digest"):
                tab = page.get_by_role("tab", name=tab_name)
                if tab.count() > 0:
                    mt, et = _measure_action(page, fid, f"Tab {tab_name}", lambda t=tab: t.first.click(), ce, h5)
                    ms.append(mt); errs.extend(et)
                    _record_passive_visual(page, visual_sink, f"D0-5/impostazioni_{tab_name.lower().replace(' ', '_')}")
        elif lbl == "Profilo":
            def _check_profile_notice():
                assert page.get_by_text("DEMO VS PRODUZIONE").count() > 0, "Avviso DEMO VS PRODUZIONE assente in Profilo"
                assert page.get_by_text("modello deterministico").count() > 0, "Testo modello deterministico assente in Profilo"

            mpn, epn = _measure_action(page, fid, "Verifica callout Demo vs Produzione su Profilo", _check_profile_notice, ce, h5)
            ms.append(mpn); errs.extend(epn)

    return _summarize_flow(fid, "Navigazione & Persistenza: Salvati, Storico, Impostazioni, Statistiche, Profilo", 16, ms, errs)


def run_d0_6(page: Page, base_url: str, ce: list[str], h5: list[str]) -> FlowResult:
    """D0-6: Modifica stato utente -> 'Ripristina demo' dalla sidebar -> stato pulito al Gate."""
    fid = "D0-6"
    ms, errs = [], []
    _ensure_at_gate(page, base_url)
    page.get_by_role("button", name="Entra").first.click()
    _wait_streamlit_settled(page)

    initial_card = _read_card_title(page)

    def _mutate():
        rate = page.get_by_role("button", name=re.compile(r"\b4$"))
        if rate.count() > 0:
            rate.first.click()
            _wait_streamlit_settled(page)

    m1, e1 = _measure_action(page, fid, "Vota prima del reset", _mutate, ce, h5)
    ms.append(m1); errs.extend(e1)

    m2, e2 = _measure_action(
        page, fid, "Clic Ripristina demo (sidebar)",
        lambda: _reset_demo_from_anywhere(page, base_url),
        ce, h5, max_allowed_ms=6000.0,
    )
    ms.append(m2); errs.extend(e2)

    def _verify_clean():
        assert page.get_by_text("Chi sta cercando lavoro?").count() > 0, "Non tornato al Gate dopo Ripristina demo"
        assert page.get_by_text("Audit Demo Profile").count() == 0, "Profilo temporaneo ancora presente dopo reset"
        page.get_by_role("button", name="Entra").first.click()
        _wait_digest_ready(page, expected_prefix="Annuncio 1 di", timeout_ms=12000)
        prog = _read_progress_text(page)
        assert "Annuncio 1 di" in prog, f"Progress non azzerato dopo reset: {prog!r}"

    m3, e3 = _measure_action(page, fid, "Verifica digest ripristinato allo stato iniziale", _verify_clean, ce, h5, max_allowed_ms=8000.0)
    ms.append(m3); errs.extend(e3)

    return _summarize_flow(fid, "Reset demo da sidebar e ripristino stato iniziale", 12, ms, errs)


# ─── Audit JS WCAG 2.1 AA + Overflow + Em dash ───────────────────────────────

_WCAG_AND_OVERFLOW_JS = """
() => {
  function parseColor(str) {
    if (!str) return null;
    const m = str.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/i);
    if (!m) return null;
    return [parseInt(m[1], 10), parseInt(m[2], 10), parseInt(m[3], 10), m[4] === undefined ? 1 : parseFloat(m[4])];
  }
  function blend(fg, bg) {
    const a = fg[3];
    return [
      Math.round(fg[0] * a + bg[0] * (1 - a)),
      Math.round(fg[1] * a + bg[1] * (1 - a)),
      Math.round(fg[2] * a + bg[2] * (1 - a)),
      1
    ];
  }
  function lum(rgb) {
    const c = rgb.slice(0, 3).map(v => {
      const s = v / 255;
      return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  }
  function ratio(a, b) {
    const l1 = lum(a), l2 = lum(b);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  }
  function effectiveBg(el) {
    const stack = [];
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const bg = parseColor(getComputedStyle(cur).backgroundColor);
      if (bg && bg[3] > 0) stack.push(bg);
      cur = cur.parentElement;
    }
    let base = [245, 247, 252, 1]; // base chiara del tema Light Frosted Glass
    for (let i = stack.length - 1; i >= 0; i--) {
      base = blend(stack[i], base);
    }
    return base;
  }

  const targets = document.querySelectorAll(
    '.junto-gate-title, .junto-gate-sub, .junto-gate-name, .junto-gate-role, .junto-gate-phase, ' +
    '.junto-page-title, .junto-page-sub, .junto-kpi-label, .junto-kpi-value, ' +
    '.junto-progress-title, .junto-progress-pill, .junto-progress-foot, ' +
    '.junto-demo-pill, .junto-demo-callout-title, .junto-demo-callout p, ' +
    '.junto-demo-sidebar p, .junto-card-title, .junto-meta, .junto-meta-strip, .junto-badge, ' +
    '.junto-section-title, .junto-keypoints li, h1, h2, h3, [data-testid="stMetricValue"]'
  );
  const violations = [];
  let minContrast = 99;
  let checked = 0;

  for (const el of targets) {
    const rect = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    if (rect.width === 0 || rect.height === 0 || style.visibility === 'hidden' || style.display === 'none') continue;
    const txt = (el.innerText || '').trim();
    if (!txt) continue;
    const fg = parseColor(style.color);
    if (!fg) continue;
    const bg = effectiveBg(el);
    const compFg = fg[3] < 1 ? blend(fg, bg) : fg;
    const cr = ratio(compFg, bg);
    const fontSize = parseFloat(style.fontSize) || 14;
    const weight = parseInt(style.fontWeight, 10) || 400;
    const isLarge = fontSize >= 24 || (fontSize >= 18.66 && weight >= 700);
    const threshold = isLarge ? 3.0 : 4.5;
    checked += 1;
    if (cr < minContrast) minContrast = cr;
    if (cr < threshold) {
      violations.push({
        selector: el.className || el.tagName,
        text: txt.slice(0, 45),
        contrast: Math.round(cr * 100) / 100,
        threshold,
        fg: style.color,
        bg: `rgb(${bg[0]}, ${bg[1]}, ${bg[2]})`
      });
    }
  }

  const overflowX = Math.max(0, Math.round(document.documentElement.scrollWidth - window.innerWidth));
  const bodyText = document.body.innerText || '';
  const emDashCount = (bodyText.match(/\\u2014/g) || []).length;
  return {
    checked,
    minContrast: checked > 0 ? Math.round(minContrast * 100) / 100 : null,
    violations,
    scrollWidth: Math.round(document.documentElement.scrollWidth),
    innerWidth: Math.round(window.innerWidth),
    overflowX,
    emDashCount,
  };
}
"""


def run_d0_7(
    page: Page,
    base_url: str,
    ce: list[str],
    h5: list[str],
    visual_sink: list[dict] | None = None,
) -> tuple[FlowResult, list[dict]]:
    """D0-7: Audit WCAG 2.1 AA, overflow orizzontale e copy hygiene su 1280x800 e 390x844."""
    fid = "D0-7"
    ms, errs = [], []
    audit_rows: list[dict] = []

    for vp_name, vp in (("Desktop 1280x800", DESKTOP_VP), ("Mobile 390x844", MOBILE_VP)):
        page.set_viewport_size(vp)
        _ensure_at_gate(page, base_url)
        _reset_demo_from_anywhere(page, base_url)

        for label, nav_fn, ready_text in (
            ("Gate", lambda: None, "Chi sta cercando lavoro?"),
            ("Digest", lambda: (page.get_by_role("button", name="Entra").first.click(), _wait_streamlit_settled(page)), "Digest di oggi"),
            ("Profilo", lambda: _click_sidebar_nav(page, "Profilo"), "Sintesi del profilo"),
            ("Impostazioni", lambda: _click_sidebar_nav(page, "Impostazioni"), "Impostazioni"),
            ("Statistiche", lambda: _click_sidebar_nav(page, "Statistiche"), "Statistiche"),
        ):
            def _run_check(fn=nav_fn, lbl=label, vname=vp_name, rtxt=ready_text):
                fn()
                _wait_main_text(page, rtxt, timeout_ms=10000)
                _wait_streamlit_settled(page)
                # Su mobile, chiudi eventuali drawer sidebar aperti prima della misura overflow
                if vname.startswith("Mobile") and lbl != "Gate" and _is_sidebar_open(page):
                    close_btn = page.locator('[data-testid="stSidebarCollapseButton"] button, button[aria-label*="close" i]')
                    if close_btn.count() > 0 and close_btn.first.is_visible():
                        close_btn.first.click()
                        page.wait_for_timeout(250)
                data = page.evaluate(_WCAG_AND_OVERFLOW_JS)
                row = {"viewport": vname, "page": lbl, **data}
                audit_rows.append(row)
                issues_local = []
                if data["overflowX"] > 1:
                    issues_local.append(f"Overflow orizzontale +{data['overflowX']}px su {vname}/{lbl}")
                if data["violations"]:
                    top_v = data["violations"][0]
                    issues_local.append(
                        f"Contrasto WCAG {top_v['contrast']}:1 < {top_v['threshold']}:1 "
                        f"({top_v['text']!r}) su {vname}/{lbl}"
                    )
                if data["emDashCount"] > 0:
                    issues_local.append(f"Trovati {data['emDashCount']} em dash su {vname}/{lbl}")
                if issues_local:
                    _save_anomaly_screenshot(page, fid, f"{vname}_{lbl}")
                    raise AssertionError("; ".join(issues_local))

            m, e = _measure_action(page, fid, f"Audit {vp_name} / {label}", _run_check, ce, h5, max_allowed_ms=8000.0)
            ms.append(m); errs.extend(e)
            _record_passive_visual(page, visual_sink, f"D0-7/{vp_name.lower().replace(' ', '_')}/{label.lower()}")

    page.set_viewport_size(DESKTOP_VP)
    return _summarize_flow(fid, "Audit WCAG 2.1 AA, overflow e copy hygiene (1280x800 & 390x844)", 12, ms, errs), audit_rows


# ─── Stateful Monkey Fuzzer (con fix sidebar mobile dopo go_back) ────────────

def run_monkey_fuzzer(page: Page, base_url: str, ce: list[str], h5: list[str],
                      sequences: int = 12, actions_per_seq: int = 8) -> dict:
    rng = random.Random(42)
    nav_targets = ["Digest di oggi", "Salvati", "Storico", "Profilo", "Impostazioni", "Statistiche"]
    total_actions = 0
    warnings = 0
    failures: list[str] = []
    latencies: list[float] = []

    page.set_default_timeout(5000)
    for seq in range(1, sequences + 1):
        vp = DESKTOP_VP if seq % 2 == 1 else MOBILE_VP
        is_mobile = vp["width"] <= 500
        page.set_viewport_size(vp)
        _ensure_at_gate(page, base_url)
        page.get_by_role("button", name="Entra").first.click()
        page.locator('[data-testid="stSidebarNav"]').wait_for(state="attached", timeout=10000)
        _wait_streamlit_settled(page)

        for step in range(1, actions_per_seq + 1):
            total_actions += 1
            choice = rng.choice(["nav", "nav", "expander", "tab", "back", "switch"])
            t0 = time.perf_counter()
            try:
                if choice == "nav":
                    _click_sidebar_nav(page, rng.choice(nav_targets))
                elif choice == "expander":
                    _close_sidebar_if_mobile(page)
                    exps = page.locator('[data-testid="stExpander"] summary')
                    if exps.count() > 0 and exps.first.is_visible():
                        exps.first.click()
                    else:
                        _click_sidebar_nav(page, rng.choice(nav_targets))
                elif choice == "tab":
                    _close_sidebar_if_mobile(page)
                    tabs = page.get_by_role("tab")
                    if tabs.count() > 0 and tabs.first.is_visible():
                        tabs.nth(rng.randrange(tabs.count())).click()
                    else:
                        _click_sidebar_nav(page, rng.choice(nav_targets))
                elif choice == "back":
                    try:
                        page.go_back(wait_until="commit", timeout=4000)
                    except Exception:
                        pass
                    page.wait_for_timeout(450)
                    _wait_streamlit_settled(page, timeout_ms=8000)
                    _dismiss_page_not_found_modal(page)
                    # Gestione post go_back su mobile (390x844):
                    # se si e' tornati su URL valido ma la sidebar e' collassata, riaprire il toggle
                    if page.locator('[data-testid="stSidebarNav"]').count() == 0:
                        if page.get_by_role("button", name="Entra").count() == 0:
                            _ensure_at_gate(page, base_url)
                        page.get_by_role("button", name="Entra").first.click()
                        page.locator('[data-testid="stSidebarNav"]').wait_for(state="attached", timeout=8000)
                        _wait_streamlit_settled(page)
                    if is_mobile:
                        _open_sidebar_if_needed(page, retries=3)
                    ce.clear()
                    h5.clear()
                elif choice == "switch":
                    _dismiss_page_not_found_modal(page)
                    _open_sidebar_if_needed(page, retries=3)
                    sw = page.get_by_role("button", name="Cambia profilo")
                    if sw.count() > 0 and sw.first.is_visible():
                        sw.first.click()
                        _wait_streamlit_settled(page)
                        ent = page.get_by_role("button", name="Entra")
                        if ent.count() > 0:
                            ent.first.click()
                            page.locator('[data-testid="stSidebarNav"]').wait_for(state="attached", timeout=8000)
                _wait_streamlit_settled(page)
            except Exception as exc:  # noqa: BLE001
                _save_anomaly_screenshot(page, f"MONKEY_S{seq}", f"step{step}_{choice}")
                failures.append(f"Seq {seq} step {step} ({choice}, {'mobile' if is_mobile else 'desktop'}): {exc}")
                continue

            dt = round((time.perf_counter() - t0) * 1000.0, 1)
            latencies.append(dt)
            if dt > FAIL_MS:
                failures.append(f"Seq {seq} step {step} ({choice}) latency {dt}ms > {FAIL_MS}ms")
            elif dt > WARN_MS:
                warnings += 1
            errs = _check_sensors(page, ce, h5, f"MONKEY_S{seq}", f"step{step}_{choice}")
            failures.extend(errs)

    page.set_default_timeout(30000)
    return {
        "sequences": sequences,
        "actions_executed": total_actions,
        "warnings_over_1500ms": warnings,
        "failures": failures,
        "avg_ms": round(sum(latencies) / max(len(latencies), 1), 1),
        "max_ms": max(latencies, default=0.0),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--sequences", type=int, default=12)
    parser.add_argument("--actions", type=int, default=8)
    parser.add_argument("--strict-visual", action="store_true", help="Rende bloccanti anche le violazioni critiche dei sensori visivi passivi")
    args = parser.parse_args()

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)

    pq: list[tuple[int, str]] = []
    for crit, fid, _, _ in DEMO_STATE_GRAPH:
        heapq.heappush(pq, (-crit, fid))

    results: list[FlowResult] = []
    isolation_details: dict = {}
    wcag_rows: list[dict] = []
    visual_checkpoints: list[dict] = []
    console_errors: list[str] = []
    http_5xx: list[str] = []

    with sync_playwright() as pw:
        print("Launching browser...", flush=True)
        browser = _launch_browser(pw)
        print("Browser launched.", flush=True)
        context = browser.new_context(viewport=DESKTOP_VP)
        page = context.new_page()
        _attach_listeners(page, console_errors, http_5xx)

        while pq:
            _, fid = heapq.heappop(pq)
            print(f"[START] {fid}", flush=True)
            try:
                if fid == "D0-1":
                    res = run_d0_1(page, args.url, console_errors, http_5xx, visual_sink=visual_checkpoints)
                elif fid == "D0-2":
                    res, isolation_details = run_d0_2(browser, args.url)
                elif fid == "D0-3":
                    res = run_d0_3(page, args.url, console_errors, http_5xx)
                elif fid == "D0-4":
                    res = run_d0_4(page, args.url, console_errors, http_5xx, visual_sink=visual_checkpoints)
                elif fid == "D0-5":
                    res = run_d0_5(page, args.url, console_errors, http_5xx, visual_sink=visual_checkpoints)
                elif fid == "D0-6":
                    res = run_d0_6(page, args.url, console_errors, http_5xx)
                elif fid == "D0-7":
                    res, wcag_rows = run_d0_7(page, args.url, console_errors, http_5xx, visual_sink=visual_checkpoints)
                else:
                    raise ValueError(f"Flusso sconosciuto: {fid}")
            except Exception as exc:  # noqa: BLE001
                _save_anomaly_screenshot(page, fid, "uncaught")
                crit = next(c for c, f, _, _ in DEMO_STATE_GRAPH if f == fid)
                res = _summarize_flow(fid, fid, crit, [], [f"Uncaught error in {fid}: {exc}"])
            results.append(res)
            print(f"[{res.status}] {res.id} (crit={res.criticality_index}) avg={res.avg_ms}ms max={res.max_ms}ms errors={len(res.errors)}", flush=True)
            for meas in res.measurements:
                print(f"    - [{meas.status}] {meas.step}: {meas.response_time_ms}ms (progress={meas.has_progress})", flush=True)
            for err_msg in res.errors:
                print(f"    -> {err_msg}", flush=True)

        print(f"[START] MONKEY ({args.sequences} seq x {args.actions} actions)", flush=True)
        monkey = run_monkey_fuzzer(page, args.url, console_errors, http_5xx,
                                   sequences=args.sequences, actions_per_seq=args.actions)
        print(f"[MONKEY] {monkey['actions_executed']} actions | avg={monkey['avg_ms']}ms | max={monkey['max_ms']}ms | failures={len(monkey['failures'])}", flush=True)
        for fail_msg in monkey["failures"][:10]:
            print(f"    -> {fail_msg}", flush=True)
        browser.close()

    visual_critical = sum(c["critical_count"] for c in visual_checkpoints)
    visual_warning = sum(c["warning_count"] for c in visual_checkpoints)
    visual_summary = {
        "checkpoints_total": len(visual_checkpoints),
        "critical_count": visual_critical,
        "warning_count": visual_warning,
        "status": "PASS" if visual_critical == 0 else "FAIL",
        "checkpoints": visual_checkpoints,
    }
    print(
        f"[VISUAL-PASSIVE] status={visual_summary['status']} checkpoints={visual_summary['checkpoints_total']} "
        f"critical={visual_critical} warning={visual_warning}",
        flush=True,
    )

    report = {
        "mode": "demo",
        "url": args.url,
        "flows": [asdict(r) for r in results],
        "isolation": isolation_details,
        "wcag_overflow": wcag_rows,
        "visual_invariants": visual_summary,
        "monkey": monkey,
    }
    out_path = ARTIFACTS_DIR / "demo_uat_results.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    any_fail = any(r.status == "FAIL" for r in results) or len(monkey["failures"]) > 0
    if args.strict_visual and visual_critical > 0:
        any_fail = True
    return 1 if any_fail else 0


if __name__ == "__main__":
    sys.exit(main())
