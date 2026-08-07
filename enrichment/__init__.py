"""Job enrichment pipeline.

Two layers, both stored pre-computed on the `jobs` table and never
recomputed at render time:

- `heuristic` : cheap regex/keyword tagging that runs on every scraped job
- `extractor` : LLM narrative extraction (key points + verbatim sentences)
                that runs only on the current top-ranked candidate pool,
                with one-at-a-time on-demand enrichment for exploration jobs
"""
