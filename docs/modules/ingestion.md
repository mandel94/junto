# Job Scraping & Embedding Pipeline

**Module:** `ingestion/`

# Ingestion Module Documentation

## Overview
The `ingestion` module is a crucial component of Junto's Job Scraping & Embedding Pipeline subsystem. It handles the embedding and storage of job descriptions to facilitate efficient search and retrieval using sentence embeddings.

## Key Functions
### `_get_model()`
- **Purpose:** Initializes and returns the sentence transformer model.
- **Usage:** Not directly exposed, used internally by other functions.

### `embed_texts(texts)`
- **Purpose:** Returns L2-normalised embeddings for a list of texts.
- **Example:**
  ```python
  embeddings = embed_texts(["Software Engineer", "Data Scientist"])
  print(embeddings.shape)  # (2, 768)
  ```

### `embed_single(text)`
- **Purpose:** Returns L2-normalised embedding for a single text.
- **Example:**
  ```python
  embedding = embed_single("Full Stack Developer")
  print(embedding.shape)  # (768,)
  ```

### `_load_config()`
- **Purpose:** Loads configuration settings. No public docstring.

### `generate_queries(profile_text, onboarding_answers)`
- **Purpose:** Uses a local LLM to generate 5–8 search queries based on the provided profile and answers.
- **Usage:**
  ```python
  queries = generate_queries("Software Engineer", {"location": "San Francisco"})
  print(queries)  # List of generated queries
  ```

### `_fallback_queries(role, location, work_mode)`
- **Purpose:** Provides deterministic fallback queries when the LLM is unavailable.
- **Usage:**
  ```python
  fallback_queries = _fallback_queries("Data Analyst", "Berlin", "Remote")
  print(fallback_queries)  # List of fallback queries
  ```

### `scrape_and_store(queries, results_per_query, hours_old, sites)`
- **Purpose:** Scrapes job listings based on the provided queries and stores new jobs in the database.
- **Return Value:** Number of new jobs stored.

### `_upsert_jobs(conn, df)`
- **Purpose:** Inserts or updates job records in the database, skipping duplicates.
- **Return Value:** Number of rows inserted.

### `_embed_new_jobs(conn, batch_size)`
- **Purpose:** Calculates and stores embeddings for new job listings without existing embeddings.
- **Usage:**
  ```python
  _embed_new_jobs(conn, 100)
  ```

### `_truncate(val, max_len)`
- **Purpose:** Truncates a string to the specified length.

### `_to_bool(val)`
- **Purpose:** Converts a value to a boolean.

### `_to_float(val)`
- **Purpose:** Converts a value to a float.

### `_to_date(val)`
- **Purpose:** Converts a value to a date object.

## Workflow / Usage
1. **Load Configuration**: Load necessary settings from `config/settings.yaml`.
2. **Generate Queries**: Use the LLM or fallback queries to generate search terms.
3. **Scrape and Store Jobs**: Scrape job listings using the generated queries, store new jobs in the database, and calculate embeddings for newly added records.

## Dependencies
- `numpy` (`np`)
- `sentence_transformers`
- `json`
- `logging`
- `pathlib`

## Error Handling
- Errors are logged via the `logging` module.
- Fallback mechanisms ensure that the pipeline can continue even if the LLM is unavailable or returns unexpected results.
