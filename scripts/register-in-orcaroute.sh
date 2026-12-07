#!/usr/bin/env bash
# Register the PC's Basalt/Rhyolite engine as a provider + route in OrcaRoute.
# RUN THIS ON THE PI (where OrcaRoute listens on 127.0.0.1:8111).
#
#   ./register-in-orcaroute.sh http://rtx5060ti.tailcb8887.ts.net:8080 sk-basalt-xxxx
#   ./register-in-orcaroute.sh http://192.168.1.118:8080 sk-basalt-xxxx basalt-pc
#
# It is idempotent: the provider and the route are matched by name and updated in place,
# so re-running after an IP or key change fixes the entry instead of duplicating it.
set -euo pipefail

PC_URL="${1:?usage: $0 <http://pc:8080> <api-key> [alias]}"
KEY="${2:?usage: $0 <http://pc:8080> <api-key> [alias]}"
ALIAS="${3:-basalt}"
ORCA="${ORCA_URL:-http://127.0.0.1:8111}"
PROVIDER_NAME="basalt-pc"
HOME_DIR="${ORCAROUTE_HOME:-$HOME/.orcaroute}"

# admin token = all-access key; read it in-process, never print it
TOKEN="$(python3 - "$HOME_DIR/config.db" <<'PY'
import sqlite3, sys
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
print(db.execute("select v from meta where k='admin_token'").fetchone()[0])
PY
)"

echo "== engine model list at $PC_URL"
MODEL="$(curl -fsS -m 10 -H "Authorization: Bearer $KEY" "$PC_URL/v1/models" \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"][0]["id"])')"
echo "   model: $MODEL"

echo "== upserting provider '$PROVIDER_NAME'"
STATE="$(curl -fsS -m 10 -H "x-orca-admin: $TOKEN" "$ORCA/admin/api/state")"
PROV_ID="$(printf '%s' "$STATE" | python3 -c '
import json,sys
name=sys.argv[1]
for p in json.load(sys.stdin).get("providers",[]):
    if p.get("name")==name: print(p["id"]); break
' "$PROVIDER_NAME")"

BODY="$(python3 - "$PC_URL" "$KEY" "$PROVIDER_NAME" <<'PY'
import json,sys
url,key,name = sys.argv[1:4]
print(json.dumps({"name":name,"base_url":url.rstrip("/")+"/v1","api_key":key,
                  "auth_type":"bearer","api_style":"openai","timeout":600,
                  "cooldown_seconds":30,"headers":{},"enabled":True}))
PY
)"

if [ -n "$PROV_ID" ]; then
  curl -fsS -m 10 -X PUT -H "x-orca-admin: $TOKEN" -H 'Content-Type: application/json' \
    -d "$BODY" "$ORCA/admin/api/providers/$PROV_ID" >/dev/null
  echo "   updated provider $PROV_ID"
else
  PROV_ID="$(curl -fsS -m 10 -X POST -H "x-orca-admin: $TOKEN" -H 'Content-Type: application/json' \
    -d "$BODY" "$ORCA/admin/api/providers" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("id") or d.get("provider",{}).get("id") or "")')"
  echo "   created provider $PROV_ID"
fi
[ -n "$PROV_ID" ] || { echo "could not create provider"; exit 1; }

echo "== upserting route alias '$ALIAS'"
ROUTE_ID="$(printf '%s' "$STATE" | python3 -c '
import json,sys
alias=sys.argv[1]
for r in json.load(sys.stdin).get("routes",[]):
    if r.get("alias")==alias: print(r["id"]); break
' "$ALIAS")"

RBODY="$(python3 - "$ALIAS" "$PROV_ID" "$MODEL" <<'PY'
import json,sys
alias,pid,model = sys.argv[1:4]
print(json.dumps({"alias":alias,"description":"Local Basalt/Rhyolite on the RTX 5060 Ti",
  "strategy":"fallback","enabled":True,
  "targets":[{"provider_id":pid,"model":model,"weight":1,"enabled":True}]}))
PY
)"

if [ -n "$ROUTE_ID" ]; then
  curl -fsS -m 10 -X PUT -H "x-orca-admin: $TOKEN" -H 'Content-Type: application/json' \
    -d "$RBODY" "$ORCA/admin/api/routes/$ROUTE_ID" >/dev/null
  echo "   updated route $ROUTE_ID"
else
  curl -fsS -m 10 -X POST -H "x-orca-admin: $TOKEN" -H 'Content-Type: application/json' \
    -d "$RBODY" "$ORCA/admin/api/routes" >/dev/null
  echo "   created route '$ALIAS'"
fi

echo "== completion through OrcaRoute (alias $ALIAS)"
curl -sS -m 180 -X POST "$ORCA/v1/chat/completions" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"model\":\"$ALIAS\",\"messages\":[{\"role\":\"user\",\"content\":\"Say BASALT_OK and nothing else.\"}],\"max_tokens\":24,\"temperature\":0}" \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print("   reply:", repr(d["choices"][0]["message"]["content"][:80]))'
echo "done: alias '$ALIAS' -> $PROVIDER_NAME -> $PC_URL"
