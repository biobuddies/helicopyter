#!/bin/bash
# Single repository sessions run this automatically. Multi repository sessions start in the
# parent directory, finding no .claude, so their environment setup script must run setup.bash.
set -eu
# Laptops already have mise and its tools installed.
[ "${CLAUDE_CODE_REMOTE:-}" = true ] || exit 0
exec bash "$CLAUDE_PROJECT_DIR/.config/setup.bash" "$0"
