SUT_REPO ?= $(abspath $(CURDIR)/../../raven2-network-video-stream)
COMPOSE = docker compose -f compose/docker-compose.testbed.yml

.PHONY: build-sut build up down smoke pin export-images pilot

build-sut:
	docker build -t raven-robot-link:local -f $(SUT_REPO)/robot-link/Dockerfile $(SUT_REPO)
	docker build -t raven-console-link:local -f $(SUT_REPO)/console-link/Dockerfile $(SUT_REPO)
	docker build -t raven-sim-controller:local -f $(SUT_REPO)/sim-controller/Dockerfile $(SUT_REPO)

build:
	$(COMPOSE) build

up:
	./scripts/up.sh

down:
	./scripts/down.sh

smoke:
	./scripts/run_condition.sh smoke-b0 --duration 20

pin:
	./scripts/pin_sut.sh

pilot:
	./scripts/campaign.sh pilot

# Archive the exact built SUT images for deposit (exact reconstruction
# without relying on unpinned apt rebuilds).
export-images:
	mkdir -p data/sut-pin
	docker save raven-robot-link:local raven-console-link:local raven-sim-controller:local \
	  | gzip > data/sut-pin/sut-images.tar.gz
	sha256sum data/sut-pin/sut-images.tar.gz
