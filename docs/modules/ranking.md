# Ranking & Model Training

**Module:** `ranking/`

# Ranking Module Documentation

## Overview

The `ranking` module is a crucial component of the 'Ranking & Model Training' subsystem in Junto. It updates user profile embeddings using the Rocchio algorithm and provides functions for scoring job recommendations based on these embeddings.

## Key Functions

### 1. `update_profile_embedding(profile_id, alpha, beta, gamma)`

Ricalcola il `profile_embedding` utilizzando l'algoritmo di Rocchio e lo salva nel database. Questa funzione aggiorna il vettore profilo in base a valutazioni positive e negative.

```python
def update_profile_embedding(profile_id, alpha, beta, gamma):
    # Implementation details here
```

### 2. `get_scores(profile_id)`

Restituisce i punteggi per tutti i job non ancora valutati basandosi sul vettore profilo corrente.

```python
def get_scores(profile_id):
    # Implementation details here
```

### 3. `_score_rocchio(job_ids, profile_embedding)`

Internal function that scores jobs based on the Rocchio algorithm. No public docstring.

```python
def _score_rocchio(job_ids, profile_embedding):
    # Implementation details here
```

### 4. `_score_lgbm(job_ids, profile_embedding, model_blob, profile_data)`

Internal function that scores jobs using a LightGBM model. No public docstring.

```python
def _score_lgbm(job_ids, profile_embedding, model_blob, profile_data):
    # Implementation details here
```

### 5. `_cosine(a, b)`

Internal function to compute the cosine similarity between two vectors. No public docstring.

```python
def _cosine(a, b):
    # Implementation details here
```

### 6. `_load_lgbm_blob(conn)`

Internal function to load a LightGBM model from the database. No public docstring.

```python
def _load_lgbm_blob(conn):
    # Implementation details here
```

### 7. `build_digest(profile_id, n, epsilon, exploration_offset)`

Generates a list of job IDs for the current session based on user preferences and past interactions.

```python
def build_digest(profile_id, n, epsilon, exploration_offset):
    # Implementation details here
```

### 8. `maybe_retrain(profile_id, min_feedback)`

Trains a new LightGBM model if there are enough feedback instances available for the profile. Returns True if a new model was trained.

```python
def maybe_retrain(profile_id, min_feedback):
    # Implementation details here
```

### 9. `_build_features(conn, profile_embedding, profile_data)`

Internal function to build features from user data and embedding. No public docstring.

```python
def _build_features(conn, profile_embedding, profile_data):
    # Implementation details here
```

### 10. `_compute_ndcg(y_true, y_pred, k)`

Internal function to compute Normalized Discounted Cumulative Gain (NDCG). No public docstring.

```python
def _compute_ndcg(y_true, y_pred, k):
    # Implementation details here
```

## Workflow / Usage

1. **Update Profile Embedding**: When a user provides feedback on job recommendations, the `update_profile_embedding` function is called to update their profile embedding using the Rocchio algorithm.
2. **Score Jobs**: The updated embedding is then used by `get_scores` to score jobs and generate recommendation lists for the user.
3. **Retraining Model**: Periodically or based on certain conditions (`min_feedback`), a new LightGBM model may be trained via `maybe_retrain`, improving future recommendations.

## Configuration

- `settings.yaml`: Contains parameters like `alpha`, `beta`, `gamma` values, and minimum feedback threshold for retraining models. These are passed as arguments to the relevant functions.

## Dependencies

- `logging`
- `numpy (np)`
- `db.connection.get_connection`
- `pickle`
- `datetime.date_type`

## Error Handling

The module logs errors using Python's built-in logging library, ensuring that any issues during profile updates or model training are captured and logged for debugging. Errors in external dependencies like database connectivity or model loading are also caught and handled appropriately to maintain the stability of the recommendation engine.

---
