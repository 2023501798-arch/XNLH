#!/usr/bin/env bash
# Replace xnlh-ops and/or repository files on production from a commit already on main.
#   release_files.sh <commit> [--ops] [path ...]
# Never touches xnlh-real (release_real.sh does) and never stops the engine. Restarts the dashboard
# only when a dashboard file changes. Anything that fails puts the old files back.
# Exit codes: 0 done and proven, 1 failed with the old files proven back, 3 outcome unknown: check by hand.
set -uo pipefail
COMMIT=${1:?usage: release_files.sh <commit> [--ops] [path ...]}
shift
REPO=${XNLH_REPO:-/mnt/d/XNLH}
GWT=${XNLH_GATE_WT:-$HOME/xnlh-gate-wt}
ROOT=${XNLH_REMOTE_ROOT:-/opt/xnlh}
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-$HOME/.cargo_target_cache/xnlh-release}
HERE=$(cd "$(dirname "$0")" && pwd)
source "$HERE/release_lib.sh"

OPS=0
PATHS=()
for arg in "$@"; do
  case "$arg" in
    --ops) OPS=1 ;;
    quant/*|contracts/*)
      case "$arg" in *..*|*.env*|*.db) die "refusing path: $arg" ;; esac
      PATHS+=("$arg") ;;
    *) die "refusing path: $arg" ;;
  esac
done
[ "$OPS" = 1 ] || [ ${#PATHS[@]} -gt 0 ] || die "nothing to release"

SHA=$(git -C "$REPO" rev-parse --verify "$COMMIT^{commit}") || die "unknown commit $COMMIT"
pick_proxy
export GIT_SSH_COMMAND=${GIT_SSH_COMMAND:-"ssh -o ProxyCommand='$PROXY' -o ConnectTimeout=15"}
MAIN=$(git -C "$REPO" ls-remote origin refs/heads/main | cut -f1)
[ -n "$MAIN" ] || die "cannot read origin/main"
git -C "$REPO" fetch -q origin refs/heads/main || die "fetch failed"
git -C "$REPO" merge-base --is-ancestor "$SHA" "$MAIN" || die "$SHA is not on main"

SHORT=${SHA:0:7}
WORK=/tmp/xnlh-files-$SHORT
BACKUP=$ROOT/backup/release-$SHORT
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
remote_retry "rm -rf $WORK; mkdir -p $WORK" || die "cannot prepare $WORK"

if [ ${#PATHS[@]} -gt 0 ]; then
  git -C "$REPO" archive --format=tar "$SHA" -- "${PATHS[@]}" | tar -x -C "$TMP" || die "archive failed"
  (cd "$TMP" && sha256sum -- "${PATHS[@]}") > "$TMP/.manifest" || die "manifest failed"
  tar -C "$TMP" -czf "$TMP/.files.tgz" -- "${PATHS[@]}" || die "packing failed"
  upload "$TMP/.files.tgz" "$WORK/files.tgz"
  upload "$TMP/.manifest" "$WORK/files.sha"
fi

OPS_NEW=""
if [ "$OPS" = 1 ]; then
  [ "$(git -C "$GWT" rev-parse HEAD)" = "$SHA" ] || git -C "$GWT" checkout -q --detach "$SHA" || die "checkout failed"
  [ -z "$(git -C "$GWT" status --porcelain)" ] || die "gate worktree is dirty"
  (cd "$GWT/quant-rs" && cargo build --release --offline -p xnlh-ops 2>&1 | tail -1) || die "build failed"
  OPS_NEW=$(sha256sum "$CARGO_TARGET_DIR/release/xnlh-ops" | cut -d' ' -f1)
  gzip -c "$CARGO_TARGET_DIR/release/xnlh-ops" > "$TMP/.ops.gz"
  upload "$TMP/.ops.gz" "$WORK/xnlh-ops.gz"
fi

RESTART=0
for f in ${PATHS[@]+"${PATHS[@]}"}; do
  case "$f" in quant/dashboard/*) RESTART=1 ;; esac
done

# A run that never reached its last line proves nothing, so only the marker counts as success.
pick_proxy
OUT=$(timeout 300 ssh -o "ProxyCommand=$PROXY" -i "$KEY" -o BatchMode=yes -o ConnectTimeout=15 -p 2222 "$HOST" \
  "ROOT=$ROOT WORK=$WORK BACKUP=$BACKUP OPS_NEW=$OPS_NEW RESTART=$RESTART bash -s" <<'REMOTE'
set -u
SWAPPED=()
restore() {
  local f
  for f in ${SWAPPED[@]+"${SWAPPED[@]}"}; do
    sudo cp -p "$BACKUP/$f" "$ROOT/$f.restore" && sudo mv -T "$ROOT/$f.restore" "$ROOT/$f" \
      && sudo cmp -s "$BACKUP/$f" "$ROOT/$f" || echo "RESTORE_FAILED $f"
  done
  if [ "$RESTART" = 1 ]; then
    sudo systemctl restart xnlh-dashboard
    sleep 8
    [ "$(systemctl is-active xnlh-dashboard)" = active ] || echo "RESTORE_FAILED dashboard not active"
  fi
}
fail() {
  echo "RELEASE_FILES_FAILED $*"
  restore
  rm -rf "$WORK"
  exit 1
}
# Back up, then swap within the same directory so the path is never missing or half written.
swap() {
  local rel=$1 new=$2 dst="$ROOT/$1" stage="$ROOT/$1.stage"
  sudo mkdir -p "$BACKUP/$(dirname "$rel")" || fail "backup dir $rel"
  [ -e "$BACKUP/$rel" ] || sudo cp -p "$dst" "$BACKUP/$rel" || fail "backup $rel"
  sudo cp "$new" "$stage" && sudo chown --reference="$dst" "$stage" && sudo chmod --reference="$dst" "$stage" \
    && sudo mv -T "$stage" "$dst" || fail "swap $rel"
  SWAPPED+=("$rel")
  [ "$(sha256sum "$dst" | cut -d' ' -f1)" = "$(sha256sum "$new" | cut -d' ' -f1)" ] || fail "digest $rel"
}
cd "$WORK" || { echo "RELEASE_FILES_FAILED no work dir"; exit 1; }
if [ -e files.tgz ]; then
  mkdir files && tar -C files -xzf files.tgz && (cd files && sha256sum -c ../files.sha --quiet) || fail "bad upload"
  while read -r _ rel; do
    [ -e "$ROOT/$rel" ] || fail "$rel is not on the server"
    swap "$rel" "$WORK/files/$rel"
  done < files.sha
fi
if [ -n "$OPS_NEW" ]; then
  gzip -dc xnlh-ops.gz > xnlh-ops || fail "ops decompress"
  [ "$(sha256sum xnlh-ops | cut -d' ' -f1)" = "$OPS_NEW" ] || fail "ops digest"
  swap bin/xnlh-ops "$WORK/xnlh-ops"
  chmod +x "$ROOT/bin/xnlh-ops" 2>/dev/null
  "$ROOT/bin/xnlh-ops" --help >/dev/null 2>&1 || fail "new xnlh-ops does not run"
fi
if [ "$RESTART" = 1 ]; then
  sudo systemctl restart xnlh-dashboard
  sleep 8
  [ "$(systemctl is-active xnlh-dashboard)" = active ] || fail "dashboard not active after restart"
fi
cd /
rm -rf "$WORK"
echo "RELEASE_FILES_OK ${#SWAPPED[@]} replaced, backup $BACKUP"
REMOTE
)
rc=$?
echo "$OUT" | cut -c1-200
case "$OUT" in
  *RELEASE_FILES_OK*) exit 0 ;;
  *RESTORE_FAILED*) echo "RELEASE_UNKNOWN the old files are not proven back; check $ROOT and $BACKUP on the server" >&2; exit 3 ;;
  *RELEASE_FILES_FAILED*) exit 1 ;;
esac
echo "RELEASE_UNKNOWN ssh rc=$rc and no result line; check $ROOT and $BACKUP on the server" >&2
exit 3
