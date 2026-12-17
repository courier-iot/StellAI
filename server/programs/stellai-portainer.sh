#!/usr/bin/env bash
# Docker and Portainer in one go, connected to Stella (0.66). Afterwards she can install programs such as Mealie and
# Homebox when you ask her to, and look after them.
# Settings → Integrations → Programs (in Stella's web chat) shows the exact command:
#     bash stellai-portainer.sh http://SERVER:8092 CODE
# Run it as yourself on the Linux computer the programs should run on. It asks for your password (sudo), because Docker
# is a system service. It installs Docker from your system's own packages if it's missing, starts Portainer (the web
# page and API for Docker), makes its administrator with a new password, and hands Stella an access token of her own.
# Nothing that already runs in Docker is touched.
set -euo pipefail

IMAGE=${PORTAINER_IMAGE:-portainer/portainer-ce:lts}
PORT=${PORTAINER_PORT:-9443}
say() { printf '\n==> %s\n' "$*"; }
die() { printf '\n(!) %s\n' "$*" >&2; exit 1; }

[[ $# -ge 2 ]] || { echo "Usage: bash $0 http://SERVER:8092 CODE"; exit 1; }
SERVER=${1%/}; CODE=$2
[[ $SERVER =~ ^https?://[A-Za-z0-9.:_-]+$ ]] || die "The first part is Stella's address, like http://192.168.1.10:8092"
[[ $CODE =~ ^[A-Za-z0-9-]{8,20}$ ]] || die "The second part is the code from the page."
[[ $(uname -s) == Linux ]] || die "This is for Linux. On Windows, install Docker Desktop and Portainer yourself, then connect Portainer in Settings → Integrations."
command -v curl >/dev/null || die "curl is missing; install it first."
command -v python3 >/dev/null || die "python3 is missing; install it first."
SUDO=sudo; [[ $EUID -eq 0 ]] && SUDO=""
json() { python3 -c 'import json,sys
try: d = json.load(sys.stdin)
except ValueError: d = {}
print(d.get(sys.argv[1]) or "" if isinstance(d, dict) else "")' "$1"; }
# Portainer's own address on this computer. Its certificate is self-made, so it can't be checked here; nothing leaves this computer.
P="https://127.0.0.1:$PORT/api"
pt() { curl -ksS --max-time 20 "$@"; }

curl -fsS --max-time 10 "$SERVER/health" >/dev/null || die "Can't reach Stella at $SERVER from this computer."

if ! command -v docker >/dev/null; then
  say "Installing Docker"
  if command -v apt-get >/dev/null; then $SUDO apt-get update -qq && $SUDO apt-get install -y docker.io
  elif command -v dnf >/dev/null; then $SUDO dnf install -y moby-engine || $SUDO dnf install -y docker-ce
  elif command -v pacman >/dev/null; then $SUDO pacman -S --needed --noconfirm docker
  elif command -v zypper >/dev/null; then $SUDO zypper install -y docker
  else die "Install Docker first (docs.docker.com/engine/install), then run this again."; fi
fi
if ! $SUDO docker info >/dev/null 2>&1; then
  command -v systemctl >/dev/null && $SUDO systemctl enable --now docker
  for _ in $(seq 1 20); do $SUDO docker info >/dev/null 2>&1 && break; sleep 1; done
  $SUDO docker info >/dev/null 2>&1 || die "Docker is installed but doesn't start. Look at: sudo systemctl status docker"
fi

if [[ -n $($SUDO docker ps -aq --filter 'name=^/portainer$') ]]; then
  die "Portainer is already here. Open it, go to My account → Access tokens → Add access token, and paste the token in Settings → Integrations → Docker (Portainer)."
fi
if $SUDO docker volume inspect portainer_data >/dev/null 2>&1; then
  die "There's data from an earlier Portainer (the volume portainer_data). Start that Portainer again and connect it with an access token, or remove the volume if you don't need it."
fi
(exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null && die "Something else already uses port $PORT here. Choose another: PORTAINER_PORT=9444 bash $0 …"

say "Starting Portainer"
PASS=$(python3 -c 'import secrets; print("-".join(secrets.token_hex(3) for _ in range(4)))')
TMP=$(mktemp -d); chmod 700 "$TMP"
DONE=0
cleanup() {
  rm -rf "$TMP"
  if [[ $DONE != 1 ]]; then       # take back only what this run made
    $SUDO docker rm -f portainer >/dev/null 2>&1 || true
    $SUDO docker volume rm portainer_data >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT
printf '%s' "$PASS" > "$TMP/pw"; chmod 600 "$TMP/pw"
start() {
  $SUDO docker run -d --name portainer --restart=always -p "$PORT:9443" \
    -v /var/run/docker.sock:/var/run/docker.sock -v portainer_data:/data "$@" >/dev/null
  for _ in $(seq 1 60); do
    [[ -n $(pt "$P/system/status" 2>/dev/null | json InstanceID) ]] && return 0
    sleep 1
  done
  $SUDO docker logs --tail 20 portainer >&2 || true
  die "Portainer didn't start."
}
start -v "$TMP/pw:/run/stellai-pw:ro" "$IMAGE" --admin-password-file /run/stellai-pw

say "Making Stella's access token"
body() { python3 -c 'import json,sys; a=sys.argv[1:]; print(json.dumps(dict(zip(a[::2], a[1::2]))))' "$@"; }
JWT=$(body Username admin Password "$PASS" | pt -X POST -H 'Content-Type: application/json' --data-binary @- "$P/auth" | json jwt)
[[ -n $JWT ]] || die "Couldn't sign in to the new Portainer."
KEY=$(body password "$PASS" description StellAI | pt -X POST -H "Authorization: Bearer $JWT" -H 'Content-Type: application/json' --data-binary @- "$P/users/1/tokens" | json rawAPIKey)
[[ -n $KEY ]] || die "Portainer didn't give an access token."
# A new Portainer doesn't know its own computer yet (its first page has a "Get started" button for that)
MADE=$(pt --max-time 60 -X POST -H "X-API-Key: $KEY" --form-string "Name=$(hostname)" --form-string EndpointCreationType=1 \
  --form-string ContainerEngine=docker "$P/endpoints")
[[ -n $(echo "$MADE" | json Id) ]] || die "Portainer couldn't add this computer's Docker: ${MADE:0:300}"
# once more without the password file (it's only needed the first time)
$SUDO docker rm -f portainer >/dev/null
start "$IMAGE"

say "Connecting Stella"
ANSWER=$(ADDR="$(hostname -I 2>/dev/null || true)" python3 -c 'import json,os,socket,sys
print(json.dumps({"code": sys.argv[1], "key": sys.argv[2], "port": int(sys.argv[3]), "name": socket.gethostname(), "addresses": os.environ["ADDR"].split()[:8]}))' \
  "$CODE" "$KEY" "$PORT" | curl -sS --max-time 60 -X POST -H 'Content-Type: application/json' --data-binary @- "$SERVER/programs/connect")
DONE=1
HOST=$(hostname -I 2>/dev/null | awk '{print $1}')
cat <<EOF

Portainer runs at  https://${HOST:-this-computer}:$PORT
  user name:  admin
  password:   $PASS
Keep this password; it isn't stored anywhere else. (Your browser warns about the certificate: Portainer made it itself.)
EOF
if [[ $(echo "$ANSWER" | json ok) == True ]]; then
  printf '\nDone. Ask Stella: "set up Mealie" or "set up Homebox".\n\n'
else
  printf '\n(!) Stella is not connected yet: %s\n' "$(echo "$ANSWER" | json error)"
  printf '    In Settings → Integrations → Docker (Portainer), enter the address above and this access token:\n    %s\n\n' "$KEY"
fi
