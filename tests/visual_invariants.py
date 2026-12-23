"""
Motore condiviso di verifica delle invarianti visive sul DOM (Playwright + JS).

Usato sia dal Livello 1 (tests/e2e_visual_components.py sul catalogo isolato)
sia dal Livello 2 (sensori passivi in tests/e2e_demo_audit.py e tests/e2e_uat_audit.py).

Documentazione metodologica: docs/testing/VISUAL_INVARIANTS_METHODOLOGY.md
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
import re
from typing import Any

from playwright.sync_api import Page

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VISUAL_ARTIFACTS_DIR = ROOT / "artifacts" / "visual"


@dataclass
class VisualAnomaly:
    rule_id: str
    severity: str  # "critical" | "warning"
    selector: str
    element_text: str
    viewport: str
    context: str
    details_px: dict[str, Any] = field(default_factory=dict)
    screenshot_path: str | None = None


@dataclass
class VisualAuditResult:
    context: str
    viewport: str
    elements_checked: int
    critical_count: int
    warning_count: int
    anomalies: list[VisualAnomaly] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "context": self.context,
            "viewport": self.viewport,
            "elements_checked": self.elements_checked,
            "critical_count": self.critical_count,
            "warning_count": self.warning_count,
            "anomalies": [asdict(a) for a in self.anomalies],
        }


_VISUAL_INVARIANTS_JS = r"""
(params) => {
  const scopeSelector = params.scopeSelector || null;
  const root = scopeSelector ? document.querySelector(scopeSelector) : document;
  if (!root) {
    return {
      elements_checked: 0,
      viewport: `${window.innerWidth}x${window.innerHeight}`,
      anomalies: [],
    };
  }

  const TOL_CONTAIN = 2.0;
  const TOL_OVERLAP = 2.0;
  const TOL_TRUNC_X = 2.0;
  const TOL_TRUNC_Y = 3.0;
  const TOL_ALIGN_H = 6.0;
  const vpW = window.innerWidth;
  const vpH = window.innerHeight;
  const vpStr = `${vpW}x${vpH}`;
  const anomalies = [];
  const seenKeys = new Set();
  let elementsChecked = 0;

  function round1(v) {
    return Math.round(v * 10) / 10;
  }

  function buildSelector(el) {
    if (!el || el.nodeType !== 1) return '';
    const testid = el.getAttribute('data-testid');
    const baseweb = el.getAttribute('data-baseweb');
    const role = el.getAttribute('role');
    const tag = el.tagName.toLowerCase();
    let selfPart = tag;
    if (testid) selfPart = `[data-testid="${testid}"]`;
    else if (baseweb) selfPart = `[data-baseweb="${baseweb}"]`;
    else if (role) selfPart = `${tag}[role="${role}"]`;
    else if (el.classList && el.classList.length > 0) {
      const cls = Array.from(el.classList).filter(c => c.startsWith('junto-') || c.startsWith('st-key-')).slice(0, 2);
      if (cls.length) selfPart = `${tag}.${cls.join('.')}`;
    }
    const parentWidget = el.parentElement
      ? el.parentElement.closest('[data-testid^="st"], [data-baseweb="select"], [data-baseweb="input"], [data-baseweb="textarea"], .st-key-digest_progress_box')
      : null;
    if (parentWidget && parentWidget !== el) {
      const pTest = parentWidget.getAttribute('data-testid');
      const pBw = parentWidget.getAttribute('data-baseweb');
      const pPart = pTest ? `[data-testid="${pTest}"]` : (pBw ? `[data-baseweb="${pBw}"]` : '');
      if (pPart && pPart !== selfPart) return `${pPart} ${selfPart}`;
    }
    return selfPart;
  }

  function cleanText(el) {
    if (!el) return '';
    const txt = (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '').trim();
    return txt.replace(/\s+/g, ' ').slice(0, 60);
  }

  function rectObj(r) {
    return {
      x: round1(r.left),
      y: round1(r.top),
      width: round1(r.width),
      height: round1(r.height),
    };
  }

  function isSrOnly(el, style) {
    if (!el || !style) return false;
    if (style.clip === 'rect(0px, 0px, 0px, 0px)' || style.clipPath === 'inset(50%)') return true;
    const r = el.getBoundingClientRect();
    if (r.width <= 1.5 && r.height <= 1.5 && style.overflow === 'hidden') return true;
    return false;
  }

  function isVisible(el) {
    if (!el || el.nodeType !== 1) return false;
    const style = getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden' || parseFloat(style.opacity) === 0) return false;
    if (isSrOnly(el, style)) return false;
    const r = el.getBoundingClientRect();
    if (r.width <= 1 || r.height <= 1) return false;
    // Ignora sidebar collassata fuori schermo
    if (r.right <= 0 || r.left >= vpW + 20) return false;
    const sidebar = el.closest('[data-testid="stSidebar"]');
    if (sidebar && sidebar.getAttribute('aria-expanded') === 'false') return false;
    return true;
  }

  function isInPopover(el) {
    return Boolean(el.closest('[data-baseweb="popover"], [role="listbox"], [data-testid="stTooltipContent"]'));
  }

  function pushAnomaly(ruleId, severity, el, detailsPx, customRect) {
    const r = customRect || (el ? el.getBoundingClientRect() : null);
    const sel = el ? buildSelector(el) : 'document';
    const txt = el ? cleanText(el) : '';
    const key = `${ruleId}|${sel}|${txt}|${r ? Math.round(r.left / 4) : 0}|${r ? Math.round(r.top / 4) : 0}|${detailsPx.kind || detailsPx.side || ''}`;
    if (seenKeys.has(key)) return;
    seenKeys.add(key);
    anomalies.push({
      rule_id: ruleId,
      severity,
      selector: sel,
      element_text: txt,
      viewport: vpStr,
      details_px: detailsPx,
      rect: r ? rectObj(r) : null,
    });
  }

  function intersectArea(a, b) {
    const dx = Math.min(a.right, b.right) - Math.max(a.left, b.left);
    const dy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
    return { dx, dy };
  }

  // ── 1. INV-PAGE-OVERFLOW ──────────────────────────────────────────────────
  const docOverflowX = Math.max(0, document.documentElement.scrollWidth - vpW);
  if (docOverflowX > 1.0) {
    pushAnomaly('INV-PAGE-OVERFLOW', 'critical', document.documentElement, {
      kind: 'document_overflow_x',
      scrollWidth: Math.round(document.documentElement.scrollWidth),
      innerWidth: vpW,
      overflow_x_px: round1(docOverflowX),
    }, { left: 0, top: 0, width: vpW, height: Math.min(vpH, 320) });
  }

  // ── 2. INV-CONTAINMENT ────────────────────────────────────────────────────
  const containmentSelectors = [
    '[data-baseweb="select"]',
    '[data-baseweb="input"]',
    '[data-baseweb="textarea"]',
    '[data-baseweb="tag"]',
    '[data-testid="stBaseButton-primary"]',
    '[data-testid="stBaseButton-secondary"]',
    'button[role="tab"]',
    '[data-testid="stExpander"] summary',
  ];
  const containers = root.querySelectorAll(containmentSelectors.join(','));
  for (const container of containers) {
    if (!isVisible(container) || isInPopover(container)) continue;
    const cStyle = getComputedStyle(container);
    // Se il contenitore prevede scroll orizzontale intenzionale, salta il check X
    const allowScrollX = cStyle.overflowX === 'auto' || cStyle.overflowX === 'scroll';
    const allowScrollY = cStyle.overflowY === 'auto' || cStyle.overflowY === 'scroll';
    // Per [data-baseweb="select"], verifica contro il box bordato effettivo (primo figlio div se presente)
    let boxEl = container;
    if (container.getAttribute('data-baseweb') === 'select') {
      const innerBox = container.querySelector(':scope > div');
      if (innerBox && isVisible(innerBox)) boxEl = innerBox;
    }
    const pRect = boxEl.getBoundingClientRect();
    elementsChecked += 1;

    const children = boxEl.querySelectorAll('[data-baseweb="tag"], svg, input, textarea, button, span, p');
    for (const child of children) {
      if (child === boxEl || !isVisible(child) || isInPopover(child)) continue;
      // Ignora input combobox di misura o hidden spacer interni
      if (child.tagName === 'INPUT' && child.getBoundingClientRect().width <= 3) continue;
      const chStyle = getComputedStyle(child);
      if (chStyle.position === 'fixed') continue;
      const chRect = child.getBoundingClientRect();

      const outLeft = !allowScrollX ? (pRect.left - chRect.left) : 0;
      const outRight = !allowScrollX ? (chRect.right - pRect.right) : 0;
      const outTop = !allowScrollY ? (pRect.top - chRect.top) : 0;
      const outBottom = !allowScrollY ? (chRect.bottom - pRect.bottom) : 0;
      const maxOut = Math.max(outLeft, outRight, outTop, outBottom);

      if (maxOut > TOL_CONTAIN) {
        const side = outRight === maxOut ? 'right'
          : outBottom === maxOut ? 'bottom'
          : outLeft === maxOut ? 'left' : 'top';
        pushAnomaly('INV-CONTAINMENT', 'critical', container, {
          kind: 'child_overflow',
          side,
          overflow_px: round1(maxOut),
          child_selector: buildSelector(child),
          child_text: cleanText(child),
          parent_box: rectObj(pRect),
          child_box: rectObj(chRect),
        }, pRect);
      }
    }
  }

  // ── 3. INV-FOCUS-RING ─────────────────────────────────────────────────────
  function parseShadowOutset(shadowStr) {
    if (!shadowStr || shadowStr === 'none') return 0;
    // Ignora ombre esclusivamente inset
    const parts = shadowStr.split(/,(?![^(]*\))/);
    let maxOutset = 0;
    for (const part of parts) {
      if (part.includes('inset')) continue;
      // Rimuovi rgb/rgba(...) per estrarre i px
      const cleaned = part.replace(/rgba?\([^)]+\)/gi, '').trim();
      const nums = cleaned.match(/-?[\d.]+px/g);
      if (!nums || nums.length < 2) continue;
      const blur = nums[2] ? parseFloat(nums[2]) : 0;
      const spread = nums[3] ? parseFloat(nums[3]) : 0;
      if (spread > 0 || blur > 0) {
        maxOutset = Math.max(maxOutset, Math.max(0, spread) + blur * 0.5);
      }
    }
    return maxOutset;
  }

  function hasNonEmptyFocusShadow(shadowStr) {
    if (!shadowStr || shadowStr === 'none') return false;
    return /rgb/i.test(shadowStr);
  }

  const activeEl = document.activeElement;
  if (
    activeEl &&
    activeEl !== document.body &&
    activeEl !== document.documentElement &&
    (root === document || root.contains(activeEl)) &&
    isVisible(activeEl)
  ) {
    elementsChecked += 1;
    let isFocusVisible = false;
    try {
      isFocusVisible = activeEl.matches(':focus-visible');
    } catch (_) {
      isFocusVisible = false;
    }

    const aStyle = getComputedStyle(activeEl);
    const aRect = activeEl.getBoundingClientRect();
    const outlineWidth = (aStyle.outlineStyle && aStyle.outlineStyle !== 'none') ? (parseFloat(aStyle.outlineWidth) || 0) : 0;
    const outlineOffset = parseFloat(aStyle.outlineOffset) || 0;
    const shadowOutset = parseShadowOutset(aStyle.boxShadow);

    // 3a. Controllo specifico BaseWeb: input/textarea interno non deve disegnare un outline
    //     che taglia il contenitore o si sovrappone a tag/placeholder interni.
    const bwComposite = activeEl.closest('[data-baseweb="select"], [data-baseweb="input"], [data-baseweb="textarea"]');
    if (bwComposite && (activeEl.tagName === 'INPUT' || activeEl.tagName === 'TEXTAREA')) {
      const compBox = bwComposite.getAttribute('data-baseweb') === 'select'
        ? (bwComposite.querySelector(':scope > div') || bwComposite)
        : bwComposite;
      const compStyle = getComputedStyle(compBox);
      const compRect = compBox.getBoundingClientRect();

      if (outlineWidth > 0) {
        // Caso 1: combobox dentro multiselect/selectbox con outline interno (crea riquadro blu sporco dentro il campo)
        if (bwComposite.getAttribute('data-baseweb') === 'select') {
          pushAnomaly('INV-FOCUS-RING', 'critical', bwComposite, {
            kind: 'inner_combobox_outline',
            message: 'Outline applicato al combobox interno di BaseWeb invece che al contenitore esterno',
            outline_width_px: round1(outlineWidth),
            outline_offset_px: round1(outlineOffset),
            input_box: rectObj(aRect),
            container_box: rectObj(compRect),
          }, compRect);
        } else {
          // Caso 2: input/textarea interno con outline che viene tagliato da base-input overflow:hidden o invade il testo
          const ringOut = outlineWidth + Math.max(0, outlineOffset);
          let clippedByWrapper = false;
          let cur = activeEl.parentElement;
          while (cur && cur !== bwComposite.parentElement) {
            const st = getComputedStyle(cur);
            const cr = cur.getBoundingClientRect();
            const clipsX = st.overflowX === 'hidden' || st.overflowX === 'clip';
            const clipsY = st.overflowY === 'hidden' || st.overflowY === 'clip';
            if (
              (clipsX && ((aRect.left - ringOut < cr.left - 0.5) || (aRect.right + ringOut > cr.right + 0.5))) ||
              (clipsY && ((aRect.top - ringOut < cr.top - 0.5) || (aRect.bottom + ringOut > cr.bottom + 0.5)))
            ) {
              clippedByWrapper = true;
              break;
            }
            cur = cur.parentElement;
          }
          if (clippedByWrapper || outlineOffset < 0) {
            pushAnomaly('INV-FOCUS-RING', 'critical', bwComposite, {
              kind: 'inner_input_outline_clipped_or_inset',
              message: 'Outline sull input interno tagliato dal wrapper BaseWeb o sovrapposto al bordo interno',
              outline_width_px: round1(outlineWidth),
              outline_offset_px: round1(outlineOffset),
              clipped_by_wrapper: clippedByWrapper,
              input_box: rectObj(aRect),
              container_box: rectObj(compRect),
            }, compRect);
          }
        }
      }

      // Verifica che esista comunque un indicatore di focus visibile sul wrapper o elemento
      if (isFocusVisible) {
        const compOutline = (compStyle.outlineStyle && compStyle.outlineStyle !== 'none')
          ? (parseFloat(compStyle.outlineWidth) || 0) : 0;
        const compHasShadow = hasNonEmptyFocusShadow(compStyle.boxShadow);
        const compBorderW = parseFloat(compStyle.borderTopWidth) || 0;
        // Controlla anche il parent diretto data-baseweb="base-input" per st.text_input/textarea
        const baseInput = activeEl.closest('[data-baseweb="base-input"]');
        const biStyle = baseInput ? getComputedStyle(baseInput) : null;
        const biOutline = biStyle && biStyle.outlineStyle !== 'none' ? (parseFloat(biStyle.outlineWidth) || 0) : 0;
        const biShadow = biStyle ? hasNonEmptyFocusShadow(biStyle.boxShadow) : false;

        if (outlineWidth === 0 && compOutline === 0 && !compHasShadow && biOutline === 0 && !biShadow && compBorderW < 2) {
          pushAnomaly('INV-FOCUS-RING', 'critical', bwComposite, {
            kind: 'missing_focus_indicator',
            message: 'Elemento focalizzato da tastiera privo di focus ring visibile sul contenitore',
          }, compRect);
        }
      }

      // Verifica che il focus ring del wrapper esterno non sia tagliato da antenati
      const ringEl = (parseFloat(compStyle.outlineWidth) > 0 && compStyle.outlineStyle !== 'none')
        || parseShadowOutset(compStyle.boxShadow) > 0
        ? compBox
        : (activeEl.closest('[data-baseweb="base-input"]') || compBox);
      const rStyle = getComputedStyle(ringEl);
      const rRect = ringEl.getBoundingClientRect();
      const rOutW = (rStyle.outlineStyle && rStyle.outlineStyle !== 'none') ? (parseFloat(rStyle.outlineWidth) || 0) : 0;
      const rOutOff = parseFloat(rStyle.outlineOffset) || 0;
      const rExpand = Math.max(
        rOutW > 0 ? rOutW + Math.max(0, rOutOff) : 0,
        parseShadowOutset(rStyle.boxShadow)
      );
      if (rExpand > 0.5) {
        let anc = ringEl.parentElement;
        while (anc && anc !== document.body && anc !== document.documentElement) {
          const ancTestId = anc.getAttribute('data-testid') || '';
          if (ancTestId === 'stMain' || ancTestId === 'stAppViewContainer' || ancTestId === 'stApp') break;
          const ancStyle = getComputedStyle(anc);
          const clipsX = ancStyle.overflowX === 'hidden' || ancStyle.overflowX === 'clip';
          const clipsY = ancStyle.overflowY === 'hidden' || ancStyle.overflowY === 'clip';
          if (clipsX || clipsY) {
            const ancRect = anc.getBoundingClientRect();
            const availLeft = rRect.left - ancRect.left;
            const availRight = ancRect.right - rRect.right;
            const availTop = rRect.top - ancRect.top;
            const availBottom = ancRect.bottom - rRect.bottom;
            const checks = [];
            if (clipsX && availLeft < rExpand - 1.0) checks.push(['left', availLeft]);
            if (clipsX && availRight < rExpand - 1.0) checks.push(['right', availRight]);
            if (clipsY && availTop < rExpand - 1.0) checks.push(['top', availTop]);
            if (clipsY && availBottom < rExpand - 1.0) checks.push(['bottom', availBottom]);
            if (checks.length > 0) {
              const [side, avail] = checks[0];
              pushAnomaly('INV-FOCUS-RING', 'critical', bwComposite, {
                kind: 'focus_ring_clipped_by_ancestor',
                side,
                available_px: round1(avail),
                required_px: round1(rExpand),
                clipping_ancestor: buildSelector(anc),
              }, rRect);
              break;
            }
          }
          anc = anc.parentElement;
        }
      }
    } else {
      // 3b. Elemento interattivo standard (button, tab, summary, checkbox, link)
      const expand = Math.max(
        outlineWidth > 0 ? outlineWidth + Math.max(0, outlineOffset) : 0,
        shadowOutset
      );
      if (isFocusVisible && outlineWidth === 0 && !hasNonEmptyFocusShadow(aStyle.boxShadow)) {
        pushAnomaly('INV-FOCUS-RING', 'critical', activeEl, {
          kind: 'missing_focus_indicator',
          message: 'Elemento interattivo :focus-visible senza outline o box-shadow visibile',
        }, aRect);
      }
      if (outlineWidth > 0 && outlineOffset < -1.0) {
        // Verifica se outline negativo invade testo interno
        const range = document.createRange();
        const walker = document.createTreeWalker(activeEl, NodeFilter.SHOW_TEXT);
        let node;
        while ((node = walker.nextNode())) {
          if (!node.textContent || !node.textContent.trim()) continue;
          range.selectNodeContents(node);
          const tr = range.getBoundingClientRect();
          if (tr.width <= 0 || tr.height <= 0) continue;
          const innerMargin = Math.abs(outlineOffset) + outlineWidth;
          if (
            tr.left < aRect.left + innerMargin - 1 ||
            tr.right > aRect.right - innerMargin + 1 ||
            tr.top < aRect.top + innerMargin - 1 ||
            tr.bottom > aRect.bottom - innerMargin + 1
          ) {
            pushAnomaly('INV-FOCUS-RING', 'critical', activeEl, {
              kind: 'focus_ring_penetrates_text',
              outline_offset_px: round1(outlineOffset),
              outline_width_px: round1(outlineWidth),
              element_box: rectObj(aRect),
              text_box: rectObj(tr),
            }, aRect);
            break;
          }
        }
      }
      if (expand > 0.5) {
        let anc = activeEl.parentElement;
        while (anc && anc !== document.body && anc !== document.documentElement) {
          const ancTestId = anc.getAttribute('data-testid') || '';
          if (ancTestId === 'stMain' || ancTestId === 'stAppViewContainer' || ancTestId === 'stApp') break;
          const ancStyle = getComputedStyle(anc);
          const clipsX = ancStyle.overflowX === 'hidden' || ancStyle.overflowX === 'clip';
          const clipsY = ancStyle.overflowY === 'hidden' || ancStyle.overflowY === 'clip';
          if (clipsX || clipsY) {
            const ancRect = anc.getBoundingClientRect();
            const availLeft = aRect.left - ancRect.left;
            const availRight = ancRect.right - aRect.right;
            const availTop = aRect.top - ancRect.top;
            const availBottom = ancRect.bottom - aRect.bottom;
            const checks = [];
            if (clipsX && availLeft < expand - 1.0) checks.push(['left', availLeft]);
            if (clipsX && availRight < expand - 1.0) checks.push(['right', availRight]);
            if (clipsY && availTop < expand - 1.0) checks.push(['top', availTop]);
            if (clipsY && availBottom < expand - 1.0) checks.push(['bottom', availBottom]);
            if (checks.length > 0) {
              const [side, avail] = checks[0];
              pushAnomaly('INV-FOCUS-RING', 'critical', activeEl, {
                kind: 'focus_ring_clipped_by_ancestor',
                side,
                available_px: round1(avail),
                required_px: round1(expand),
                clipping_ancestor: buildSelector(anc),
              }, aRect);
              break;
            }
          }
          anc = anc.parentElement;
        }
      }
    }
  }

  // ── 4. INV-NO-OVERLAP ─────────────────────────────────────────────────────
  // 4a. Tag di multiselect: nessuna collisione tra tag fratelli ne' tra testo e icona chiusura (x)
  const selects = root.querySelectorAll('[data-baseweb="select"]');
  for (const sel of selects) {
    if (!isVisible(sel) || isInPopover(sel)) continue;
    const tags = Array.from(sel.querySelectorAll('[data-baseweb="tag"]')).filter(isVisible);
    for (let i = 0; i < tags.length; i++) {
      const rA = tags[i].getBoundingClientRect();
      for (let j = i + 1; j < tags.length; j++) {
        const rB = tags[j].getBoundingClientRect();
        const { dx, dy } = intersectArea(rA, rB);
        if (dx > TOL_OVERLAP && dy > TOL_OVERLAP) {
          pushAnomaly('INV-NO-OVERLAP', 'critical', tags[i], {
            kind: 'multiselect_tags_overlap',
            overlap_x_px: round1(dx),
            overlap_y_px: round1(dy),
            tag_a: cleanText(tags[i]),
            tag_b: cleanText(tags[j]),
          }, rA);
        }
      }
      // Testo del tag vs icona chiusura (x)
      const closeIcon = tags[i].querySelector('svg');
      const labelSpan = tags[i].querySelector('span[title]') || tags[i].querySelector('span');
      if (closeIcon && labelSpan && isVisible(closeIcon) && isVisible(labelSpan) && !labelSpan.contains(closeIcon)) {
        const rText = labelSpan.getBoundingClientRect();
        const rIcon = closeIcon.getBoundingClientRect();
        const { dx, dy } = intersectArea(rText, rIcon);
        if (dx > TOL_OVERLAP && dy > TOL_OVERLAP) {
          pushAnomaly('INV-NO-OVERLAP', 'critical', tags[i], {
            kind: 'tag_text_overlaps_close_icon',
            overlap_x_px: round1(dx),
            overlap_y_px: round1(dy),
            tag_text: cleanText(tags[i]),
          }, rA);
        }
      }
    }

    // 4b. Contenuto/tag del select vs icone laterali (clear / freccia dropdown)
    const innerControl = sel.querySelector(':scope > div');
    if (innerControl && isVisible(innerControl)) {
      const directDivs = Array.from(innerControl.children).filter(c => c.tagName === 'DIV' && isVisible(c));
      if (directDivs.length >= 2) {
        const valCol = directDivs[0];
        const iconCol = directDivs[directDivs.length - 1];
        const rVal = valCol.getBoundingClientRect();
        const rIco = iconCol.getBoundingClientRect();
        const { dx, dy } = intersectArea(rVal, rIco);
        if (dx > TOL_OVERLAP && dy > TOL_OVERLAP) {
          pushAnomaly('INV-NO-OVERLAP', 'critical', sel, {
            kind: 'select_value_overlaps_icons',
            overlap_x_px: round1(dx),
            overlap_y_px: round1(dy),
          }, innerControl.getBoundingClientRect());
        }
      }
    }
  }

  // 4c. Fratelli interattivi adiacenti dentro righe / tablist / gruppi di bottoni
  const siblingGroups = root.querySelectorAll('[data-testid="stHorizontalBlock"], [role="tablist"]');
  for (const grp of siblingGroups) {
    if (!isVisible(grp) || isInPopover(grp)) continue;
    const items = Array.from(
      grp.querySelectorAll('button, [role="tab"], [data-baseweb="select"], [data-baseweb="input"], [data-baseweb="textarea"]')
    ).filter(el => {
      if (!isVisible(el) || isInPopover(el)) return false;
      // Non confrontare un bottone interno a un number_input con il proprio input contenitore
      const parentComposite = el.parentElement ? el.parentElement.closest('[data-baseweb="select"], [data-baseweb="input"], [data-baseweb="textarea"]') : null;
      return !parentComposite;
    });
    for (let i = 0; i < items.length; i++) {
      const rA = items[i].getBoundingClientRect();
      for (let j = i + 1; j < items.length; j++) {
        if (items[i].contains(items[j]) || items[j].contains(items[i])) continue;
        const rB = items[j].getBoundingClientRect();
        const { dx, dy } = intersectArea(rA, rB);
        if (dx > TOL_OVERLAP && dy > TOL_OVERLAP) {
          pushAnomaly('INV-NO-OVERLAP', 'critical', items[i], {
            kind: 'sibling_controls_overlap',
            overlap_x_px: round1(dx),
            overlap_y_px: round1(dy),
            other_selector: buildSelector(items[j]),
            other_text: cleanText(items[j]),
          }, rA);
        }
      }
    }
  }

  // ── 5. INV-TRUNCATION ─────────────────────────────────────────────────────
  const truncTargets = root.querySelectorAll(
    '[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-secondary"], ' +
    'button[role="tab"], [data-testid="stWidgetLabel"] p, ' +
    '.junto-badge, .junto-chip, .junto-demo-pill, ' +
    '[data-baseweb="tag"] span[title]'
  );
  for (const el of truncTargets) {
    if (!isVisible(el) || isInPopover(el)) continue;
    const txt = cleanText(el);
    if (!txt) continue;
    const st = getComputedStyle(el);
    if (st.overflowX === 'auto' || st.overflowX === 'scroll') continue;
    elementsChecked += 1;

    const overX = el.scrollWidth - el.clientWidth;
    const overY = (st.overflowY === 'hidden' || st.overflowY === 'clip') ? (el.scrollHeight - el.clientHeight) : 0;

    if (overX > TOL_TRUNC_X || overY > TOL_TRUNC_Y) {
      const isTagSpan = Boolean(el.closest('[data-baseweb="tag"]'));
      const hasEllipsis = st.textOverflow === 'ellipsis';
      // Per tag lunghissimi con ellissi esplicita su mobile/sidebar stretta, e' solo warning se leggibile (>= 80px)
      if (isTagSpan && hasEllipsis && el.clientWidth >= 80) {
        const tagEl = el.closest('[data-baseweb="tag"]');
        const valueCol = el.closest('[data-baseweb="select"] > div > div');
        const availW = valueCol ? valueCol.getBoundingClientRect().width : vpW;
        const tagW = tagEl ? tagEl.getBoundingClientRect().width : el.getBoundingClientRect().width;
        // Se il tag occupa quasi tutta la larghezza utile del contenitore valori ed ha ellipsis, e' troncamento fisiologico su box stretto
        if (tagW >= availW - 18) {
          continue;
        }
        pushAnomaly('INV-TRUNCATION', 'warning', el, {
          kind: 'tag_ellipsized_early',
          scroll_width: el.scrollWidth,
          client_width: el.clientWidth,
          overflow_x_px: round1(overX),
          tag_width_px: round1(tagW),
          value_col_width_px: round1(availW),
        });
      } else {
        pushAnomaly('INV-TRUNCATION', 'critical', el, {
          kind: overX > TOL_TRUNC_X ? 'text_clipped_x' : 'text_clipped_y',
          scroll_width: el.scrollWidth,
          client_width: el.clientWidth,
          scroll_height: el.scrollHeight,
          client_height: el.clientHeight,
          overflow_x_px: round1(Math.max(0, overX)),
          overflow_y_px: round1(Math.max(0, overY)),
        });
      }
    }
  }

  // ── 6. INV-WCAG-CONTRAST ──────────────────────────────────────────────────
  function parseColor(str) {
    if (!str) return null;
    const m = str.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/i);
    if (!m) return null;
    return [parseInt(m[1], 10), parseInt(m[2], 10), parseInt(m[3], 10), m[4] === undefined ? 1 : parseFloat(m[4])];
  }
  function blend(fg, bg) {
    const a = fg[3];
    return [
      Math.round(fg[0] * a + bg[0] * (1 - a)),
      Math.round(fg[1] * a + bg[1] * (1 - a)),
      Math.round(fg[2] * a + bg[2] * (1 - a)),
      1,
    ];
  }
  function lum(rgb) {
    const c = rgb.slice(0, 3).map(v => {
      const s = v / 255;
      return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  }
  function contrastRatio(a, b) {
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
    let base = [245, 247, 252, 1];
    for (let i = stack.length - 1; i >= 0; i--) {
      base = blend(stack[i], base);
    }
    return base;
  }

  const contrastSelectors = [
    '[data-baseweb="tag"] span[title]',
    '[data-testid="stBaseButton-primary"] p',
    '[data-testid="stBaseButton-secondary"] p',
    'button[role="tab"] p',
    '[data-testid="stWidgetLabel"] p',
    '[data-testid="stCaptionContainer"] p',
    '[data-baseweb="input"] input',
    '[data-baseweb="textarea"] textarea',
    '.junto-badge', '.junto-chip', '.junto-demo-pill',
    '.junto-card-title', '.junto-gate-title', '.junto-meta',
    'h1', 'h2', 'h3', '[data-testid="stMetricValue"]',
  ];
  const contrastEls = root.querySelectorAll(contrastSelectors.join(','));
  for (const el of contrastEls) {
    if (!isVisible(el) || isInPopover(el)) continue;
    if (el.disabled || el.getAttribute('aria-disabled') === 'true') continue;
    const parentBtn = el.closest('button');
    if (parentBtn && (parentBtn.disabled || parentBtn.getAttribute('aria-disabled') === 'true')) continue;
    const isFormField = el.tagName === 'INPUT' || el.tagName === 'TEXTAREA';
    const txt = isFormField ? (el.value || '').trim() : (el.innerText || '').trim();
    if (!txt) continue;

    const st = getComputedStyle(el);
    const fg = parseColor(st.color);
    if (!fg) continue;
    const bg = effectiveBg(el);
    const compFg = fg[3] < 1 ? blend(fg, bg) : fg;
    const cr = contrastRatio(compFg, bg);
    const fontSize = parseFloat(st.fontSize) || 14;
    const weight = parseInt(st.fontWeight, 10) || 400;
    const isLarge = fontSize >= 24 || (fontSize >= 18.66 && weight >= 700);
    const threshold = isLarge ? 3.0 : 4.5;
    elementsChecked += 1;

    if (cr < threshold - 0.05) {
      pushAnomaly('INV-WCAG-CONTRAST', 'critical', el, {
        kind: 'wcag_low_contrast',
        contrast: Math.round(cr * 100) / 100,
        threshold,
        fg: st.color,
        bg: `rgb(${bg[0]}, ${bg[1]}, ${bg[2]})`,
        font_size_px: round1(fontSize),
      });
    }
  }

  // ── 7. INV-ROW-ALIGNMENT (solo Desktop > 500px) ───────────────────────────
  if (vpW > 500) {
    const rows = root.querySelectorAll('[data-testid="stHorizontalBlock"]');
    for (const row of rows) {
      if (!isVisible(row) || isInPopover(row)) continue;
      const cols = Array.from(row.children).filter(c => c.getAttribute('data-testid') === 'stColumn' && isVisible(c));
      if (cols.length < 2) continue;

      // Controlla bottoni affiancati o input singoli affiancati (esclusi multiselect con wrapping multi-riga)
      for (const [groupKind, selector] of [
        ['buttons', '[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-secondary"]'],
        ['inputs', '[data-baseweb="input"], [data-baseweb="select"]'],
      ]) {
        const rowControls = [];
        for (const col of cols) {
          const found = Array.from(col.querySelectorAll(selector)).filter(el => {
            if (!isVisible(el)) return false;
            if (groupKind === 'inputs' && el.getAttribute('data-baseweb') === 'select') {
              // Salta multiselect con piu' righe di tag (altezza intenzionalmente maggiore)
              const tags = el.querySelectorAll('[data-baseweb="tag"]');
              if (tags.length > 1) return false;
            }
            return true;
          });
          if (found.length === 1) {
            rowControls.push(found[0]);
          }
        }
        if (rowControls.length >= 2) {
          const rects = rowControls.map(el => el.getBoundingClientRect());
          // Verifica che siano effettivamente sulla stessa fascia verticale
          const minTop = Math.min(...rects.map(r => r.top));
          const maxTop = Math.max(...rects.map(r => r.top));
          if (maxTop - minTop <= 40) {
            const heights = rects.map(r => r.height);
            const diffH = Math.max(...heights) - Math.min(...heights);
            if (diffH > TOL_ALIGN_H) {
              pushAnomaly('INV-ROW-ALIGNMENT', 'warning', row, {
                kind: `row_${groupKind}_height_mismatch`,
                min_height_px: round1(Math.min(...heights)),
                max_height_px: round1(Math.max(...heights)),
                diff_px: round1(diffH),
              }, row.getBoundingClientRect());
            }
          }
        }
      }
    }
  }

  return {
    elements_checked: elementsChecked,
    viewport: vpStr,
    anomalies,
  };
}
"""


def _safe_filename(text: str, max_len: int = 64) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", text)[:max_len].strip("_") or "item"


def _capture_cropped_screenshot(
    page: Page,
    rect: dict[str, float] | None,
    out_dir: Path,
    rule_id: str,
    context_label: str,
    idx: int,
    pad: float = 24.0,
) -> str | None:
    out_dir.mkdir(parents=True, exist_ok=True)
    fname = f"{_safe_filename(rule_id, 24)}_{_safe_filename(context_label, 48)}_{idx}.png"
    out_path = out_dir / fname
    vp = page.viewport_size or {"width": 1280, "height": 800}
    try:
        if rect and rect.get("width", 0) > 0 and rect.get("height", 0) > 0:
            x = max(0.0, float(rect["x"]) - pad)
            y = max(0.0, float(rect["y"]) - pad)
            right = min(float(vp["width"]), float(rect["x"]) + float(rect["width"]) + pad)
            bottom = min(float(vp["height"]), float(rect["y"]) + float(rect["height"]) + pad)
            w = max(1.0, right - x)
            h = max(1.0, bottom - y)
            if y < vp["height"] and x < vp["width"] and w > 4 and h > 4:
                page.screenshot(path=str(out_path), clip={"x": x, "y": y, "width": w, "height": h})
                return str(out_path.relative_to(ROOT)).replace("\\", "/")
        page.screenshot(path=str(out_path))
        return str(out_path.relative_to(ROOT)).replace("\\", "/")
    except Exception:
        return None


def audit_visual_invariants(
    page: Page,
    context_label: str,
    scope_selector: str | None = None,
    screenshot_dir: Path | None = None,
    capture_screenshots: bool = True,
    max_screenshots_per_call: int = 8,
) -> VisualAuditResult:
    """
    Esegue sul DOM renderizzato della pagina tutte le invarianti visive definite in
    docs/testing/VISUAL_INVARIANTS_METHODOLOGY.md e restituisce un VisualAuditResult.
    """
    raw = page.evaluate(_VISUAL_INVARIANTS_JS, {"scopeSelector": scope_selector})
    out_dir = screenshot_dir or DEFAULT_VISUAL_ARTIFACTS_DIR
    anomalies: list[VisualAnomaly] = []
    screenshots_taken = 0

    for idx, item in enumerate(raw.get("anomalies", [])):
        shot_path: str | None = None
        if capture_screenshots and screenshots_taken < max_screenshots_per_call:
            shot_path = _capture_cropped_screenshot(
                page=page,
                rect=item.get("rect"),
                out_dir=out_dir,
                rule_id=item["rule_id"],
                context_label=context_label,
                idx=idx,
            )
            if shot_path:
                screenshots_taken += 1

        anomalies.append(
            VisualAnomaly(
                rule_id=item["rule_id"],
                severity=item["severity"],
                selector=item["selector"],
                element_text=item["element_text"],
                viewport=item["viewport"],
                context=context_label,
                details_px=item.get("details_px", {}),
                screenshot_path=shot_path,
            )
        )

    critical_count = sum(1 for a in anomalies if a.severity == "critical")
    warning_count = sum(1 for a in anomalies if a.severity == "warning")
    return VisualAuditResult(
        context=context_label,
        viewport=raw.get("viewport", ""),
        elements_checked=int(raw.get("elements_checked", 0)),
        critical_count=critical_count,
        warning_count=warning_count,
        anomalies=anomalies,
    )
