# Timeout Configuration for gen_docs.py

## Problem

The default timeout of 120 seconds (2 minutes) in the original `gen_docs.py` was too short for:

- **Slow hardware** (2-4 core CPUs with limited RAM)
- **Long prompts** for complex modules
- **Ollama under load** with multiple models in memory

With slow CPUs, a single module documentation generation can take 3-5 minutes, causing timeouts and failures.

## Solution

The timeout is now **configurable** in `config/settings.yaml`:

```yaml
ollama:
  model: "qwen2.5"
  base_url: "http://localhost:11434"
  timeout_seconds: 600  # 10 minutes (default)
```

## Recommended Settings

| Hardware Profile | CPU | RAM | Recommended Timeout |
|---|---|---|---|
| **Budget Laptop** | 2-4 cores | 8 GB | `1800s` (30 min) |
| **Office Desktop** | 4-6 cores | 16 GB | `900s` (15 min) |
| **Workstation** | 8+ cores | 32+ GB | `600s` (10 min) |
| **Gaming PC / Ryzen** | 8-16 cores | 16+ GB | `300-600s` (5-10 min) |

### How to Adjust

Edit `config/settings.yaml`:

```yaml
ollama:
  model: "qwen2.5"
  base_url: "http://localhost:11434"
  timeout_seconds: 1200  # Change this to match your hardware
```

Then run:
```bash
python tools/gen_docs.py
```

## Timing Estimates

**4 modules total:**

| Hardware | Time per Module | Total Time (4 modules) | Timeout |
|---|---|---|---|
| 2-core laptop (slow) | 4-5 min | ~18-20 min | `1800s` |
| 4-core desktop (moderate) | 2-3 min | ~10-12 min | `900s` |
| 8+ core workstation (fast) | 1-2 min | ~5-8 min | `600s` |

**Test your actual hardware:**

```bash
# Preview (fast, < 10s)
python tools/gen_docs.py --dry-run

# Single module (good indicator of speed)
python tools/gen_docs.py --scope ingestion

# All modules
time python tools/gen_docs.py
```

## Error Messages

### "Ollama timeout (attempt 1/3, waited 600s)"

Your prompt is taking longer than the configured timeout. **Solution:**

1. Check actual generation time: `time python tools/gen_docs.py --scope ranking`
2. Add 30-60 seconds buffer and update `timeout_seconds` in `settings.yaml`
3. Verify Ollama is not busy with other tasks
4. Ensure machine has enough free RAM (16 GB recommended)

### "Failed to generate content for {module}"

Generation timed out 3 times in a row. **Solutions:**

1. Increase `timeout_seconds` to 1200 or 1800
2. Free up RAM (close other apps, especially browsers)
3. Ensure Ollama is running: `ollama serve` or check Windows service
4. Try with `--scope` for a single module first
5. Consider running on a faster machine if consistently timing out

## Implementation Details

The timeout is loaded at runtime from `settings.yaml`:

```python
# In tools/gen_docs.py
OLLAMA_TIMEOUT_SECONDS = SETTINGS.get("ollama", {}).get("timeout_seconds", 600)

# Used in Ollama call
response = requests.post(url, json=payload, timeout=OLLAMA_TIMEOUT_SECONDS)
```

If `timeout_seconds` is missing, defaults to **600 seconds (10 minutes)**.

## Changelog

- **Before:** Fixed 120-second timeout; failed on slow hardware
- **After:** Configurable timeout with 600-second default; adjustable in settings.yaml
