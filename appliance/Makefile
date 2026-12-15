# KIRA appliance — build the image, produce a bootable qcow2.
#
# Design and scope: docs/appliance-decision.md. This is the MVP only: no kiosk,
# no registry, no automatic updates.
#
#   make image      build the container image into rootful podman storage
#   make qcow2      convert it into output/qcow2/disk.qcow2
#   make run        boot that disk in QEMU (serial console, throwaway overlay)
#   make check      validate the helper, the units, the TOML, the shell itself
#                  (shellcheck + shfmt over appliance/ and scripts/) and the
#                  release verdicts, no build (test/run.sh against a stub engine)
#   make test       just the stub-engine scenarios
#   make mutants    break the appliance thirteen ways; the suite must notice each
#   make clean      remove output/
#
# Needs: podman, sudo, make, and about 15 GB of free disk. qemu-system-x86_64
# and edk2-ovmf are only needed for `make run`. Nothing is pushed anywhere.

FEDORA_VERSION ?= 44
NVIDIA_DRIVER  ?= nvidia-open
# Kernel-exact by design; must match the base image's kernel (PROGRESS.md "Version pins").
AKMODS_TAG     ?= main-44-7.1.9-200.fc44
IMAGE          ?= localhost/kira-appliance:latest
# Upstream publishes no version tags for this tool, so it is pinned by the
# digest tag it gives the current `latest` build.
BIB            ?= quay.io/centos-bootc/bootc-image-builder:sha256-a829b782ecee4764edcac472d5672a76f20002143618fcfbd17dc1cc7319e642
# Rootful on purpose: bootc-image-builder reads /var/lib/containers/storage, so
# the build and the conversion have to share it.
PODMAN         ?= sudo podman
ROOT           ?= $(abspath $(CURDIR)/..)
OUTPUT         ?= $(CURDIR)/output
# Everything shell in this directory, for the lint step in `check`, by wildcard
# rather than by list: a new appliance script, suite file or stub is linted the
# moment it appears, so the gate cannot be dodged by forgetting to add it here.
SHELL_FILES    := kira $(sort $(wildcard *.sh) $(wildcard test/*.sh) $(wildcard test/bin/*))
# The host-side scripts get the same gate. They are not in the image — the
# appliance carries its own copy of env.sh — but they are the same kind of shell,
# and two of the bugs this lint pass exists for were in this tree.
HOST_SHELL     := $(sort $(wildcard $(ROOT)/scripts/*.sh) $(wildcard $(ROOT)/scripts/*/*.sh) $(wildcard $(ROOT)/install-*.sh))
OVMF           ?= /usr/share/OVMF/OVMF_CODE.fd
# `make check STRICT=1` treats a missing tool as a failure instead of a skip.
STRICT         ?= 0

.PHONY: image qcow2 run check test mutants clean

image:
	$(PODMAN) build \
		--build-arg FEDORA_VERSION=$(FEDORA_VERSION) \
		--build-arg NVIDIA_DRIVER=$(NVIDIA_DRIVER) \
		--build-arg AKMODS_TAG=$(AKMODS_TAG) \
		--tag $(IMAGE) \
		--file $(CURDIR)/Containerfile \
		$(ROOT)

qcow2: image
	mkdir -p $(OUTPUT)
	$(PODMAN) run --rm -it --privileged --pull=newer \
		--security-opt label=type:unconfined_t \
		--volume $(CURDIR)/config.toml:/config.toml:ro \
		--volume $(OUTPUT):/output \
		--volume /var/lib/containers/storage:/var/lib/containers/storage \
		$(BIB) --type qcow2 --use-librepo=True $(IMAGE)
	@echo
	@echo "disk:  $(OUTPUT)/qcow2/disk.qcow2"
	@echo "login: kira / kira  (VM only — see config.toml)"

run:
	@test -f $(OUTPUT)/qcow2/disk.qcow2 || { echo "run 'make qcow2' first" >&2; exit 1; }
	qemu-system-x86_64 -M accel=kvm -cpu host -smp 4 -m 8192 \
		-bios $(OVMF) -serial stdio -snapshot $(OUTPUT)/qcow2/disk.qcow2

