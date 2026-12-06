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
deploy:
	bash deploy.sh
destroy:
	cd infra && pulumi destroy --yes
.PHONY: setup data train drift test api docker deploy destroy
