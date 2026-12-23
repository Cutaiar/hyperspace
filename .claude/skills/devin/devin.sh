#!/usr/bin/env bash
# Call one tool on the Devin MCP server and print its text result.
#   devin.sh <tool> [json-arguments]
# The cloud environment's proxy replaces the Authorization header with the
# saved key for mcp.devin.ai; DEVIN_ORG_ID names the organization.
set -euo pipefail
: "${DEVIN_ORG_ID:?set DEVIN_ORG_ID to the Devin organization id (org-...)}"
tool=${1:?usage: devin.sh <tool> [json-arguments]}
body=$(jq -n --arg tool "$tool" --argjson args "${2:-{\}}" \
  '{jsonrpc: "2.0", id: 1, method: "tools/call", params: {name: $tool, arguments: $args}}')
curl -sS --fail-with-body -m 120 https://mcp.devin.ai/mcp \
  -H 'content-type: application/json' \
  -H 'accept: application/json, text/event-stream' \
  -H 'Authorization: Bearer proxy-injected' \
  -H "X-Org-Id: $DEVIN_ORG_ID" \
  -d "$body" |
  sed -n 's/^data: //p' |
  jq -r 'if .error then "error: \(.error.message)" else .result.content[].text end'
