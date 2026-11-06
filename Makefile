XKB_CONFIG_PATH = ~/.config/xkb

.PHONY: help
help: ## Show this help menu.
	@awk 'BEGIN {FS = ":.*##"; printf "\nUsage:\n  make \033[36m<target>\033[0m\n"; section = "default"} /^##@/ {n = asort(targets, sorted); for (i = 1; i <= n; i++) {target = sorted[i]; printf "\t\033[36m%-15s\033[0m %s\n", target, descriptions[target]}; section = substr($$0, 5); printf "\n\033[1m%s\033[0m\n", section; delete targets; delete descriptions; count = 0} /^[a-zA-Z_0-9-]+:.*?##/ {targets[count] = $$1; descriptions[$$1] = $$2; count++} END {n = asort(targets, sorted); for (i = 1; i <= n; i++) {target = sorted[i]; printf "\t\033[36m%-15s\033[0m %s\n", target, descriptions[target]}}' $(MAKEFILE_LIST)

.PHONY: install
install: de-gnome ## Install xkb layout(s) to ~/.config/xkb
	@ln -sv $(CURDIR)/xkb $(XKB_CONFIG_PATH)
	@echo 'Restart your shell for changes to be effective (logout/login)'

# add it to your Desktop environment
.PHONY: de-mate de-gnome

de-mate: ## Add layout to Mate desktop environment.
	gsettings set org.mate.peripherals-keyboard-xkb.kbd layouts "['code', 'qwlm', 'us', 'ca']"

# NOTE: When updating layout in Gnome remove and re-add it in the keyboard
# settings after a logout/login to make it effective. From my testing there
# are no way to acheive the same results with `gsettings`
de-gnome: ## Install layout in Gnome desktop environment.
	gsettings set org.gnome.desktop.input-sources sources "[('xkb', 'code'), ('xkb', 'qwlm'), ('xkb', 'us'), ('xkb', 'ca')]"

##@ Interception

# FIXME: this PPA is not supported on Noble+
# https://ppa.launchpadcontent.net/deafmute/interception/ubuntu/dists/
.PHONY: interception-deps
interception-deps:
		# sudo apt install cmake libevdev-dev libudev-dev libyaml-cpp-dev libboost-dev
		# sudo add-apt-repository ppa:deafmute/interception
		sudo sed --in-place -E 's/(Suites:).*/\1 devel/'	 /etc/apt/sources.list.d/deafmute-ubuntu-interception-noble.sources
		sudo apt install interception-tools interception-caps2esc

.PHONY: interception-dual-function-keys
interception-dual-function-keys: interception-deps
	if test ! -d interception/dual-function-keys ]; then \
		git clone --detph 1 https://gitlab.com/interception/linux/plugins/dual-function-keys.git interception/dual-function-keys \
	else \
		cd interception/dual-function-keys && git pull; \
	fi
	cd interception/dual-function-keys \; make && sudo make install

.PHONY: interception-space2meta
	# https://gitlab.com/interception/linux/plugins/space2meta
interception-space2meta: interception-deps
	if test ! -d interception/space2meta; then \
		git clone --depth 1 https://gitlab.com/interception/linux/plugins/space2meta.git interception/space2meta \
	else \
		cd interception/space2meta && git pull; \
	fi
	cd interception/space2meta \; cmake -Bbuild && cmake --build build && \
	sudo install build/space2meta /usr/local/bin/space2meta

# FIXME: caps2esc breaks <C-BS> keymap somehow
# https://gitlab.com/interception/linux/plugins/caps2esc/-/blob/master/caps2esc.c?ref_type=heads
.PHONY: install-interception
install-interception: interception-deps interception-space2meta ## Install interception and plugins: caps2esc, ...
	sudo install interception/caps2esc.yaml /etc/interception/udevmon.yaml
	sudo systemctl enable --now udevmon.service
	sudo systemctl status udevmon.service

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

