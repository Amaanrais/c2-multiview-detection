# Pipeline steps, in order. Finished training runs are skipped, so `make train` can be stopped and resumed.
PY = uv run python -m src

.PHONY: help download data features train evaluate external rq2 figures
help:            ## show the commands
	@grep -E '^[a-z0-9]+:.*##' Makefile | sed 's/:.*##/ -/'
download:        ## 0. download CESNET-CC25 (15 GB) -> data/raw/cc25/, and unpack the botnet flows
	$(PY).dataset.download cc25
data:            ## 1. raw CC25 -> data/interim/cc25/flows.parquet
	$(PY).dataset.cc25
features:        ## 2. flows -> data/processed/cc25/features.parquet
	$(PY).features.build cc25
train:           ## 3. train all models -> models/, metrics -> reports/results/runs/
	$(PY).modeling.train
evaluate:        ## 4. D-12 verdicts and bootstrap -> reports/results/
	$(PY).evaluation.report
external:        ## 5. IoT-23 external test (D-19): downloads 23 GB; needs Docker and the saved models
	$(PY).dataset.download iot23
	test -f data/interim/iot23/inventory_c2.csv || $(PY).dataset.iot23_inventory
	docker image inspect ipfixprobe > /dev/null 2>&1 || docker build -t ipfixprobe docker/ipfixprobe
	$(PY).dataset.iot23 34-1 39-1 43-1 49-1 honeypot-4-1 honeypot-5-1
	$(PY).features.build external
	$(PY).evaluation.external_test
rq2:             ## 6. RQ2: delay, cost and evasion (D-22), from the saved models
	$(PY).evaluation.rq2 check
	$(PY).evaluation.rq2 delay
	$(PY).evaluation.rq2 evasion
	POLARS_MAX_THREADS=1 $(PY).evaluation.rq2 cost
figures:         ## 7. Figure 2 of the paper, from the committed results -> reports/figures/
	$(PY).visualization.paper_figures
