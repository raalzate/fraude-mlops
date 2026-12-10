"""src.train de punta a punta, offline y en un directorio temporal (nunca toca models/ real)."""
import copy

import pytest
import yaml

from data.generate_data import generate
from src import storage, train


@pytest.fixture
def entorno(tmp_path, monkeypatch, cfg):
    monkeypatch.setattr(storage, "BUCKET", None)
    monkeypatch.setattr(storage, "LOCAL_ROOT", tmp_path)
    (tmp_path / "data").mkdir()
    generate(4_000, seed=1).to_csv(tmp_path / "data/train.csv", index=False)
    generate(2_000, seed=2).to_csv(tmp_path / "data/test.csv", index=False)
    c = copy.deepcopy(cfg)
    c["data"].update(train_path="data/train.csv", test_path="data/test.csv")
    c["model"]["params"]["max_iter"] = 50   # rápido: acá se prueba el flujo, no la calidad

    def correr(**quality):
        c["quality"] = quality
        ruta = tmp_path / "config.yml"
        ruta.write_text(yaml.safe_dump(c))
        return train.run(str(ruta))

    return correr


def test_registra_version_con_modelo_metricas_y_referencia(entorno):
    r = entorno(min_roc_auc=0.0)
    v = r["version"]
    for archivo in ("model.joblib", "metrics.json", "reference.json"):
        assert storage.read_bytes(f"models/{v}/{archivo}")
    assert storage.read_json(f"models/{v}/metrics.json")["n_test"] == 2_000


def test_primer_modelo_que_cumple_el_piso_es_champion(entorno):
    r = entorno(min_roc_auc=0.0)
    reg = storage.read_json("models/registry.json")
    assert r["promoted"] and reg["champion"] == r["version"]
    assert reg["history"][-1]["motivo"]


def test_modelo_bajo_el_piso_queda_registrado_pero_no_es_champion(entorno):
    r = entorno(min_roc_auc=1.01)   # piso imposible
    reg = storage.read_json("models/registry.json")
    assert not r["promoted"]
    assert reg["champion"] is None
    assert "bajo el piso" in reg["history"][-1]["motivo"]
