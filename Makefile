XKB_CONFIG_PATH = ~/.config/xkb
MAKEFILE_DIR := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))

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

include $(MAKEFILE_DIR)kanata/Makefile

##@ MacOS

.PHONY: osx
osx: kanata ## Install layout, Kanata configuration, and Hammerspoon companion on macOS.
	mkdir -p ~/Library/KeyBindings
	cp osx/DefaultKeyBinding.Dict ~/Library/KeyBindings/DefaultKeyBinding.Dict
	sudo rsync -r osx/americano.bundle ~/Library/Keyboard\ Layouts

include $(MAKEFILE_DIR)osx/hammerspoon/Makefile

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
