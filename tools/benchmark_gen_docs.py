#!/usr/bin/env python3
"""
Benchmark script to test gen_docs.py performance on your hardware.

Usage:
    python tools/benchmark_gen_docs.py

This will:
1. Run gen_docs.py on a single module to estimate generation speed
2. Suggest optimal timeout_seconds value for your hardware
3. Estimate total time for all 4 modules
"""

import subprocess
import time
import sys
from pathlib import Path

def benchmark_single_module():
    """Run gen_docs on a single module and measure time."""
    print("=" * 70)
    print("BENCHMARK: gen_docs.py performance on your hardware")
    print("=" * 70)
    print()
    print("Testing single module (ingestion) to estimate speed...")
    print("This will generate documentation for the ingestion module.")
    print()
    
    start = time.time()
    result = subprocess.run(
        [sys.executable, "tools/gen_docs.py", "--scope", "ingestion"],
        cwd=Path(__file__).parent.parent,
        capture_output=True,
        text=True
    )
    elapsed = time.time() - start
    
    if result.returncode != 0:
        print("ERROR during generation:")
        print(result.stderr)
        return None
    
    print(result.stdout)
    print()
    print("=" * 70)
    print(f"TIME ELAPSED: {elapsed:.1f} seconds ({elapsed/60:.1f} minutes)")
    print("=" * 70)
    print()
    
    return elapsed


def recommend_timeout(single_module_time):
    """Recommend timeout based on single module time."""
    
    # Add 30% buffer for slower modules + retries
    estimated_per_module = single_module_time * 1.3
    
    # 4 modules total
    total_estimated = estimated_per_module * 4
    
    # Recommend timeout with 50% buffer for safety
    recommended_timeout = int(estimated_per_module * 1.5)
    
    # Round up to nearest 300s (5 min) for convenience
    recommended_timeout = ((recommended_timeout + 299) // 300) * 300
    
    print("RECOMMENDATION:")
    print(f"  Single module time:      {single_module_time:.1f}s")
    print(f"  Estimated per module:    {estimated_per_module:.1f}s")
    print(f"  Estimated total (4 mods): {total_estimated:.1f}s ({total_estimated/60:.1f} min)")
    print()
    print(f"  RECOMMENDED TIMEOUT: {recommended_timeout} seconds ({recommended_timeout/60:.0f} minutes)")
    print()
    print("HOW TO APPLY:")
    print(f"  Edit: config/settings.yaml")
    print(f"  Change: timeout_seconds: {recommended_timeout}")
    print()
    
    if recommended_timeout <= 600:
        print("  Hardware Profile: FAST (8+ cores) - uses default or less")
    elif recommended_timeout <= 900:
        print("  Hardware Profile: MODERATE (4-6 cores)")
    elif recommended_timeout <= 1200:
        print("  Hardware Profile: SLOW (2-4 cores)")
    else:
        print("  Hardware Profile: VERY SLOW (< 2 cores)")
    print()


def main():
    elapsed = benchmark_single_module()
    
    if elapsed is None:
        print("Benchmark failed. Check that:")
        print("  - Ollama is running at http://localhost:11434")
        print("  - settings.yaml exists")
        sys.exit(1)
    
    recommend_timeout(elapsed)
    
    print("=" * 70)
    print("NEXT STEPS:")
    print("  1. Update config/settings.yaml with recommended timeout")
    print("  2. Run: python tools/gen_docs.py")
    print("  3. Monitor the output and adjust if needed")
    print("=" * 70)


if __name__ == "__main__":
    main()
