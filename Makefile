CITY ?= delhi
YEAR ?= 2025
SNAPSHOT ?= data/$(CITY)_$(YEAR)_street_food
TARGET ?= $(if $(filter delhi,$(CITY)),137,100)
REVIEW_THROUGH ?= 495
FRAME_PYTHON = uv run --no-project --with-requirements requirements-frames.txt python

.PHONY: paper capture status monthly-plan monthly-collect combine
paper: dining-parties
	python3 scripts/manuscript_tables.py $(SNAPSHOT) --target $(TARGET)
	cd ms && latexmk -Werror -xelatex -interaction=nonstopmode -halt-on-error main.tex

capture:
	$(FRAME_PYTHON) scripts/duration_draw.py $(SNAPSHOT) --target $(TARGET) --images-only --follow-reviews --review-through $(REVIEW_THROUGH)

status:
	$(FRAME_PYTHON) scripts/duration_draw.py $(SNAPSHOT) --target $(TARGET) --status

monthly-plan:
	python3 scripts/collect_candidates.py plan --city $(CITY) --year $(YEAR) --topic street_food --monthly --max-results 50

monthly-collect:
	python3 scripts/collect_candidates.py collect --snapshot $(SNAPSHOT)/waves/monthly50 --city $(CITY) --year $(YEAR) --topic street_food --monthly --max-results 50

combine:
	$(FRAME_PYTHON) scripts/combine_waves.py --reuse-first $(SNAPSHOT)_combined $(SNAPSHOT) $(SNAPSHOT)/waves/monthly50

.PHONY: inventory
BASELINE ?= $(if $(filter delhi137,$(CITY)$(TARGET)),$(SNAPSHOT)/runs/delhi137_per_minute/baseline_37.csv)
inventory:
	python3 scripts/build_analysis_frames.py $(SNAPSHOT) $(SNAPSHOT)/runs/$(DRAW)/selected.csv --draw $(DRAW) --coder uncoded --frame-root $(SNAPSHOT)/frames/per_minute $(if $(BASELINE),--since $(BASELINE))

MUSE_PACKAGE ?= museclient @ git+https://github.com/gojiplus/museclient@2063b1bb1b58a396509b2ca0f3ca52c27138a648
MUSE_PYTHON = uv run --no-project --with-requirements requirements-frames.txt --with "$(MUSE_PACKAGE)" python
DRAW = $(CITY)$(TARGET)_per_minute
ROSTER = $(SNAPSHOT)/analysis/$(CITY)$(TARGET)_dining/muse
DINERS = $(SNAPSHOT)/analysis/$(CITY)$(TARGET)_apparent_diners/muse
FRAME_INDEX = $(SNAPSHOT)/analysis/$(DRAW)/uncoded/$(CITY)_$(YEAR)_street_food_$(DRAW)_uncoded_frames.csv
PILOT = $(SNAPSHOT)/analysis/delhi30_apparent_diners/muse
NEW_CITIES = ho_chi_minh_city london dhaka karachi

.PHONY: muse muse-four-cities dining-parties city-discovery
muse-four-cities:
	$(MUSE_PYTHON) scripts/code_four_cities.py

muse:
	@test -n "$(CAP_USD)" || { echo "Set CAP_USD to the authorized cumulative Muse limit."; exit 1; }
	@test -s "$(FRAME_INDEX)"
	$(MUSE_PYTHON) scripts/code_dining_draw.py $(SNAPSHOT) $(SNAPSHOT)/runs/$(DRAW)/selected.csv --cap-usd $(CAP_USD)
	python3 scripts/summarize_dining.py $(FRAME_INDEX) $(SNAPSHOT)/coding_v5 $(ROSTER)
	$(MUSE_PYTHON) scripts/code_apparent_diners.py $(SNAPSHOT) $(ROSTER) --cap-usd $(CAP_USD)
	python3 scripts/summarize_apparent_diners.py $(SNAPSHOT) $(ROSTER) $(DINERS)
	python3 scripts/dining_parties.py $(DINERS) $(DINERS)/party_pair_reviews.csv --queue $(if $(filter delhi,$(CITY)),--seed $(PILOT)/party_pair_reviews.csv)

dining-parties:
	python3 scripts/dining_parties.py $(DINERS) $(DINERS)/party_pair_reviews.csv $(DINERS)

city-discovery:
	@set -e; for city in $(NEW_CITIES); do \
	    python3 scripts/collect_candidates.py collect --city $$city --year $(YEAR) --topic street_food; \
	    folder="data/$${city}_$(YEAR)_street_food"; \
	    test -f "$$folder/screening.csv" || python3 scripts/sample_videos.py queue "$$folder"; \
	done

.PHONY: archive
archive:
	python3 scripts/package_data.py $(SNAPSHOT) $(TARGET) $(SNAPSHOT)/runs/$(DRAW)/delhi-street-food-data.zip
