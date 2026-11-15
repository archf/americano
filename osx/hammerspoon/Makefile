##@ Hammerspoon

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
