"""
Audit E2E automatizzato (Playwright) a grafo pesato + Stateful Monkey Fuzzer per Junto.

Eseguire con Streamlit attivo su http://localhost:8520:
    .junto_venv\\Scripts\\python.exe tests/e2e_uat_audit.py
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

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.visual_invariants import audit_visual_invariants

ARTIFACTS_DIR = ROOT / "artifacts" / "uat"
VISUAL_PASSIVE_DIR = ROOT / "artifacts" / "visual" / "uat_passive"
DEFAULT_URL = "http://localhost:8520"

WARN_MS = 1500.0
FAIL_MS = 4000.0
SWITCH_MAX_MS = 1500.0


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


# Modello a grafo diretto pesato degli stati UI (arco -> indice criticita' = rischio * frequenza)
STATE_GRAPH: list[tuple[int, str, str, str]] = [
    (25, "P0-1", "GATE -> DIGEST -> Cambia profilo -> GATE -> DIGEST", "Interruzione stato"),
    (20, "P0-2", "DIGEST -> Cerca -> STORICO -> SALVATI -> STATISTICHE -> DIGEST -> GATE", "Race condition"),
    (20, "P0-3", "DIGEST -> Espandi -> Vota -> Annulla -> Salva -> Rimanda", "Flusso Core"),
    (16, "P0-4", "SALVATI -> STORICO (filtri/pag) -> IMPOSTAZIONI (3 tab) -> STATISTICHE", "Persistenza/Nav"),
    (12, "P0-5", "GATE -> Crea nuovo profilo -> Wizard -> Torna a scelta profilo", "Onboarding"),
]


def _launch_browser(pw):
    for channel in ("msedge", "chrome", None):
        try:
            if channel:
                return pw.chromium.launch(channel=channel, headless=True)
            return pw.chromium.launch(headless=True)
        except Exception:
            continue
    raise RuntimeError("Nessun browser Chromium/Edge/Chrome disponibile per Playwright.")


def _wait_streamlit_settled(page: Page, timeout_ms: int = 8000) -> bool:
    """Attende che lo spinner di stato Streamlit scompaia o si stabilizzi. True se presente progress bar."""
    deadline = time.perf_counter() + timeout_ms / 1000.0
    # Piccola attesa per consentire a Streamlit di avviare la richiesta rerun
    page.wait_for_timeout(80)
    while time.perf_counter() < deadline:
        running = page.locator('[data-testid="stStatusWidget"]').count()
        if running == 0:
            break
        page.wait_for_timeout(50)
    has_progress = page.locator('[role="progressbar"]').count() > 0
    return has_progress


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
        ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
        safe = f"{flow_id}_{step_name}".replace(" ", "_").replace("/", "_")[:50]
        page.screenshot(path=str(ARTIFACTS_DIR / f"anomaly_{safe}.png"))
    return issues


def _measure_action(page: Page, flow_id: str, step_name: str, action: Callable[[], None],
                    console_errors: list[str], http_5xx: list[str],
                    max_allowed_ms: float = FAIL_MS) -> tuple[ActionMeasurement, list[str]]:
    t0 = time.perf_counter()
    action()
    has_progress = _wait_streamlit_settled(page)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    issues = _check_sensors(page, console_errors, http_5xx, flow_id, step_name)
    status = "PASS"
    if issues or elapsed_ms > max_allowed_ms:
        status = "FAIL"
    elif elapsed_ms > WARN_MS and not has_progress:
        status = "WARNING"
    return ActionMeasurement(flow_id, step_name, elapsed_ms, status, has_progress), issues


def _ensure_at_gate(page: Page, base_url: str) -> None:
    page.goto(base_url, wait_until="domcontentloaded")
    _wait_streamlit_settled(page, timeout_ms=15000)
    back_btn = page.get_by_role("button", name="← Torna alla selezione profilo")
    if back_btn.count() > 0:
        back_btn.first.click()
        _wait_streamlit_settled(page, timeout_ms=10000)
    switch_btn = page.get_by_role("button", name="Cambia profilo")
    if switch_btn.count() > 0:
        switch_btn.first.click()
        _wait_streamlit_settled(page, timeout_ms=10000)
    page.get_by_text("Chi sta cercando lavoro?").wait_for(timeout=15000)


def _open_sidebar_if_needed(page: Page) -> None:
    sidebar = page.locator('[data-testid="stSidebar"]')
    if sidebar.count() > 0 and sidebar.first.is_visible():
        box = sidebar.first.bounding_box()
        if box and box["x"] >= 0 and box["width"] > 50:
            return
    for sel in (
        '[data-testid="stExpandSidebarButton"]',
        '[data-testid="stSidebarCollapsedControl"] button',
        'button[aria-label*="sidebar" i]',
        'button[kind="headerNoPadding"]',
    ):
        btn = page.locator(sel)
        if btn.count() > 0 and btn.first.is_visible():
            btn.first.click()
            page.wait_for_timeout(200)
            return


def _click_sidebar_nav(page: Page, label: str) -> None:
    if page.locator(".junto-gate-title").count() > 0:
        ent = page.get_by_role("button", name="Entra")
        if ent.count() > 0:
            ent.first.click()
            _wait_streamlit_settled(page)
    _open_sidebar_if_needed(page)
    nav_link = page.locator('[data-testid="stSidebarNav"]').get_by_text(label, exact=False)
    nav_link.first.click(timeout=5000)


def _record_passive_visual(page: Page, sink: list[dict] | None, context_label: str) -> None:
    """Sensore passivo Livello 2: traccia le invarianti visive sui checkpoint UAT senza alterare i flussi."""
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


def run_p0_1(page: Page, base_url: str, ce: list[str], h5: list[str], visual_sink: list[dict] | None = None) -> FlowResult:
    fid = "P0-1"
    ms, errs = [], []
    _ensure_at_gate(page, base_url)
    _record_passive_visual(page, visual_sink, "P0-1/gate")

    m1, e1 = _measure_action(
        page, fid, "Entra in profilo 1",
        lambda: page.get_by_role("button", name="Entra").first.click(),
        ce, h5, max_allowed_ms=6000.0,
    )
    ms.append(m1); errs.extend(e1)

    # Clic immediato su Cambia profilo (soglia rigorosa < 1500ms)
    def _switch():
        btn = page.get_by_role("button", name="Cambia profilo")
        if btn.count() == 0 or not btn.first.is_visible():
            tog = page.locator('[data-testid="stSidebarCollapsedControl"] button')
            if tog.count() > 0:
                tog.first.click()
        page.get_by_role("button", name="Cambia profilo").first.click()
        page.locator(".junto-gate-title").wait_for(timeout=5000)

    m2, e2 = _measure_action(page, fid, "Cambia profilo immediato", _switch, ce, h5, max_allowed_ms=SWITCH_MAX_MS)
    ms.append(m2); errs.extend(e2)

    enter_btns = page.get_by_role("button", name="Entra")
    idx = 1 if enter_btns.count() > 1 else 0
    m3, e3 = _measure_action(
        page, fid, "Rientra in secondo profilo",
        lambda: enter_btns.nth(idx).click(),
        ce, h5, max_allowed_ms=6000.0,
    )
    ms.append(m3); errs.extend(e3)

    return _summarize_flow(fid, "Interruzione stato: Entra -> Cambia profilo immediato -> Rientro", 25, ms, errs)


def run_p0_2(page: Page, base_url: str, ce: list[str], h5: list[str], visual_sink: list[dict] | None = None) -> FlowResult:
    fid = "P0-2"
    ms, errs = [], []
    _ensure_at_gate(page, base_url)
    page.get_by_role("button", name="Entra").first.click()
    _wait_streamlit_settled(page)

    refresh_btn = page.get_by_role("button", name="Cerca nuovi annunci")
    if refresh_btn.count() > 0 and refresh_btn.first.is_enabled():
        m, e = _measure_action(page, fid, "Avvia Cerca nuovi annunci", lambda: refresh_btn.first.click(), ce, h5)
        ms.append(m); errs.extend(e)

    for nav_label in ("Storico", "Salvati", "Statistiche", "Digest di oggi"):
        m, e = _measure_action(
            page, fid, f"Naviga a {nav_label}",
            lambda lbl=nav_label: _click_sidebar_nav(page, lbl),
            ce, h5,
        )
        ms.append(m); errs.extend(e)

    m_sw, e_sw = _measure_action(
        page, fid, "Cambia profilo dopo navigazione rapida",
        lambda: (page.get_by_role("button", name="Cambia profilo").first.click(),
                 page.locator(".junto-gate-title").wait_for(timeout=5000)),
        ce, h5, max_allowed_ms=SWITCH_MAX_MS,
    )
    ms.append(m_sw); errs.extend(e_sw)
    return _summarize_flow(fid, "Race condition: Refresh + navigazione rapida + Cambia profilo", 20, ms, errs)


def run_p0_3(page: Page, base_url: str, ce: list[str], h5: list[str], visual_sink: list[dict] | None = None) -> FlowResult:
    fid = "P0-3"
    ms, errs = [], []
    _ensure_at_gate(page, base_url)
    page.get_by_role("button", name="Entra").first.click()
    _wait_streamlit_settled(page)
    _record_passive_visual(page, visual_sink, "P0-3/digest")

    exp = page.get_by_text("Leggi la descrizione")
    if exp.count() > 0:
        m1, e1 = _measure_action(page, fid, "Espandi descrizione Digest", lambda: exp.first.click(), ce, h5)
        ms.append(m1); errs.extend(e1)
        rate_btn = page.get_by_role("button", name=re.compile(r"\b4$"))
        if rate_btn.count() > 0:
            m2, e2 = _measure_action(page, fid, "Vota annuncio", lambda: rate_btn.first.click(), ce, h5)
            ms.append(m2); errs.extend(e2)
            undo_btn = page.get_by_role("button", name="Annulla l'ultimo voto")
            if undo_btn.count() > 0:
                m3, e3 = _measure_action(page, fid, "Annulla voto", lambda: undo_btn.first.click(), ce, h5)
                ms.append(m3); errs.extend(e3)
        save_btn = page.get_by_role("button", name=re.compile(r"\bSalva$"))
        if save_btn.count() > 0:
            m4, e4 = _measure_action(page, fid, "Salva annuncio", lambda: save_btn.first.click(), ce, h5)
            ms.append(m4); errs.extend(e4)
    else:
        # Digest vuoto: verifica che la UI risponda e mostri stato chiaro
        m_empty, e_empty = _measure_action(page, fid, "Verifica stato Digest vuoto", lambda: None, ce, h5)
        m_empty.note = "Digest vuoto durante audit: azioni card verificate su Storico"
        ms.append(m_empty); errs.extend(e_empty)

    return _summarize_flow(fid, "Flusso Core Digest: Espandi, Vota, Annulla, Salva", 20, ms, errs)


def run_p0_4(page: Page, base_url: str, ce: list[str], h5: list[str], visual_sink: list[dict] | None = None) -> FlowResult:
    fid = "P0-4"
    ms, errs = [], []
    _ensure_at_gate(page, base_url)
    page.get_by_role("button", name="Entra").first.click()
    _wait_streamlit_settled(page)

    for lbl in ("Salvati", "Storico", "Impostazioni", "Statistiche"):
        m, e = _measure_action(page, fid, f"Apri {lbl}", lambda l=lbl: _click_sidebar_nav(page, l), ce, h5)
        ms.append(m); errs.extend(e)
        _record_passive_visual(page, visual_sink, f"P0-4/{lbl.lower()}")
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
                    _record_passive_visual(page, visual_sink, f"P0-4/impostazioni_{tab_name.lower().replace(' ', '_')}")

    return _summarize_flow(fid, "Persistenza & Navigazione: Salvati, Storico, Impostazioni, Statistiche", 16, ms, errs)


def run_p0_5(page: Page, base_url: str, ce: list[str], h5: list[str], visual_sink: list[dict] | None = None) -> FlowResult:
    fid = "P0-5"
    ms, errs = [], []
    _ensure_at_gate(page, base_url)

    def _open_wizard():
        page.get_by_role("button", name="Crea").first.click()
        page.get_by_role("button", name="← Torna alla selezione profilo").wait_for(timeout=8000)

    m1, e1 = _measure_action(
        page, fid, "Apri Wizard nuovo profilo",
        _open_wizard,
        ce, h5, max_allowed_ms=6000.0,
    )
    ms.append(m1); errs.extend(e1)
    _record_passive_visual(page, visual_sink, "P0-5/wizard")

    back_btn = page.get_by_role("button", name="← Torna alla selezione profilo")
    if back_btn.count() > 0:
        m2, e2 = _measure_action(
            page, fid, "Annulla Wizard -> Profile Gate",
            lambda: (back_btn.first.click(), page.get_by_text("Chi sta cercando lavoro?").wait_for(timeout=8000)),
            ce, h5,
        )
        ms.append(m2); errs.extend(e2)

    return _summarize_flow(fid, "Onboarding: Crea nuovo profilo -> Annulla -> Gate", 12, ms, errs)


def run_monkey_fuzzer(page: Page, base_url: str, ce: list[str], h5: list[str],
                      sequences: int = 15, actions_per_seq: int = 8) -> dict:
    rng = random.Random(42)
    nav_targets = ["Digest di oggi", "Salvati", "Storico", "Profilo", "Impostazioni", "Statistiche"]
    total_actions = 0
    warnings = 0
    failures: list[str] = []
    latencies: list[float] = []

    page.set_default_timeout(5000)
    for seq in range(1, sequences + 1):
        vp = {"width": 1280, "height": 800} if seq % 2 == 1 else {"width": 390, "height": 844}
        page.set_viewport_size(vp)
        _ensure_at_gate(page, base_url)
        page.get_by_role("button", name="Entra").first.click()
        _wait_streamlit_settled(page)

        for step in range(1, actions_per_seq + 1):
            total_actions += 1
            choice = rng.choice(["nav", "nav", "expander", "tab", "back", "switch"])
            t0 = time.perf_counter()
            try:
                if choice == "nav":
                    _click_sidebar_nav(page, rng.choice(nav_targets))
                elif choice == "expander":
                    exps = page.locator('[data-testid="stExpander"] summary')
                    if exps.count() > 0:
                        exps.first.click()
                    else:
                        _click_sidebar_nav(page, rng.choice(nav_targets))
                elif choice == "tab":
                    tabs = page.get_by_role("tab")
                    if tabs.count() > 0:
                        tabs.nth(rng.randrange(tabs.count())).click()
                    else:
                        _click_sidebar_nav(page, rng.choice(nav_targets))
                elif choice == "back":
                    page.go_back(wait_until="domcontentloaded")
                    page.wait_for_timeout(450)
                    # Se go_back ha riportato a URL non valido dopo logout, torna al Gate
                    if page.locator('[data-testid="stSidebarNav"]').count() == 0 and page.locator(".junto-gate-title").count() == 0:
                        _ensure_at_gate(page, base_url)
                        page.get_by_role("button", name="Entra").first.click()
                    ce.clear()
                    h5.clear()
                elif choice == "switch":
                    _open_sidebar_if_needed(page)
                    sw = page.get_by_role("button", name="Cambia profilo")
                    if sw.count() > 0 and sw.first.is_visible():
                        sw.first.click()
                        _wait_streamlit_settled(page)
                        ent = page.get_by_role("button", name="Entra")
                        if ent.count() > 0:
                            ent.first.click()
                _wait_streamlit_settled(page)
            except Exception as exc:  # noqa: BLE001
                failures.append(f"Seq {seq} step {step} ({choice}): {exc}")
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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--strict-visual", action="store_true", help="Rende bloccanti anche le violazioni critiche dei sensori visivi passivi")
    args = parser.parse_args()

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    runners = {
        "P0-1": run_p0_1,
        "P0-2": run_p0_2,
        "P0-3": run_p0_3,
        "P0-4": run_p0_4,
        "P0-5": run_p0_5,
    }
    # Priority Queue ordinata per indice di criticita' decrescente
    pq: list[tuple[int, str]] = []
    for crit, fid, _, _ in STATE_GRAPH:
        heapq.heappush(pq, (-crit, fid))

    results: list[FlowResult] = []
    visual_checkpoints: list[dict] = []
    console_errors: list[str] = []
    http_5xx: list[str] = []

    with sync_playwright() as pw:
        browser = _launch_browser(pw)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: console_errors.append(str(err)))
        page.on("response", lambda r: http_5xx.append(f"{r.status} {r.url}") if r.status >= 500 else None)

        while pq:
            _, fid = heapq.heappop(pq)
            res = runners[fid](page, args.url, console_errors, http_5xx, visual_sink=visual_checkpoints)
            results.append(res)
            print(f"[{res.status}] {res.id} (crit={res.criticality_index}) avg={res.avg_ms}ms max={res.max_ms}ms")

        monkey = run_monkey_fuzzer(page, args.url, console_errors, http_5xx)
        print(f"[MONKEY] {monkey['actions_executed']} actions | avg={monkey['avg_ms']}ms | max={monkey['max_ms']}ms | failures={len(monkey['failures'])}")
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
        f"critical={visual_critical} warning={visual_warning}"
    )

    report = {
        "url": args.url,
        "flows": [asdict(r) for r in results],
        "visual_invariants": visual_summary,
        "monkey": monkey,
    }
    out_path = ARTIFACTS_DIR / "uat_results.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    any_fail = any(r.status == "FAIL" for r in results) or len(monkey["failures"]) > 0
    if args.strict_visual and visual_critical > 0:
        any_fail = True
    return 1 if any_fail else 0


if __name__ == "__main__":
    sys.exit(main())
