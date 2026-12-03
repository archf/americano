HAMMERSPOON_DIR := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))
include $(HAMMERSPOON_DIR)/../../make/common.mk
HAMMERSPOON_CONFIG_HOME ?= $(HOME)/.hammerspoon

.PHONY: install uninstall test bridge-test spoons
install: ## Link Hammerspoon config; preserve existing config as .bak.
	@$(call link-config,$(HAMMERSPOON_DIR),$(HAMMERSPOON_CONFIG_HOME))

uninstall: ## Remove config link and restore backup; leave app and repository Spoons intact.
	@$(call unlink-config,$(HAMMERSPOON_DIR),$(HAMMERSPOON_CONFIG_HOME))

test: ## Run config setup, window-cycle and dictation-router tests without a GUI session.
	@python3 -m unittest discover -s "$(HAMMERSPOON_DIR)/tests" -p 'test_*.py'
	@lua "$(HAMMERSPOON_DIR)/tests/window-cycle.lua"
	@lua "$(HAMMERSPOON_DIR)/tests/dictation-router.lua"

bridge-test: ## Run optional mocked Kanata bridge tests without a GUI session.
	@lua "$(HAMMERSPOON_DIR)/tests/kanata.lua"

HAMMERSPOON_SPOONS = PaperWM ActiveSpace WarpMouse Swipe

spoons: ## Install or update Hammerspoon Spoons (PaperWM and add-ons).
	@mkdir -p "$(HAMMERSPOON_DIR)/Spoons"
	@for spoon in $(HAMMERSPOON_SPOONS); do \
		dir="$(HAMMERSPOON_DIR)/Spoons/$$spoon.spoon"; \
		if test -d "$$dir/.git"; then \
			echo "Updating $$spoon.spoon"; \
			git -C "$$dir" pull --ff-only --quiet || exit 1; \
		else \
			echo "Installing $$spoon.spoon"; \
			git clone --depth 1 --quiet https://github.com/mogenson/$$spoon.spoon "$$dir" || exit 1; \
		fi; \
	done