# Shared inline recipe: idempotent symlink, including dangling-link backup safety.
define link-config
set -eu; source_dir="$(1)"; destination="$(2)"; \
if [ -L "$$destination" ] && [ "$$(readlink "$$destination")" = "$$source_dir" ]; then exit 0; fi; \
mkdir -p "$${destination%/*}"; \
if [ -e "$$destination" ] || [ -L "$$destination" ]; then \
  if [ -e "$$destination.bak" ] || [ -L "$$destination.bak" ]; then \
    printf 'Refusing to overwrite %s.bak; move that backup before retrying.\n' "$$destination" >&2; exit 1; \
  fi; \
  mv "$$destination" "$$destination.bak"; \
fi; \
ln -s "$$source_dir" "$$destination"
endef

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

##@ MacOS

.PHONY: osx
osx: kanata ## Install layout, Kanata configuration, and Hammerspoon companion on macOS.
	mkdir -p ~/Library/KeyBindings
	cp osx/DefaultKeyBinding.Dict ~/Library/KeyBindings/DefaultKeyBinding.Dict
	sudo rsync -r osx/americano.bundle ~/Library/Keyboard\ Layouts

.PHONY: hammerspoon
hammerspoon:
	@$(call link-config,$(CURDIR)/osx/hammerspoon,$(HOME)/.hammerspoon)

.PHONY: hammerspoon-test
hammerspoon-test: ## Run mocked run-or-raise/window-cycle tests without a GUI session.
	@lua osx/hammerspoon/tests/window-cycle.lua

HAMMERSPOON_SPOONS = PaperWM ActiveSpace WarpMouse Swipe

.PHONY: hammerspoon-spoons
hammerspoon-spoons: ## Install or update Hammerspoon Spoons (PaperWM and add-ons).
	@mkdir -p osx/hammerspoon/Spoons
	@for spoon in $(HAMMERSPOON_SPOONS); do \
		dir=osx/hammerspoon/Spoons/$$spoon.spoon; \
		if test -d $$dir/.git; then \
			echo "Updating $$spoon.spoon"; \
			git -C $$dir pull --ff-only --quiet || exit 1; \
		else \
			echo "Installing $$spoon.spoon"; \
			git clone --depth 1 --quiet https://github.com/mogenson/$$spoon.spoon $$dir || exit 1; \
		fi; \
	done

# Karabiner-Elements will fail to detect configuration file changes and reload
# the configuration if karabiner.json is a symbolic link
#		=> Ensure you create a symbolic link to the ~/.config/karabiner
# NOTE: on installation of Karabiner, ~/.config/karabiner will exist
.PHONY: karabiner karabiner-generate karabiner-check
karabiner-generate: ## Regenerate Karabiner HRM/NAV assets and selected profile from Python.
	@python3 osx/karabiner/generate_home_row_mods.py

karabiner-check: ## Check generated Karabiner HRM/NAV assets and profile without writing.
	@python3 osx/karabiner/generate_home_row_mods.py --check

karabiner: | ~/.config/karabiner.bak ~/.config/karabiner ## Install Karabiner configuration.

~/.config/karabiner.bak:
	@mv $(basename $@) $@

~/.config/karabiner:
	@ln -sf $(CURDIR)/osx/$(@F) $@

# cp -r osx/karabiner ~/.config/
# @mkdir -p ~/.config/karabiner/assets/complex_modifications
# cp karabiner.d/* ~/.config/karabiner/assets/complex_modifications/

# sudo install udevmon.yaml /etc/interception/udevmon.yaml
# sudo install -D leftctrl.yaml /etc/interception/dual-function-keys/leftctrl.yaml
# sudo install keyboard.yaml /etc/interception/keyboard.yaml
# sudo install mouse.yaml /etc/interception/mouse.yaml
# sudo install hybrid-keyboard.yaml /etc/interception/hybrid-keyboard.yaml
# Generate device for a hybrid configuration
# s uinput -p -d	/dev/input/by-path/platform-i8042-serio-0-event-kbd| tee keyboard.yaml
# s uinput -p -d	/dev/input/by-path/platform-i8042-serio-1-event-mouse | tee mouse.yaml
