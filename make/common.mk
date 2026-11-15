# Shared by standalone component Makefiles, not included by the root Makefile.
.PHONY: help
help: ## Show this help menu.
	@awk 'BEGIN {FS = ":.*##"; printf "\nUsage:\n  make \033[36m<target>\033[0m\n"} /^[a-zA-Z_0-9-]+:.*?##/ {printf "\t\033[36m%-15s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

# Idempotent symlink, including dangling-link backup safety.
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

# Only undo our link; never remove a replacement config or orphaned backup.
define unlink-config
set -eu; source_dir="$(1)"; destination="$(2)"; \
if [ -L "$$destination" ] && [ "$$(readlink "$$destination")" = "$$source_dir" ]; then \
  rm "$$destination"; \
  if [ -e "$$destination.bak" ] || [ -L "$$destination.bak" ]; then mv "$$destination.bak" "$$destination"; fi; \
elif [ -e "$$destination" ] || [ -L "$$destination" ]; then \
  printf 'Leaving %s unchanged: not a link to %s.\n' "$$destination" "$$source_dir"; \
fi
endef
