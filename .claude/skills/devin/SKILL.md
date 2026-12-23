---
name: devin
description: Start and follow Devin cloud sessions from a Claude cloud session — hand off a task, hand off QA of a branch, or have Devin take over a branch or pull request. Use when asked to hand off to Devin, start a Devin session, or check on one.
---

# Devin

`devin.sh <tool> [json-arguments]` (beside this file) calls one tool on Devin's
MCP server and prints the result. The key is injected by the cloud
environment; the organization comes from `DEVIN_ORG_ID`. If that is unset, ask
the owner for the id (`org-…`) and export it.

This skill stands in for a Devin connector: Devin's MCP server takes an API
key, which a claude.ai connector cannot send. If the session has Devin tools
of its own (a connector or plugin), use those and tell the owner this skill
can be deleted.

```bash
S="$(git rev-parse --show-toplevel)/.claude/skills/devin/devin.sh"

# Start a session. Prints its id and url: give the owner the url.
"$S" devin_session_create '{"repos": ["cutaiar/hyperspace"], "sessions": [
  {"title": "QA the save panel", "prompt": "..."}]}'

"$S" devin_session_search   '{"session_ids": ["<id>"]}'                 # status, cost
"$S" devin_session_interact '{"action": "get_messages", "session_id": "<id>"}'
"$S" devin_session_interact '{"action": "message", "session_id": "<id>", "message": "..."}'
"$S" devin_session_interact '{"action": "terminate", "session_id": "<id>"}'
```

## The prompt

Devin starts with none of this conversation, and a session has no branch or
pull-request field. So the prompt carries everything:

- The repository and the branch or pull request to work on, by name. Push the
  branch first: Devin clones from GitHub.
- What done looks like, and what Devin may do: report only, push commits to
  the branch, or open a pull request.
- No pasted diffs or file contents that could hold a secret.

Creating a session spends the owner's money. Create one only when asked, and
terminate one that is no longer needed.
