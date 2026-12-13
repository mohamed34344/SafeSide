.PHONY: setup api web test e2e eval
setup:      ## migrations + lossless import + seeds + admin
	cd backend && python -m scripts.setup_db
api:
	cd backend && uvicorn app.main:app --reload --port 8000
web:
	cd frontend && npm install && npm run dev
test:
	cd backend && python -m pytest
e2e:        ## needs api + web running and `pip install playwright && playwright install chromium`
	python e2e/walkthrough.py
eval:       ## accuracy/speed of the REAL model configured in .env
	cd backend && python -m scripts.eval_agent
