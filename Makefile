.PHONY: install demo test docs clean
install:
	python -m pip install -r requirements.txt
demo:
	python -m src.generate
	python -m src.run_pipeline --batch 1
	python -m src.run_pipeline --batch 2
test:
	python -m pytest -q tests/python
docs:
	dbt docs generate --profiles-dir .
	dbt docs serve --profiles-dir .
clean:
	rm -rf data warehouse target logs
