#!/bin/bash
# Bootstrap mise and this repository's tools in agent sandboxes lacking both. Hosts discard
# session start hook output, so append everything to a log reviewable afterwards.
set -o errexit -o nounset -o pipefail -o xtrace
# Tests set TMPDIR to keep their logs separate from /tmp/setup.log.
log=${TMPDIR:-/tmp}/setup.log
exec > >(tee --append "$log") 2>&1
datetimez() { date --utc '+%F %TZ'; }
trap 'echo "ERROR $(datetimez) $PWD"' ERR
launch=$PWD
toplevel=$(git -C "$(dirname "${BASH_SOURCE[0]:?requires BASH}")" rev-parse --show-toplevel)
host=unknown
if [[ ${CLAUDE_CODE_REMOTE:-} == true ]]; then
    host=claude-code-web
elif [[ -v CODEX_ENVIRONMENT_ID ]]; then
    host=codex-cloud
fi
caller=${1:-.config/setup.bash}
echo "Start $(datetimez) host=$host caller=$caller launch=$launch checkout=$toplevel"
# Workspace symlinks tested in Codex Cloud on 2026-12-13.
if [[ $launch/meek == "$toplevel" ]]; then
    ln --force --no-target-directory --symbolic "$launch" "$HOME/code"
    ln --force --no-dereference --symbolic meek/AGENTS.md AGENTS.md
fi
cd "$toplevel"
# See also mise check-branch and CONTRIBUTING.md
branch=$(git branch --show-current)
[[ $branch == "${branch##*/}" ]] || git branch --move "${branch##*/}"
export PATH="$HOME/.local/bin:$PATH"
command -v mise >/dev/null || curl --fail --location --show-error --silent https://mise.run | sh
# Trust the parent so sibling checkouts of a multi-repository session need no second visit.
mise settings add trusted_config_paths "$(dirname "$toplevel")"
mise trust --yes
mise install
# mise install exits 0 when postinstall fails
# dup .config/mise.toml tasks.actionlint
proxy_ca=/root/.ccr/agent-proxy-ca.crt
if [[ -f $proxy_ca ]] \
    && ! openssl x509 -in $proxy_ca -noout -ext keyUsage 2>/dev/null \
    | grep --quiet 'Key Usage'; then
    # Claude Code on the web's proxy CA lacks the key usage extension Python 3.13 requires, so
    # sdists downloading binaries while building fail:
    # https://gist.github.com/mdehling/350fc63d286a31b2653aef1362c6b0f5
    grep --extended-regexp --invert-match '^(actionlint|hadolint)-py' requirements.txt \
        | mise exec -- uv pip sync -
else
    mise exec -- uv pip sync requirements.txt
fi
mise exec -- npm clean-install --no-audit --no-fund
if [ -n "${CLAUDE_ENV_FILE-}" ]; then
    # Claude Code sources this file before each Bash command, activating mise for its directory
    mise activate bash >>"$CLAUDE_ENV_FILE"
else
    # Environment setup scripts run before Claude Code snapshots a login shell; shims choose tools
    # by directory when run
    # shellcheck disable=SC2016
    mise_shims='export PATH="$HOME/.local/share/mise/shims:$PATH"'
    grep --fixed-strings --line-regexp --no-messages --quiet "$mise_shims" ~/.profile \
        || echo "$mise_shims" >>~/.profile
fi
if [[ $host == claude-code-web ]]; then
    mkdir --parents ~/.claude
    ln --force --symbolic "$toplevel/.claude/settings.json" ~/.claude/settings.json
    if [[ $launch != "$toplevel" ]]; then
        # Multi repository sessions start in the parent directory
        mkdir --parents "$launch/.claude"
        ln --force --symbolic "$toplevel/.claude/settings.json" "$launch/.claude/settings.json"
    fi
fi
echo "Complete $(datetimez) $PWD"
