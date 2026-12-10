"""Fixtures compartidas. Todas las pruebas corren offline (P4): sin BUCKET, sin AWS."""
import os

import pytest
import yaml

os.environ.setdefault("DISABLE_MLFLOW", "1")


@pytest.fixture(scope="session")
def cfg() -> dict:
    # Los umbrales y pisos se leen por clave, igual que en producción (P5): una prueba que
    # cablea 0.60 seguiría verde después de que alguien cambie el umbral en config.yml.
    with open("config.yml") as f:
        return yaml.safe_load(f)
