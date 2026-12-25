import numpy as np
import pytest

from src.modules.rag.store import NumpyStore, make_store

pytest.importorskip("qdrant_client")


def data(n=300, d=16):
    rng = np.random.default_rng(0)
    v = rng.normal(size=(n, d)).astype("float32")
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    kinds = np.array(["report", "recall", "complaint"] * (n // 3))
    return v, kinds, [f"d{i}" for i in range(n)]


def settings(**extra):
    return {"embedding": {"model": "m"}, "vector_store": {"backend": "qdrant", "path": "q", "collection": "t", "exact": True, **extra}}


def test_qdrant_matches_numpy(tmp_path):
    v, kinds, ids = data()
    ref, store = NumpyStore(v, kinds), make_store(settings(), tmp_path, v, kinds, ids)
    try:
        for i in range(0, 300, 37):
            for kind in (None, "recall", "complaint"):
                assert store.search(v[i], 10, kind) == ref.search(v[i], 10, kind)
    finally:
        store.close()


def test_qdrant_filters_by_kind(tmp_path):
    v, kinds, ids = data()
    store = make_store(settings(), tmp_path, v, kinds, ids)
    try:
        assert all(kinds[r] == "report" for r in store.search(v[1], 20, "report"))
    finally:
        store.close()


def test_resyncs_only_when_documents_change(tmp_path):
    v, kinds, ids = data()
    make_store(settings(), tmp_path, v, kinds, ids).close()
    marker = tmp_path / "q" / "t.fingerprint"
    first = marker.stat().st_mtime_ns
    make_store(settings(), tmp_path, v, kinds, ids).close()
    assert marker.stat().st_mtime_ns == first          # same documents: nothing rewritten
    w = v.copy()
    w[0] = -w[0]
    store = make_store(settings(), tmp_path, w, kinds, ids)
    try:
        assert marker.read_text() != ""
        assert store.search(w[0], 1) == [0]
    finally:
        store.close()


def test_default_backend_is_numpy(tmp_path):
    v, kinds, ids = data(9)
    assert make_store({"embedding": {"model": "m"}}, tmp_path, v, kinds, ids).name == "numpy"
    with pytest.raises(ValueError):
        make_store({"vector_store": {"backend": "x"}, "embedding": {"model": "m"}}, tmp_path, v, kinds, ids)
