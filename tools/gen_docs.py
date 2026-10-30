#!/usr/bin/env python3
"""
gen_docs.py - Automated Module Documentation Generator

Generates one Markdown page per module using:
1. AST extraction (imports, classes, top-level functions, docstrings)
2. Ollama LLM (Qwen 2.5) to turn extracted structure into readable prose
3. MkDocs-compatible Markdown output

Usage:
    python tools/gen_docs.py                    # Regenerate all modules
    python tools/gen_docs.py --dry-run          # Preview prompts without generating
    python tools/gen_docs.py --scope ranking    # Regenerate only ranking module
    python tools/gen_docs.py --scope ranking --dry-run

Requirements:
    - Ollama running on OLLAMA_BASE_URL (see config/settings.yaml)
    - Python 3.11+
    - pyyaml, requests (already in requirements.txt)

Timeout Configuration:
    Ollama timeout is read from config/settings.yaml: ollama.timeout_seconds
    Default: 600s (10 minutes). Increase on slow hardware.
    
    Example for 20-minute timeout:
    ollama:
      model: "qwen2.5"
      base_url: "http://localhost:11434"
      timeout_seconds: 1200  # 20 minutes
    
    With 4 modules and ~3 min per prompt on slow CPU, total time ~12 min.
    Use --dry-run first to estimate actual runtime on your machine.
"""

import sys
import os
import ast
import json
import argparse
from pathlib import Path
from typing import Any, Dict, List, Optional
import time

try:
    import yaml
except ImportError:
    yaml = None

try:
    import requests
except ImportError:
    requests = None

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

# Configuration
def load_settings() -> Dict[str, Any]:
    """Load config/settings.yaml."""
    settings_path = Path(__file__).parent.parent / "config" / "settings.yaml"
    if not settings_path.exists():
        print(f"[WARN] settings.yaml not found at {settings_path}, using defaults")
        return {"ollama": {"model": "qwen2.5", "base_url": "http://localhost:11434"}}
    
    try:
        with open(settings_path, "r") as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        print(f"[WARN] Failed to load settings: {e}")
        return {"ollama": {"model": "qwen2.5", "base_url": "http://localhost:11434"}}

SETTINGS = load_settings()
OLLAMA_MODEL = SETTINGS.get("ollama", {}).get("model", "qwen2.5")
OLLAMA_BASE_URL = SETTINGS.get("ollama", {}).get("base_url", "http://localhost:11434")
OLLAMA_TIMEOUT_SECONDS = SETTINGS.get("ollama", {}).get("timeout_seconds", 600)  # 10 min default
PROJECT_ROOT = Path(__file__).parent.parent

# Modules to document
MODULES_TO_DOCUMENT = [
    ("ingestion", "Job Scraping & Embedding Pipeline"),
    ("ranking", "Ranking & Model Training"),
    ("onboarding", "User Onboarding Wizard"),
    ("ui", "Streamlit User Interface"),
]


# AST Extraction
class ModuleExtractor(ast.NodeVisitor):
    """Extract module structure via AST."""

    def __init__(self, module_name: str):
        self.module_name = module_name
        self.imports: List[str] = []
        self.classes: List[Dict[str, Any]] = []
        self.functions: List[Dict[str, Any]] = []
        self.module_docstring: str = ""

    def visit_Module(self, node: ast.Module) -> None:
        """Capture module docstring."""
        if node.body and isinstance(node.body[0], ast.Expr):
            if isinstance(node.body[0].value, ast.Constant):
                self.module_docstring = str(node.body[0].value.value)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        """Capture imports."""
        module = node.module or ""
        for alias in node.names:
            name = alias.name
            asname = alias.asname or name
            self.imports.append(f"from {module} import {asname}")
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        """Capture imports."""
        for alias in node.names:
            asname = alias.asname or alias.name
            self.imports.append(f"import {asname}")
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """Capture class definitions."""
        docstring = ast.get_docstring(node) or ""
        bases = [b.id if isinstance(b, ast.Name) else str(b) for b in node.bases]
        
        # Extract methods (only names, not full details)
        methods = []
        for item in node.body:
            if isinstance(item, ast.FunctionDef):
                methods.append(item.name)
        
        self.classes.append({
            "name": node.name,
            "bases": bases,
            "docstring": docstring,
            "methods": methods,
            "lineno": node.lineno,
        })
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        """Capture top-level functions."""
        if not hasattr(self, "_in_class") or not self._in_class:
            docstring = ast.get_docstring(node) or ""
            args = [arg.arg for arg in node.args.args]
            
            self.functions.append({
                "name": node.name,
                "args": args,
                "docstring": docstring,
                "lineno": node.lineno,
            })
        self.generic_visit(node)

    def extract(self) -> Dict[str, Any]:
        """Return extracted structure."""
        return {
            "module_name": self.module_name,
            "docstring": self.module_docstring,
            "imports": self.imports[:10],
            "classes": self.classes,
            "functions": self.functions,
        }


