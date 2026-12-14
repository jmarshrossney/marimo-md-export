# This project's recipes. `copier update` never writes this file; the recipes it
# maintains are in `template.just`, imported below. A recipe here with the name
# of one there replaces it, and then no longer receives template changes.
#
# To add a step without replacing a recipe, redefine its hook:
#   pre-docs: generate     runs `generate` before `docs` builds
#   pre-release: check     runs `check` before `release` tags

import 'template.just'

# Fail if the example's session snapshot, which the molab badge reads, is stale
[group('check')]
check-snapshot:
  # An up-to-date snapshot is skipped, so a diff means it was stale. `-` because the example raises on purpose.
  -marimo export session --no-sandbox examples/notebook.py
  git diff --exit-code examples/__marimo__/session/
