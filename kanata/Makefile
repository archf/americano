##@ Kanata

# Upgrade these together after reviewing the Kanata release's macOS notes.
KANATA_VERSION ?= v1.12.0
KANATA_DRIVER_VERSION ?= 6.2.0
KANATA_BIN ?= kanata
KANATA_INSTALL_DIR ?= /usr/local/bin
KANATA_CONFIG_HOME ?= $(if $(XDG_CONFIG_HOME),$(XDG_CONFIG_HOME),$(HOME)/.config)/kanata
KANATA_SERVICE_DIR ?= $(if $(XDG_CONFIG_HOME),$(XDG_CONFIG_HOME),$(HOME)/.config)/systemd/user
KANATA_USER ?= $(if $(SUDO_USER),$(SUDO_USER),$(shell id -un))
# OSTYPE is a Bash/Zsh variable, not necessarily an exported environment variable.
OSTYPE ?= $(shell bash -c 'printf "%s" "$$OSTYPE"')
ifneq ($(filter darwin%,$(OSTYPE)),)
KANATA_PLATFORM := macos
KANATA_ARGS := --port 127.0.0.1:5829
else
KANATA_PLATFORM := linux
KANATA_ARGS :=
endif

.PHONY: kanata kanata-bin kanata-config kanata-check kanata-driver-check kanata-run kanata-test kanata-linux-permissions kanata-service
kanata: kanata-bin kanata-config ## Install Kanata binary and config (does not start remapping).
ifeq ($(KANATA_PLATFORM),macos)
kanata: hammerspoon
kanata-bin: kanata-driver-check
else
kanata: kanata-linux-permissions
endif

kanata-bin: ## Install checksum-verified GitHub release; commands use Kanata from PATH.
	@bash kanata/install.sh "$(KANATA_VERSION)" "$(KANATA_INSTALL_DIR)/kanata" "$(KANATA_PLATFORM)"

kanata-config: ## Symlink Kanata config; preserve existing config as .bak.
	@$(call link-config,$(CURDIR)/kanata,$(KANATA_CONFIG_HOME))

kanata-driver-check: ## Require matching installed/active VirtualHIDDevice driver on macOS.
ifeq ($(KANATA_PLATFORM),macos)
	@bash kanata/check-driver.sh "$(KANATA_DRIVER_VERSION)"
endif

kanata-check: ## Validate both Kanata configs without grabbing devices.
	@"$(KANATA_BIN)" --check --cfg "$(CURDIR)/kanata/linux.kbd"
	@"$(KANATA_BIN)" --check --cfg "$(CURDIR)/kanata/macos.kbd"

kanata-run: kanata-check kanata-config kanata-driver-check ## Run foreground; Linux runs as current user after permission setup.
ifeq ($(KANATA_PLATFORM),macos)
	@set -eu; binary=$$(command -v "$(KANATA_BIN)"); sudo "$$binary" --no-wait --cfg "$(KANATA_CONFIG_HOME)/macos.kbd" $(KANATA_ARGS)
else
	"$(KANATA_BIN)" --no-wait --cfg "$(KANATA_CONFIG_HOME)/linux.kbd"
endif

# input/uinput membership allows reading raw keystrokes and injecting input.
# This is one-time privileged setup, not a privileged Kanata process.
kanata-linux-permissions: ## Prepare input/uinput groups and persistent device access; log out/in afterward.
ifeq ($(KANATA_PLATFORM),linux)
	@getent group input >/dev/null || sudo groupadd --system input
	@getent group uinput >/dev/null || sudo groupadd --system uinput
	sudo usermod -aG input,uinput "$(KANATA_USER)"
	@printf '%s\n' 'KERNEL=="uinput", MODE="0660", GROUP="uinput", OPTIONS+="static_node=uinput"' | sudo tee /etc/udev/rules.d/99-kanata-uinput.rules >/dev/null
	@printf '%s\n' uinput | sudo tee /etc/modules-load.d/kanata.conf >/dev/null
	sudo modprobe uinput
	sudo udevadm control --reload-rules
	sudo udevadm trigger --subsystem-match=misc --sysname-match=uinput
	@printf 'Log out and back in before running Kanata or its user service.\n'
else
	@echo 'Linux permission setup is not available on macOS.' >&2; exit 1
endif

# Opt-in unit installation only. No enabling/starting, no app-layer switcher.
kanata-service: ## Install Linux systemd user unit; enable/start manually after hardware testing.
ifeq ($(KANATA_PLATFORM),linux)
kanata-service: kanata-config
	@set -eu; binary=$$(command -v "$(KANATA_BIN)"); \
	unit="$(KANATA_SERVICE_DIR)/kanata.service"; \
	mkdir -p "$(KANATA_SERVICE_DIR)"; \
	tmp=$$(mktemp "$${TMPDIR:-/tmp}/kanata-service.XXXXXXXX"); trap 'rm -f "$$tmp"' EXIT HUP INT TERM; \
	printf '%s\n' '[Unit]' 'Description=Kanata keyboard remapper' \
	  'Documentation=https://github.com/jtroo/kanata' '' '[Service]' 'Type=simple' \
	  "ExecStart=\"$$binary\" --no-wait --cfg \"$(KANATA_CONFIG_HOME)/linux.kbd\"" \
	  'Restart=on-failure' 'RestartSec=3' '' '[Install]' 'WantedBy=default.target' > "$$tmp"; \
	if ! cmp -s "$$tmp" "$$unit"; then \
	  if [ -e "$$unit" ] || [ -L "$$unit" ]; then \
	    if [ -e "$$unit.bak" ] || [ -L "$$unit.bak" ]; then \
	      printf 'Refusing to overwrite %s.bak.\n' "$$unit" >&2; exit 1; \
	    fi; \
	    mv "$$unit" "$$unit.bak"; \
	  fi; \
	  install -m 644 "$$tmp" "$$unit"; \
	fi
	systemctl --user daemon-reload
	@echo 'Unit installed, not started. After testing: systemctl --user enable --now kanata.service'
else
	@echo 'The Kanata user service requires Linux/systemd.' >&2; exit 1
endif

kanata-test: ## Run installer/link and Hammerspoon tests; optional KANATA_SIMULATOR behavioral tests.
	@python3 -m unittest discover -s kanata/tests -p 'test_*.py'
	@lua kanata/tests/hammerspoon.lua
