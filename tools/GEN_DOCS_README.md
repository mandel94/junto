# gen_docs.py — Automated Module Documentation Generator

## Overview

`gen_docs.py` automatically generates documentation for Junto's modules using:

1. **AST extraction** — Parses Python source files to extract classes, functions, imports, docstrings
2. **Ollama LLM** — Qwen 2.5 synthesizes extracted structure into readable Markdown prose
3. **Atomic pages** — One page per module in `docs/modules/`, consistent structure

No manual writing needed; documentation stays in sync with code.

## Installation

1. Ensure Ollama is running: `ollama serve` (or running as service on Windows)
2. Ensure model is available: `ollama pull qwen2.5`
3. Verify: `curl http://localhost:11434/api/tags`

## Basic Usage

### Generate all module docs
```bash
python tools/gen_docs.py
```

This will:
- Extract AST from `ingestion/`, `ranking/`, `onboarding/`, `ui/`
- Call Ollama for each module (timeout: 600 seconds by default)
- Write to `docs/modules/{module_name}.md`
- Print progress and timestamps

### Preview without generating
```bash
python tools/gen_docs.py --dry-run
```

Shows the prompts that will be sent to Ollama. Good for:
- Checking if AST extraction looks complete
- Estimating how long generation will take
- Validating Ollama connectivity

### Regenerate single module
```bash
python tools/gen_docs.py --scope ranking
```

Useful after large refactoring of one module.

## Configuration

### Timeout

Located in `config/settings.yaml`:

```yaml
ollama:
  model: "qwen2.5"
  base_url: "http://localhost:11434"
  timeout_seconds: 600  # 10 minutes (default)
```

**Increase timeout on slow hardware:**

- **Slow laptop (2-core CPU):** 1200 seconds (20 min)
- **Moderate desktop (4-core CPU):** 600 seconds (10 min) — default
- **Fast machine (8+ cores):** 300 seconds (5 min)

**Estimate total runtime:**
- 4 modules × 2-5 minutes per module (depending on hardware and prompt length)
- Add ~30 seconds per module for AST extraction
- Example: 4 modules × 3 min = 12 minutes total on modest hardware

### Temperature

Currently hardcoded to 0.3 (low randomness for consistency). Can be exposed to `settings.yaml` if variation is desired.

## Output

Generated pages are written to `docs/modules/{module_name}.md` with:

```markdown
# {Module Title}

**Module:** `{module_name}/`

## Overview
## Key Components
## Workflow
## Configuration
## Dependencies
## Error Handling
```

Pages are automatically included in `mkdocs.yml` navigation.

## Error Handling

### Ollama not running
```
[CHECK] Checking Ollama at http://localhost:11434...
[ERR] Ollama is not reachable. Ensure Ollama is running at http://localhost:11434
```

**Fix:** Start Ollama (`ollama serve` or Windows service)

### Timeout during generation
```
[WARN] Ollama timeout (attempt 1/3, waited 600s)
[WARN] Ollama timeout (attempt 2/3, waited 600s)
[WARN] Ollama timeout (attempt 3/3, waited 600s)
[ERR] Failed to generate content for ranking
```

**Solutions:**
1. Increase `timeout_seconds` in `config/settings.yaml` (e.g., 1200)
2. Reduce prompt complexity (currently not possible; all 7 features included)
3. Upgrade hardware or offload Ollama to faster machine

### Missing Python files
```
[WARN] No Python files found in /path/to/module
```

Occurs if module directory is empty or doesn't exist. Expected for newly-created modules.

## Workflow: End-to-End

1. **Make code changes** in `ingestion/`, `ranking/`, etc.
2. **Run dry-run** to preview: `python tools/gen_docs.py --dry-run`
3. **Generate** when ready: `python tools/gen_docs.py`
4. **Review** generated `docs/modules/*.md` for accuracy
5. **Fix template** if quality is inconsistent (edit `build_prompt()`)
6. **Commit** generated docs: `git add docs/modules && git commit -m "docs(modules): regenerate"`

