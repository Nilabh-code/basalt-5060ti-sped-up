# Using the engine as an API (OrcaRoute, curl, anything OpenAI-shaped)

The server is already OpenAI- and Anthropic-compatible:

| Endpoint | Purpose |
|---|---|
| `POST /v1/chat/completions` | OpenAI chat (streaming, tools, `response_format`) |
| `POST /v1/messages` | Anthropic messages |
| `GET /v1/models` | model list |
| `GET /metrics`, `/slots` | live engine state |
| `/` | built-in chat UI |

## 1. Local only (default)

`./start-rhyolite.sh start uncensored` binds **127.0.0.1:8080**, no key. Anything on the
PC can call it; nothing else can.

## 2. Reachable from the Pi / other machines

```sh
./start-rhyolite.sh start uncensored --expose
```

That binds `0.0.0.0`, **generates `~/.basalt-api-key`** (0600) on first use and requires
`Authorization: Bearer <key>` on `/v1/*`. Check it:

```sh
curl -s -o /dev/null -w '%{http_code}\n' http://192.168.1.118:8080/v1/models          # 401
curl -s -H "Authorization: Bearer $(cat ~/.basalt-api-key)" \
     http://192.168.1.118:8080/v1/models                                              # 200
```

A 401 without the key is the correct, healthy answer - it means the box is not open.

### Which URL to give the Pi

| Transport | URL | Notes |
|---|---|---|
| LAN | `http://192.168.1.118:8080` | only while both are on the home Wi-Fi; the PC's IP is DHCP |
| Tailscale (recommended) | `http://rtx5060ti.tailcb8887.ts.net:8080` | survives the Pi moving to the phone hotspot |

Tailscale is **not installed on this PC** (fresh Linux install). To join the existing
tailnet, one command as root:

```sh
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up --hostname rtx5060ti
tailscale ip -4        # the 100.x address, then use http://rtx5060ti.tailcb8887.ts.net:8080
```

## 3. Register it in OrcaRoute (run on the Pi)

```sh
scp scripts/register-in-orcaroute.sh pi@pi.local:~/
ssh pi@pi.local 'bash ~/register-in-orcaroute.sh http://rtx5060ti.tailcb8887.ts.net:8080 sk-basalt-...'
```

The script reads the gateway's admin token from `~/.orcaroute/config.db` itself, upserts a
provider named `basalt-pc` (bearer auth, openai style, 600 s timeout) and a route alias
`basalt` pointed at the model the engine reports, then drives one real completion through
`127.0.0.1:8111/v1` to prove it end-to-end. Re-running it after a key or IP change updates
the same entries instead of duplicating them.

After that the alias is ordinary OrcaRoute traffic: `model: "basalt"` from any client,
virtual key, rule or the dashboard.

### Exposure note

The Pi's gateway is Funnel-exposed, so this alias becomes reachable by anyone holding a
key that is allowed to use it. Two sane options:

- keep the alias as-is and rely on your virtual-key rules (add a rule that only specific
  keys may request `basalt`), or
- leave the route disabled and enable it per-working-session from the dashboard.

The PC's own key (`~/.basalt-api-key`) only ever travels Pi -> PC over the tailnet, and
`/v1/*` on the PC rejects anything without it.
