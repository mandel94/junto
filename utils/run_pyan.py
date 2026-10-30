#!/usr/bin/env python3
"""
run_pyan.py - wrapper per pyan3 con preset comuni.

Uso:
    python run_pyan.py callgraph [--root .] [--depth max] [--dir .]
    python run_pyan.py overview  [--root .] [--dir .]
    python run_pyan.py modules   [--root .] [--dir .]
    python run_pyan.py fix-bom   [--dir .]

Richiede: pyan3 installato nel venv attivo, graphviz (comando `dot`) nel PATH
per la conversione .dot -> .svg.
"""

import argparse
import logging
import pathlib
import subprocess
import sys
import time

# Pattern di esclusione di default, usati in tutti i preset che chiamano pyan3
DEFAULT_EXCLUDES = [
    "*/venv/*",
    "*/.venv/*",
    "*/build/*",
    "*/dist/*",
    "*/__pycache__/*",
    "test_*.py",
    "*/tests/*",
]

LOG_FILE = "run_pyan.log"
log = logging.getLogger("run_pyan")


def setup_logging(verbose: bool) -> None:
    """Configura logging su console (livello scelto) e su file (sempre DEBUG)."""
    log.setLevel(logging.DEBUG)

    console = logging.StreamHandler()
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    console.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))

    file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    )

    log.addHandler(console)
    log.addHandler(file_handler)
    log.debug("Logging inizializzato. File di log: %s", LOG_FILE)


def find_dot() -> str | None:
    """Controlla se il comando `dot` di Graphviz e' disponibile."""
    from shutil import which
    dot_bin = which("dot")
    log.debug("Ricerca binario `dot`: %s", dot_bin or "non trovato")
    return dot_bin


def run(cmd: list[str]) -> None:
    log.info("Eseguo comando: %s", " ".join(cmd))
    start = time.monotonic()
    result = subprocess.run(cmd, capture_output=True, text=True)
    elapsed = time.monotonic() - start
    log.debug("Comando completato in %.2fs (returncode=%s)", elapsed, result.returncode)
    if result.stdout:
        log.debug("stdout:\n%s", result.stdout.strip())
    if result.stderr:
        # pyan3 scrive warning/errori qui anche in caso di successo
        log.debug("stderr:\n%s", result.stderr.strip())
    if result.returncode != 0:
        log.error("Comando fallito (returncode=%s)", result.returncode)
        if result.stderr:
            log.error(result.stderr.strip())
        raise subprocess.CalledProcessError(result.returncode, cmd, result.stdout, result.stderr)


def render_svg(dot_file: pathlib.Path) -> None:
    log.info("Genero SVG da %s", dot_file)
    dot_bin = find_dot()
    if not dot_bin:
        log.warning("Graphviz (`dot`) non trovato nel PATH. File .dot generato: %s", dot_file)
        return
    svg_file = dot_file.with_suffix(".svg")
    run([dot_bin, "-Tsvg", str(dot_file), "-o", str(svg_file)])
    log.info("SVG generato: %s", svg_file)


def build_exclude_args() -> list[str]:
    args = []
    for pattern in DEFAULT_EXCLUDES:
        args += ["-x", pattern]
    return args


def cmd_callgraph(args: argparse.Namespace) -> None:
    """Call graph completo: define + uses, tutto il dettaglio."""
    log.info("Preset: callgraph (dir=%s, root=%s, depth=%s)", args.dir, args.root, args.depth)
    out = pathlib.Path("callgraph.dot")
    cmd = [
        "pyan3", args.dir,
        "--dot", "--colored", "--grouped", "--nested-groups", "--annotated",
        "--depth", args.depth,
        "--concentrate",
        "--file", str(out),
    ]
    cmd += build_exclude_args()
    if args.root:
        cmd += ["--root", args.root]
    run(cmd)
    render_svg(out)


def cmd_overview(args: argparse.Namespace) -> None:
    """Vista ad alto livello: solo classi e funzioni top-level, no defines."""
    log.info("Preset: overview (dir=%s, root=%s)", args.dir, args.root)
    out = pathlib.Path("overview.dot")
    cmd = [
        "pyan3", args.dir,
        "--dot", "--colored", "--no-defines", "--concentrate",
        "--depth", "1",
        "--file", str(out),
    ]
    cmd += build_exclude_args()
    if args.root:
        cmd += ["--root", args.root]
    run(cmd)
    render_svg(out)


def cmd_modules(args: argparse.Namespace) -> None:
    """Dipendenze tra moduli (import), non call graph."""
    log.info("Preset: modules (dir=%s, root=%s)", args.dir, args.root)
    out = pathlib.Path("modules.dot")
    cmd = [
        "pyan3", "--module-level", args.dir,
        "--dot", "-c", "-e",
        "--file", str(out),
    ]
    cmd += build_exclude_args()
    if args.root:
        cmd += ["--root", args.root]
    run(cmd)
    render_svg(out)


def cmd_fix_bom(args: argparse.Namespace) -> None:
    """Rimuove il BOM UTF-8 (EF BB BF) da tutti i .py sotto --dir."""
    base = pathlib.Path(args.dir)
    log.info("Scansione BOM in %s", base.resolve())
    scanned = 0
    fixed = 0
    for path in base.rglob("*.py"):
        scanned += 1
        data = path.read_bytes()
        if data.startswith(b"\xef\xbb\xbf"):
            path.write_bytes(data[3:])
            log.info("Rimosso BOM: %s", path)
            fixed += 1
        else:
            log.debug("OK (nessun BOM): %s", path)
    log.info("Scansionati %d file .py, corretti %d", scanned, fixed)


def main() -> None:
    parser = argparse.ArgumentParser(description="Wrapper pyan3 con preset comuni")
    parser.add_argument("--dir", default=".", help="directory di partenza (default: .)")
    parser.add_argument("--root", default=None, help="project root esplicito per pyan3 (--root)")
    parser.add_argument("-v", "--verbose", action="store_true",
                         help="log dettagliato (DEBUG) anche a schermo, non solo su file")

    sub = parser.add_subparsers(dest="command", required=True)

    p_call = sub.add_parser("callgraph", help="call graph completo (define + uses)")
    p_call.add_argument("--depth", default="max", help="max | 0 | 1 | 2 (default: max)")
    p_call.set_defaults(func=cmd_callgraph)

    p_over = sub.add_parser("overview", help="vista ad alto livello (depth 1, no defines)")
    p_over.set_defaults(func=cmd_overview)

    p_mod = sub.add_parser("modules", help="dipendenze tra moduli (import)")
    p_mod.set_defaults(func=cmd_modules)

    p_bom = sub.add_parser("fix-bom", help="rimuove il BOM UTF-8 da tutti i .py")
    p_bom.set_defaults(func=cmd_fix_bom)

    args = parser.parse_args()
    setup_logging(args.verbose)

    log.debug("Argomenti: %s", vars(args))
    start = time.monotonic()
    try:
        args.func(args)
        log.info("Completato in %.2fs", time.monotonic() - start)
    except subprocess.CalledProcessError as e:
        log.error("Comando fallito con codice %s", e.returncode)
        sys.exit(e.returncode)
    except FileNotFoundError as e:
        log.error("%s. E' installato pyan3 nel venv attivo?", e)
        sys.exit(1)


if __name__ == "__main__":
    main()