import os
import psycopg2
from pgvector.psycopg2 import register_vector
from dotenv import load_dotenv

load_dotenv()


def get_connection() -> psycopg2.extensions.connection:
    """Return a new psycopg2 connection with pgvector registered."""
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
