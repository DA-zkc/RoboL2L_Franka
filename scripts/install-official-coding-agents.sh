#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
prefix="$root/.franka-player/tools/official-agents"
npm install --prefix "$prefix" --save-exact @openai/codex@0.171.0 @anthropic-ai/claude-code@2.1.335
"$prefix/node_modules/.bin/codex" --version
"$prefix/node_modules/.bin/claude" --version