def extract_module_structure(module_path: Path) -> Optional[Dict[str, Any]]:
    """Extract AST structure from a module file."""
    if not module_path.exists():
        return None
    
    try:
        with open(module_path, "r", encoding="utf-8") as f:
            source = f.read()
        
        tree = ast.parse(source)
        extractor = ModuleExtractor(module_path.stem)
        extractor.visit(tree)
        return extractor.extract()
    except Exception as e:
        print(f"[ERR] Error extracting {module_path}: {e}")
        return None


# Ollama Integration
def check_ollama_health() -> bool:
    """Check if Ollama is reachable."""
    if not requests:
        print("[WARN] requests module not available, skipping Ollama check")
        return True
    
    try:
        response = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=5)
        return response.status_code == 200
    except Exception as e:
        print(f"[ERR] Ollama health check failed: {e}")
        return False


def generate_with_ollama(prompt: str, retries: int = 3) -> Optional[str]:
    """Call Ollama API to generate documentation text.
    
    Timeout is configured in settings.yaml under ollama.timeout_seconds (default 600s = 10 min).
    This is needed for slow hardware that may take 2-5 minutes per prompt.
    """
    if not requests:
        print("[ERR] requests module not available")
        return None
    
    url = f"{OLLAMA_BASE_URL}/api/generate"
    
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "temperature": 0.3,
    }
    
    for attempt in range(retries):
        try:
            print(f"   [WAIT] Calling Ollama (timeout: {OLLAMA_TIMEOUT_SECONDS}s)...")
            response = requests.post(url, json=payload, timeout=OLLAMA_TIMEOUT_SECONDS)
            if response.status_code == 200:
                data = response.json()
                return data.get("response", "").strip()
            else:
                print(f"[WARN] Ollama returned status {response.status_code}")
                time.sleep(2)
        except requests.Timeout:
            print(f"[WARN] Ollama timeout (attempt {attempt + 1}/{retries}, waited {OLLAMA_TIMEOUT_SECONDS}s)")
            time.sleep(5)
        except Exception as e:
            print(f"[ERR] Ollama request failed: {e}")
            time.sleep(2)
    
    return None


# Prompt Generation
def build_prompt(module_info: Dict[str, Any], module_title: str) -> str:
    """Build a prompt for Ollama to generate module documentation."""
    
    classes_text = ""
    if module_info["classes"]:
        classes_text = "\nClasses:\n"
        for cls in module_info["classes"]:
            methods_str = ", ".join(cls["methods"][:5]) if cls["methods"] else "-"
            docstring_preview = cls["docstring"][:100] if cls["docstring"] else "No docstring"
            classes_text += f"  - {cls['name']}: {docstring_preview}; methods: {methods_str}\n"
    
    functions_text = ""
    if module_info["functions"]:
        functions_text = "\nTop-level functions:\n"
        for func in module_info["functions"]:
            args_str = ", ".join(func["args"]) if func["args"] else "-"
            docstring_preview = func["docstring"][:80] if func["docstring"] else "No docstring"
            functions_text += f"  - {func['name']}({args_str}): {docstring_preview}\n"
    
    imports_text = ""
    if module_info["imports"]:
        imports_text = f"\nKey imports: {', '.join(module_info['imports'][:5])}\n"
    
    prompt = f"""You are a technical documentation writer for a Python project called Junto (a job search agent).

Write a comprehensive but concise Markdown page documenting the '{module_info['module_name']}' module. The module is part of the '{module_title}' subsystem.

Module docstring:
{module_info['docstring'] or '(No module-level docstring)'}

{imports_text}{classes_text}{functions_text}

---

Generate a well-structured Markdown page with:

1. Overview (2-3 sentences) - What does this module do in Junto's architecture?
2. Key Classes (if any) - Brief description of each public class and its purpose
3. Key Functions (if any) - Brief description of each public function
4. Workflow / Usage - How is this module used? Walk through a typical flow
5. Configuration (if applicable) - Any settings from config/settings.yaml that affect this module
6. Dependencies - External libraries or internal modules this depends on
7. Error Handling - How does it handle errors or edge cases?

Write in English, assume the reader knows Python and machine learning concepts. Be concise but complete. Use code examples sparingly.

Generate only the Markdown content, nothing else."""
    
    return prompt


