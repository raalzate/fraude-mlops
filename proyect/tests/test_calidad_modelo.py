"""Calidad del modelo como señal del gate (antes la decidía un humano mirando metrics.json).

Los pisos viven en config.yml → quality. Si el champion registrado no los cumple, el gate
se pone rojo; y `decidir_promocion` impide que un modelo así llegue a champion.
"""
import json
from pathlib import Path

import pytest

from src.train import bajo_el_piso, decidir_promocion

BUENO = {"roc_auc": 0.95, "pr_auc": 0.55, "recall_at_review": 0.80}


def _champion(cfg) -> dict:
    modelos = Path(cfg["model"]["store_path"])
    version = json.loads((modelos / "registry.json").read_text())["champion"]
    return json.loads((modelos / version / "metrics.json").read_text())


def test_el_champion_registrado_cumple_el_piso(cfg):
    assert bajo_el_piso(_champion(cfg), cfg) == []


def test_el_piso_esta_declarado(cfg):
    assert {"min_roc_auc", "min_pr_auc", "min_recall_at_review"} <= set(cfg["quality"])


@pytest.mark.parametrize("metrica", ["roc_auc", "pr_auc", "recall_at_review"])
def test_un_retador_bajo_el_piso_no_se_promueve_ni_siendo_el_primero(cfg, metrica):
    malo = dict(BUENO, **{metrica: 0.10})
    promovido, motivo = decidir_promocion(malo, champ_score=None, cfg=cfg)
    assert not promovido
    assert metrica in motivo


def test_primer_modelo_que_cumple_se_promueve(cfg):
    assert decidir_promocion(BUENO, champ_score=None, cfg=cfg)[0]


def test_retador_que_empeora_al_champion_no_se_promueve(cfg):
    tolerancia = cfg["promotion"]["min_improvement"]
    champ = BUENO["pr_auc"] - tolerancia + 0.01   # el retador queda 0.01 por debajo de lo tolerado
    assert not decidir_promocion(BUENO, champ_score=champ, cfg=cfg)[0]


def test_retador_dentro_de_la_tolerancia_se_promueve(cfg):
    champ = BUENO["pr_auc"] - cfg["promotion"]["min_improvement"]   # justo en el borde
    assert decidir_promocion(BUENO, champ_score=champ, cfg=cfg)[0]
