#!/usr/bin/env bash
# Call one tool on the Devin MCP server and print its text result. Exits
# nonzero when the server sends no reply or the tool reports an error.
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
  sed -n 's/^data: \{0,1\}//p; /^{/p' |
  jq -rse 'map(select(.id == 1))[0] // error("no reply from Devin")
    | if .error then error(.error.message)
      elif .result.isError then error(.result.content[0].text)
      else .result.content[].text end'