# Main Generation Logic
def generate_module_docs(module_name: str, module_title: str, dry_run: bool = False) -> bool:
    """Generate documentation for a single module."""
    
    module_dir = PROJECT_ROOT / module_name
    if not module_dir.exists():
        print(f"[WARN] Module directory not found: {module_dir}")
        return False
    
    py_files = sorted(module_dir.glob("*.py"))
    if not py_files:
        print(f"[WARN] No Python files found in {module_dir}")
        return False
    
    # Combine all module files into one extraction
    combined_info = {
        "module_name": module_name,
        "docstring": "",
        "imports": [],
        "classes": [],
        "functions": [],
    }
    
    for py_file in py_files:
        info = extract_module_structure(py_file)
        if info:
            combined_info["classes"].extend(info.get("classes", []))
            combined_info["functions"].extend(info.get("functions", []))
            combined_info["imports"].extend(info.get("imports", []))
            if not combined_info["docstring"] and info.get("docstring"):
                combined_info["docstring"] = info["docstring"]
    
    # Deduplicate imports
    combined_info["imports"] = list(dict.fromkeys(combined_info["imports"]))
    
    print(f"\n[MODULE] {module_name.upper()}")
    print(f"   Found {len(combined_info['classes'])} classes, {len(combined_info['functions'])} functions")
    
    if dry_run:
        prompt = build_prompt(combined_info, module_title)
        print(f"   [PROMPT] Preview:\n{prompt[:300]}...\n")
        return True
    
    # Generate documentation
    print(f"   [WAIT] Generating with Ollama ({OLLAMA_MODEL})...")
    prompt = build_prompt(combined_info, module_title)
    
    content = generate_with_ollama(prompt)
    if not content:
        print(f"   [ERR] Failed to generate content for {module_name}")
        return False
    
    # Write to docs/modules/module_name.md
    output_path = PROJECT_ROOT / "docs" / "modules" / f"{module_name}.md"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Prepend title and module intro
    full_content = f"""# {module_title}

**Module:** `{module_name}/`

{content}
"""
    
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(full_content)
    
    print(f"   [OK] Written to {output_path.relative_to(PROJECT_ROOT)}")
    return True


def main():
    parser = argparse.ArgumentParser(
        description="Generate Junto module documentation using AST + Ollama"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview prompts without generating docs"
    )
    parser.add_argument(
        "--scope",
        type=str,
        help="Regenerate only a specific module (e.g., 'ranking')",
        default=None
    )
    
    args = parser.parse_args()
    
    # Check Ollama health
    if not args.dry_run:
        print(f"[CHECK] Checking Ollama at {OLLAMA_BASE_URL}...")
        if not check_ollama_health():
            print(f"[ERR] Ollama is not reachable. Ensure Ollama is running at {OLLAMA_BASE_URL}")
            sys.exit(1)
        print("[OK] Ollama is healthy\n")
    else:
        print("[DRY-RUN] DRY-RUN MODE: Previewing prompts only\n")
    
    # Filter modules if --scope is set
    if args.scope:
        modules = [(m, t) for m, t in MODULES_TO_DOCUMENT if m == args.scope]
        if not modules:
            print(f"[ERR] Unknown scope: {args.scope}")
            print(f"   Available: {', '.join(m for m, _ in MODULES_TO_DOCUMENT)}")
            sys.exit(1)
    else:
        modules = MODULES_TO_DOCUMENT
    
    print(f"[GEN] Generating documentation for {len(modules)} module(s)...\n")
    
    success_count = 0
    for module_name, module_title in modules:
        if generate_module_docs(module_name, module_title, dry_run=args.dry_run):
            success_count += 1
    
    print(f"\n{'='*60}")
    print(f"[DONE] Done: {success_count}/{len(modules)} modules documented")
    
    if args.dry_run:
        print("[PROMPT] Run without --dry-run to generate actual docs")
    else:
        print("[DOCS] View docs with: mkdocs serve")
    
    sys.exit(0 if success_count == len(modules) else 1)


if __name__ == "__main__":
    main()
