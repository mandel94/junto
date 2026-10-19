"""Conversione dei vettori letti dal DB: indipendente dalla forma restituita dal driver."""
import numpy as np

from db.connection import vec_to_list


class _FakePgVector:
    """Imita l'oggetto Vector di pgvector (metodo to_list)."""

    def __init__(self, values):
        self._values = values

    def to_list(self):
        return list(self._values)


def test_vec_to_list_from_numpy_array():
    assert vec_to_list(np.array([0.1, 0.2], dtype=np.float32)) == [
        float(np.float32(0.1)), float(np.float32(0.2))
    ]


def test_vec_to_list_from_pgvector_like_object():
    assert vec_to_list(_FakePgVector([1, 2, 3])) == [1.0, 2.0, 3.0]


def test_vec_to_list_from_plain_list():
    assert vec_to_list([0.5, 1]) == [0.5, 1.0]
