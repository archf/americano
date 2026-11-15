KANATA_DIR := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))
include $(KANATA_DIR)/../make/common.mk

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

.PHONY: install uninstall bin config check driver-check run test linux-permissions service
install: bin config ## Install Kanata binary and config (does not start remapping).
ifeq ($(KANATA_PLATFORM),macos)
bin: driver-check
else
install: linux-permissions
endif

uninstall: ## Remove Kanata binary/user service and restore config backup.
	@set -eu; unit="$(KANATA_SERVICE_DIR)/kanata.service"; \
	if [ "$(KANATA_PLATFORM)" = linux ] && { [ -e "$$unit" ] || [ -L "$$unit" ]; }; then \
	  systemctl --user disable --now kanata.service; \
	  rm -f -- "$$unit"; \
	  systemctl --user daemon-reload; \
	fi; \
	binary="$(KANATA_INSTALL_DIR)/kanata"; \
	if [ -w "$(KANATA_INSTALL_DIR)" ]; then \
	  rm -f -- "$$binary"; \
	elif [ -e "$$binary" ] || [ -L "$$binary" ]; then \
	  sudo rm -f -- "$$binary"; \
	fi
	@$(call unlink-config,$(KANATA_DIR),$(KANATA_CONFIG_HOME))
	@echo 'Drivers and shared Linux input/uinput permissions, udev rules, and module setup were not removed.'

bin: ## Install checksum-verified GitHub release; commands use Kanata from PATH.
	@bash "$(KANATA_DIR)/install.sh" "$(KANATA_VERSION)" "$(KANATA_INSTALL_DIR)/kanata" "$(KANATA_PLATFORM)"

config: ## Symlink Kanata config; preserve existing config as .bak.
	@$(call link-config,$(KANATA_DIR),$(KANATA_CONFIG_HOME))

driver-check: ## Require matching installed/active VirtualHIDDevice driver on macOS.
ifeq ($(KANATA_PLATFORM),macos)
	@bash "$(KANATA_DIR)/check-driver.sh" "$(KANATA_DRIVER_VERSION)"
endif

check: ## Validate both Kanata configs without grabbing devices.
	@"$(KANATA_BIN)" --check --cfg "$(KANATA_DIR)/linux.kbd"
	@"$(KANATA_BIN)" --check --cfg "$(KANATA_DIR)/macos.kbd"

run: check config driver-check ## Run foreground; Linux runs as current user after permission setup.
ifeq ($(KANATA_PLATFORM),macos)
	@set -eu; binary=$$(command -v "$(KANATA_BIN)"); sudo "$$binary" --no-wait --cfg "$(KANATA_CONFIG_HOME)/macos.kbd" $(KANATA_ARGS)
else
	"$(KANATA_BIN)" --no-wait --cfg "$(KANATA_CONFIG_HOME)/linux.kbd"
endif

# input/uinput membership allows reading raw keystrokes and injecting input.
# This is one-time privileged setup, not a privileged Kanata process.
linux-permissions: ## Prepare input/uinput groups and persistent device access; log out/in afterward.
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

# Opt-in service setup. No app-layer switcher.
service: ## Install, enable, and start Linux systemd user unit.
ifeq ($(KANATA_PLATFORM),linux)
service: config
	@mkdir -p "$(KANATA_SERVICE_DIR)"
	install -m 644 "$(KANATA_DIR)/kanata.service" "$(KANATA_SERVICE_DIR)/kanata.service"
	systemctl --user daemon-reload
	systemctl --user enable --now kanata.service
else
	@echo 'The Kanata user service requires Linux/systemd.' >&2; exit 1
endif

test: ## Run Kanata setup tests; optional KANATA_SIMULATOR behavioral tests.
	@python3 -m unittest discover -s "$(KANATA_DIR)/tests" -p 'test_*.py'
