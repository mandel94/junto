"""
Scelta del modello di ranking: lo sceglie l'utente, il training non lo cambia.

Usa il DB reale con un profilo e annunci di prova (id che iniziano per `__mc_`),
cancellati sempre a fine test. Saltati se il DB non è raggiungibile.
"""
import numpy as np
import pytest

VECTOR = "[" + ",".join(["0.1"] * 768) + "]"
JOB_PREFIX = "__mc_"


def _phase(profile_id: int) -> str:
    from db.connection import get_connection
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT model_phase FROM user_profile WHERE id = %s", (profile_id,))
            return cur.fetchone()[0]
    finally:
        conn.close()


@pytest.fixture
def profile_id():
    try:
        from db.connection import get_connection
        from db.profiles import delete_profile
        conn = get_connection()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"database non raggiungibile: {exc}")
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO user_profile (name, onboarding_answers, profile_text, profile_embedding, model_phase)
            VALUES ('__mc_test_profile', '{}', 'test', %s::vector, 'rocchio') RETURNING id
            """,
            (VECTOR,),
        )
        pid = cur.fetchone()[0]
    conn.commit()
    conn.close()
    yield pid
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM jobs WHERE external_id LIKE %s", (f"{JOB_PREFIX}%",))
        conn.commit()
    finally:
        conn.close()
    delete_profile(pid)


def _add_feedback(profile_id: int, n: int) -> None:
    """n annunci valutati dal profilo, con voti distribuiti da 1 a 5."""
    from db.connection import get_connection
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            for i in range(n):
                cur.execute(
                    "INSERT INTO jobs (source, external_id, title) VALUES ('linkedin', %s, 'Test') RETURNING id",
                    (f"{JOB_PREFIX}{profile_id}_{i}",),
                )
                job_id = cur.fetchone()[0]
                cur.execute(
                    "INSERT INTO feedback (job_id, rating, profile_id) VALUES (%s, %s, %s)",
                    (job_id, 1 + i % 5, profile_id),
                )
        conn.commit()
    finally:
        conn.close()


def test_chosen_model_is_saved_and_read_back(profile_id):
    from db.profiles import set_model_phase

    set_model_phase(profile_id, "lgbm")
    assert _phase(profile_id) == "lgbm"

    set_model_phase(profile_id, "rocchio")
    assert _phase(profile_id) == "rocchio"


def test_unknown_model_is_rejected(profile_id):
    from db.profiles import set_model_phase

    with pytest.raises(ValueError):
        set_model_phase(profile_id, "xgboost")
    assert _phase(profile_id) == "rocchio"


def test_training_saves_checkpoint_without_switching_model(profile_id, monkeypatch):
    """Il training salva il modello, ma il modello attivo resta quello scelto dall'utente."""
    from db.profiles import has_model_checkpoint
    from ranking import trainer

    _add_feedback(profile_id, 30)
    rng = np.random.default_rng(0)
    X = rng.random((30, 7))
    y = X[:, 0]  # target correlato alla prima feature: il modello deve migliorare il checkpoint zero
    monkeypatch.setattr(trainer, "_build_features", lambda *a, **kw: (X, y))

    assert trainer.maybe_retrain(profile_id, min_feedback=30) is True
    assert has_model_checkpoint(profile_id)
    assert _phase(profile_id) == "rocchio"
