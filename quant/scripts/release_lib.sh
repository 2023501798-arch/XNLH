# Shared by the release scripts: reach the server through whichever local proxy answers.
HOST=${XNLH_SSH_HOST:-admin@8.219.7.110}
KEY=${XNLH_SSH_KEY:-$HOME/.ssh/xnlh-new}
PROXY=""
PROXY_PORT=""

die() { echo "FAILED: $*" >&2; exit 1; }

# Every probe reads from /dev/null: an ssh that inherits stdin swallows a script piped to the caller.
probe_proxy() {
  timeout 25 ssh -o "ProxyCommand=nc -X 5 -x 127.0.0.1:$1 %h %p" -i "$KEY" -o BatchMode=yes -o ConnectTimeout=12 -p 2222 "$HOST" 'echo pong' </dev/null 2>/dev/null | grep -q pong
}
pick_proxy() {
  local p
  for attempt in $(seq 1 25); do
    for p in $PROXY_PORT 10808 7897; do
      if probe_proxy "$p"; then
        PROXY_PORT=$p; PROXY="nc -X 5 -x 127.0.0.1:$p %h %p"; return 0
      fi
    done
    sleep 6
  done
  die "server unreachable through both proxy ports"
}
remote() { pick_proxy; timeout "${REMOTE_TIMEOUT:-120}" ssh -o "ProxyCommand=$PROXY" -i "$KEY" -o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=15 -p 2222 "$HOST" "$@"; }
# Retries cover the link dropping; every remote step here is safe to repeat.
remote_retry() { local rc; for attempt in 1 2 3 4 5 6; do remote "$@" </dev/null; rc=$?; [ $rc -ne 255 ] && return $rc; sleep 6; done; return 255; }
upload() {
  local src=$1 dst=$2 want
  want=$(sha256sum "$src" | cut -d' ' -f1)
  for attempt in $(seq 1 15); do
    pick_proxy
    timeout 400 scp -O -C -o "ProxyCommand=$PROXY" -i "$KEY" -o BatchMode=yes -o ConnectTimeout=15 -P 2222 "$src" "$HOST:$dst" 2>/dev/null \
      && [ "$(remote_retry sha256sum "$dst" | cut -d' ' -f1)" = "$want" ] && return 0
    sleep 6
  done
  die "upload failed: $src"
}
