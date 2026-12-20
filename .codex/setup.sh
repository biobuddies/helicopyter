#!/bin/bash
set -eu
exec bash "$(dirname "$0")/../.config/setup.bash" "$0"
