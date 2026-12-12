setup:
	python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
data:
	python data/generate_data.py
train:
	python -m src.train
drift:
	python -m monitor.drift
test:
	python -m pytest -q
api:
	uvicorn app.main:app --reload --port 8000
docker:
	docker build -t fraudguard . && docker run --rm -p 8000:8000 -v $$PWD/models:/app/models fraudguard
# La infraestructura es OTRO proyecto (../infra): desde acá sólo se delega.
deploy:
	bash ../infra/deploy.sh
destroy:
	bash ../infra/deploy.sh destroy
# El arnés vive en la raíz del repo (un nivel arriba): mismo gate que corre CI
gate:
	cd .. && node scripts/gate.mjs
gate-fast:
	cd .. && node scripts/gate.mjs fast
.PHONY: setup data train drift test api docker deploy destroy gate gate-fast