## Architecture: How It Works

### 1. AST Extraction (`ModuleExtractor` class)

Walks the AST of each Python file in the module:

```python
class ModuleExtractor(ast.NodeVisitor):
    def visit_ClassDef(self, node):
        # Extract class name, docstring, methods
    
    def visit_FunctionDef(self, node):
        # Extract function name, args, docstring
    
    def visit_ImportFrom(self, node):
        # Extract imports
```

**Output example:**
```json
{
  "module_name": "ranking",
  "classes": [
    {
      "name": "Rocchio",
      "docstring": "...",
      "methods": ["update_profile", "score_jobs"]
    }
  ],
  "functions": [
    {
      "name": "compute_ndcg",
      "args": ["predictions", "labels", "k"],
      "docstring": "..."
    }
  ]
}
```

### 2. Prompt Building (`build_prompt()` function)

Combines AST info into an LLM prompt:

```
You are a technical documentation writer...

Module: ranking
Classes: Rocchio (methods: update_profile, score_jobs), Selector (...)
Functions: compute_ndcg(predictions, labels, k), ...

Generate a well-structured Markdown page with:
1. Overview
2. Key Classes
3. Key Functions
4. Workflow / Usage
5. Configuration
6. Dependencies
7. Error Handling
```

### 3. Ollama Call (`generate_with_ollama()`)

Sends prompt to Ollama HTTP API:

```python
POST http://localhost:11434/api/generate
{
  "model": "qwen2.5",
  "prompt": "You are a technical...",
  "stream": false,
  "temperature": 0.3
}
```

Returns Markdown prose (~1000-2000 words per module).

### 4. Output (`generate_module_docs()`)

Prepends title and module path, writes to file:

```markdown
# Ranking & Model Training

**Module:** `ranking/`

[Generated prose here...]
```

## Maintenance

### Updating documentation quality

If generated docs are inconsistent or too verbose:

1. Edit the `build_prompt()` function in `gen_docs.py`
2. Adjust instructions (e.g., "Be more concise", "Focus on X")
3. Regenerate: `python tools/gen_docs.py`

### Disabling module

To temporarily skip a module from generation, edit `MODULES_TO_DOCUMENT`:

```python
MODULES_TO_DOCUMENT = [
    ("ingestion", "Job Scraping & Embedding Pipeline"),
    # ("ranking", "Ranking & Model Training"),  # Temporarily disabled
    ("onboarding", "User Onboarding Wizard"),
    ("ui", "Streamlit User Interface"),
]
```

Then: `python tools/gen_docs.py`

### Extracting more details

Currently extracts:
- Classes and their methods (names only)
- Top-level functions and their args
- Module docstrings
- Imports

Could be extended to:
- Method signatures and docstrings (currently not extracted)
- Class inheritance chains
- Type hints
- Usage examples

## Troubleshooting

### Q: Generation is too slow
**A:** Increase `timeout_seconds` in `settings.yaml`, or run on more powerful machine. With 4 modules × 3 min average, expect ~12 min total.

### Q: Output is generic or unhelpful
**A:** Edit `build_prompt()` to add more context or constraints. Regenerate with `python tools/gen_docs.py`.

### Q: I want to manually edit a page and keep it updated
**A:** The generator will overwrite it on next run. Instead, create a separate `.md` file in `docs/architecture/` or `docs/guides/` for manual content.

### Q: How do I preview docs locally?
**A:** After generation, run:
```bash
pip install mkdocs-material
mkdocs serve
```
Then visit `http://localhost:8000` in browser.

## Future Enhancements

- [ ] Stream responses from Ollama for real-time progress
- [ ] Extract method signatures and docstrings
- [ ] Support for Markdown diagrams (Mermaid) in generated docs
- [ ] Diff-based updates (only regenerate if code changed)
- [ ] Integration with CI/CD to auto-regenerate on `develop` branch push