# The checks that were being run by hand. Builds nothing, needs no root.
#
# The mount check collects the paths the image actually provides — COPY
# destinations and ln -s link names, including the ones on continuation lines of
# a RUN block — and requires each compose mount to be one of them or sit under
# one. Only real mount points count: a bare `mkdir -p /usr/share/kira/config`
# does not make `/usr/share/kira/config/branding` provided, which is the whole
# point of the check.
#
# Do not put blank or comment lines between the backslash-continued lines of
# this recipe: that ends the shell command and splits `fail` across shells.
check:
	@fail=0; \
	echo "== bash -n appliance/kira appliance/acceptance.sh"; \
	bash -n "$(CURDIR)/kira" || fail=1; \
	bash -n "$(CURDIR)/acceptance.sh" || fail=1; \
	echo "== systemd-analyze verify"; \
	if command -v systemd-analyze >/dev/null 2>&1; then \
		for u in "$(CURDIR)"/systemd/*.service; do \
			out="$$(systemd-analyze verify "$$u" 2>&1 | grep -v '/usr/local/bin/kira is not executable')"; \
			if [ -n "$$out" ]; then printf '%s\n' "$$out"; fail=1; fi; \
		done; \
	else \
		echo "  skip: systemd-analyze not installed (STRICT=1 makes this fail)"; \
		[ "$(STRICT)" = "1" ] && fail=1; \
	fi; \
	echo "== TOML: appliance/config.toml and the bootc kargs line"; \
	if command -v python3 >/dev/null 2>&1; then \
		python3 -c 'import sys, tomllib; tomllib.load(open(sys.argv[1], "rb")); print("  ok: config.toml")' \
			"$(CURDIR)/config.toml" || fail=1; \
		kargs="$$(grep -o 'kargs = \[.*\]' "$(CURDIR)/Containerfile")"; \
		printf '%s\n' "$$kargs" \
			| python3 -c 'import sys, tomllib; d = tomllib.loads(sys.stdin.read()); assert d["kargs"], "empty kargs"; print("  ok: kargs")' \
			|| fail=1; \
	else \
		echo "  skip: python3 not installed (STRICT=1 makes this fail)"; \
		[ "$(STRICT)" = "1" ] && fail=1; \
	fi; \
	echo "== every compose mount path must be provided by the image"; \
	imgpaths="$$( { awk '/^COPY /{ print $$NF }' "$(CURDIR)/Containerfile"; \
		grep -oE 'ln -s[[:space:]]+[^[:space:]\\]+[[:space:]]+[^[:space:]\\]+' "$(CURDIR)/Containerfile" \
			| awk '{ print $$4 }'; } | sed 's|/*$$||' | sort -u)"; \
	for m in $$(grep -oE '\.\./\.\./[A-Za-z0-9._/-]+' "$(ROOT)/compose/ai-box/docker-compose.yml" \
			| sed 's|^\.\./\.\./||' | sort -u); do \
		want="/usr/share/kira/$$m"; found=0; \
		for p in $$imgpaths; do case "$$want" in "$$p"|"$$p"/*) found=1 ;; esac; done; \
		if [ "$$found" = 1 ]; then \
			echo "  ok: $$want"; \
		else \
			echo "  MISSING: $$want (compose mounts it, the image does not provide it)" >&2; fail=1; \
		fi; \
	done; \
	echo "== .dockerignore must not exclude anything the Containerfile copies"; \
	patterns="$$(grep -vE '^#|^$$' "$(ROOT)/.dockerignore" | tr -d ' ' | tr '\n' ' ')"; \
	for src in $$(awk '/^COPY /{ if ($$2 ~ /^--/) print $$3; else print $$2 }' "$(CURDIR)/Containerfile" \
			| sed 's|/$$||' | sort -u); do \
		case "$$src" in /*) continue ;; esac; \
		excluded=0; \
		for pat in $$patterns; do \
			case "$$src" in "$$pat"|"$$pat"/*) excluded=1 ;; esac; \
			case "$$pat" in \*\*/?*) base="$${pat#\*\*/}"; case "$$src" in "$$base"|*/"/$$base") excluded=1 ;; esac ;; esac; \
		done; \
		if [ "$$excluded" = 1 ]; then \
			echo "  EXCLUDED: $$src (the Containerfile copies it, .dockerignore drops it)" >&2; fail=1; \
		else \
			echo "  ok: $$src"; \
		fi; \
	done; \
	echo "== .env.example must source cleanly under set -eu"; \
	if [ ! -f "$(ROOT)/.env.example" ]; then \
		echo "  MISSING: .env.example" >&2; fail=1; \
	elif err="$$(bash -c 'set -eu; . "$$1"' _ "$(ROOT)/.env.example" 2>&1)"; then \
		echo "  ok: sources"; \
	else \
		printf '  CANNOT SOURCE .env.example: %s\n' "$$err" >&2; fail=1; \
	fi; \
	echo "== KIRA_ALERT_MAP must stay a JSON object"; \
	if command -v python3 >/dev/null 2>&1; then \
		bash -c 'set -eu; . "$$1"; printf "%s" "$${KIRA_ALERT_MAP:-}"' _ "$(ROOT)/.env.example" \
			| python3 -c 'import json, sys; v = json.loads(sys.stdin.read()); assert isinstance(v, dict) and v, "KIRA_ALERT_MAP must be a non-empty JSON object"' \
			&& echo "  ok: parses as JSON" || fail=1; \
	else \
		echo "  skip: python3 not installed (STRICT=1 makes this fail)"; \
		[ "$(STRICT)" = "1" ] && fail=1; \
	fi; \
	echo "== .env is parsed, never sourced; one parser outside the appliance"; \
	[ -f "$(ROOT)/scripts/env.sh" ] || { echo "  MISSING: scripts/env.sh (the shared parser)" >&2; fail=1; }; \
	shells="$$(cd "$(ROOT)" && find . \( -path ./.git -o -path '*/node_modules' -o -path ./appliance/output \) -prune -o \
		-type f \( -name '*.sh' -o -name kira \) -print | sed 's|^\./||' | sort)"; \
	for f in $$shells; do \
		case "$$f" in appliance/*|scripts/env.sh) continue ;; esac; \
		if grep -qE '^[[:space:]]*(function[[:space:]]+)?env_val[[:space:]]*\(\)' "$(ROOT)/$$f"; then \
			echo "  DUPLICATE: $$f defines env_val; source scripts/env.sh instead" >&2; fail=1; \
		fi; \
		if grep -qE '^[[:space:]]*(\.|source)[[:space:]]+\.?/?\.env([[:space:]]|;|$$)|^[[:space:]]*set[[:space:]]+-a' "$(ROOT)/$$f"; then \
			echo "  SOURCED: $$f sources .env; use env_val from scripts/env.sh" >&2; fail=1; \
		fi; \
		if awk '{ l = $$0; sub(/#.*/, "", l); if (l ~ /env_val[[:space:]]+[A-Za-z_]/) c = 1; \
			if (index(l, "scripts/env.sh") && l ~ /(^|[[:space:];&|])(\.|source)([[:space:]]|$$)/) s = 1 } \
			END { exit((c && !s) ? 0 : 1) }' "$(ROOT)/$$f"; then \
			echo "  NO SOURCE: $$f calls env_val but does not source scripts/env.sh" >&2; fail=1; \
		fi; \
	done; \
	echo "  ok: $$(printf '%s\n' "$$shells" | wc -l | tr -d ' ') shell files checked"; \
	echo "== the appliance ships one .env parser, sourced by both scripts"; \
	[ -f "$(CURDIR)/env.sh" ] || { echo "  MISSING: appliance/env.sh (the shared parser)" >&2; fail=1; }; \
	grep -qE '^[[:space:]]*(function[[:space:]]+)?env_val[[:space:]]*\(\)' "$(CURDIR)/env.sh" \
		|| { echo "  MISSING: appliance/env.sh does not define env_val" >&2; fail=1; }; \
	grep -qF 'COPY appliance/env.sh /usr/local/lib/kira/env.sh' "$(CURDIR)/Containerfile" \
		|| { echo "  MISSING: the Containerfile does not ship appliance/env.sh to /usr/local/lib/kira/env.sh" >&2; fail=1; }; \
	for s in kira acceptance.sh; do \
		if grep -qE '^[[:space:]]*(function[[:space:]]+)?env_val[[:space:]]*\(\)' "$(CURDIR)/$$s"; then \
			echo "  DUPLICATE: appliance/$$s defines env_val; source /usr/local/lib/kira/env.sh" >&2; fail=1; \
		fi; \
		grep -qxF '. /usr/local/lib/kira/env.sh' "$(CURDIR)/$$s" \
			|| { echo "  NOT SOURCED: appliance/$$s does not source /usr/local/lib/kira/env.sh" >&2; fail=1; }; \
	done; \
	echo "  ok: kira and kira-acceptance share one parser"; \
	echo "== the appliance ships one release check, used by both scripts"; \
	[ -f "$(CURDIR)/checks.sh" ] || { echo "  MISSING: appliance/checks.sh" >&2; fail=1; }; \
	grep -qE '^[[:space:]]*(function[[:space:]]+)?release_stamp[[:space:]]*\(\)' "$(CURDIR)/checks.sh" \
		|| { echo "  MISSING: appliance/checks.sh does not define release_stamp" >&2; fail=1; }; \
	grep -qF 'COPY appliance/checks.sh /usr/local/lib/kira/checks.sh' "$(CURDIR)/Containerfile" \
		|| { echo "  MISSING: the Containerfile does not ship appliance/checks.sh" >&2; fail=1; }; \
	for s in kira acceptance.sh; do \
		if grep -qE '^[[:space:]]*(function[[:space:]]+)?release_(stamp|container|state)[[:space:]]*\(\)' "$(CURDIR)/$$s"; then \
			echo "  DUPLICATE: appliance/$$s defines a release_* check; source /usr/local/lib/kira/checks.sh" >&2; fail=1; \
		fi; \
		grep -qxF '. /usr/local/lib/kira/checks.sh' "$(CURDIR)/$$s" \
			|| { echo "  NOT SOURCED: appliance/$$s does not source /usr/local/lib/kira/checks.sh" >&2; fail=1; }; \
	done; \
	echo "  ok: kira and kira-acceptance share one release check"; \
	echo "== every stub in appliance/test/bin must be executable"; \
	for f in "$(CURDIR)"/test/bin/*; do \
		if [ -x "$$f" ]; then \
			echo "  ok: $$(basename "$$f")"; \
		else \
			echo "  NOT EXECUTABLE: $$f (git records the mode; a stub that cannot run makes its command 'absent')" >&2; fail=1; \
		fi; \
	done; \
	echo "== shellcheck + shfmt: the appliance's shell and the host scripts"; \
	if command -v shellcheck >/dev/null 2>&1 && command -v shfmt >/dev/null 2>&1; then \
		shellcheck -x --source-path=SCRIPTDIR $(addprefix $(CURDIR)/,$(SHELL_FILES)) $(HOST_SHELL) || fail=1; \
		shfmt -i 2 -ci -d $(addprefix $(CURDIR)/,$(SHELL_FILES)) $(HOST_SHELL) || fail=1; \
		echo "  ok: $(words $(SHELL_FILES) $(HOST_SHELL)) shell files linted and formatted"; \
	else \
		echo "  skip: shellcheck/shfmt not installed (tested with shellcheck 0.11.0, shfmt 3.14.1; STRICT=1 makes this fail)"; \
		[ "$(STRICT)" = "1" ] && fail=1; \
	fi; \
	echo "== the three commands agree, against a stub engine"; \
	bash "$(CURDIR)/test/run.sh" || fail=1; \
	echo "== every KIRA unit name mentioned in the repo must exist"; \
	for name in $$(grep -rhoE 'kira(-[a-z]+)*\.service' --exclude-dir=node_modules \
			--exclude-dir=.git --exclude-dir=output "$(ROOT)" | sort -u); do \
		if [ -f "$(CURDIR)/systemd/$$name" ]; then \
			echo "  ok: $$name"; \
		else \
			echo "  STALE: $$name has no unit file" >&2; fail=1; \
		fi; \
	done; \
	if [ "$$fail" -eq 0 ]; then echo "check: ok"; else echo "check: FAILED" >&2; fi; \
	exit $$fail

# The verdict scenarios for `kira verify`, `kira-acceptance` and `kira update`.
# No engine, no root, no build: test/bin/docker answers from files. This is also
# the last thing `make check` runs.
test:
	@bash $(CURDIR)/test/run.sh

# Does the suite notice when the appliance breaks? Each mutation is applied to a
# temporary copy, the suite must fail, and the file is restored from the pristine
# tree afterwards. Slow (ten suite runs), so not part of `make check`.
mutants:
	@python3 $(CURDIR)/test/mutants.py

clean:
	rm -rf $(OUTPUT)
