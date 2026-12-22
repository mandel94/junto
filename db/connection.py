import os
from dotenv import load_dotenv

try:
    import psycopg2
    from pgvector.psycopg2 import register_vector
except ImportError:  # pragma: no cover - ambienti minimali (es. container demo senza PostgreSQL)
    psycopg2 = None
    register_vector = None

load_dotenv()


def get_connection():
    """Return a new psycopg2 connection with pgvector registered."""
    if psycopg2 is None or register_vector is None:
        raise RuntimeError(
            "psycopg2/pgvector non disponibili: usa JUNTO_DEMO_MODE=1 oppure installa le dipendenze DB."
        )
    conn = psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.getenv("DB_NAME", "junto"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD", ""),
    )
    register_vector(conn)
    return conn


def vec_to_list(value) -> list[float]:
    """
    Converte un vettore letto dal DB in lista di float.

    La forma restituita dal driver dipende dalla versione di pgvector: può essere
    un oggetto con .to_list() oppure un numpy.ndarray (con .tolist()). Usare sempre
    questa funzione invece di chiamare direttamente .to_list().
    """
    if hasattr(value, "to_list"):
        return [float(x) for x in value.to_list()]
    return [float(x) for x in value]
