#!/usr/bin/env bash
# One release: full gate on WSL ext4, fast-forward main, then replace only xnlh-real.
#   release_real.sh <commit>             gate, merge, deploy when the binary changed
#   release_real.sh <commit> --no-deploy gate and merge only
#   release_real.sh <commit> --docs      merge a documentation-only commit without the gate
#   release_real.sh <commit> --check     gate-free read-only rehearsal of the deployment checks
set -uo pipefail
COMMIT=${1:?usage: release_real.sh <commit> [--no-deploy|--docs|--check]}
MODE=${2:-full}
REPO=${XNLH_REPO:-/mnt/d/XNLH}
GWT=${XNLH_GATE_WT:-$HOME/xnlh-gate-wt}
INPUT=${XNLH_GATE_INPUT:-$HOME/xnlh-gate-input}
INPUT_SRC=${XNLH_GATE_INPUT_SRC:-/mnt/d/XNLH-wt/codex-telegram-20261104/scratch/telegram-gate-input}
HOST=${XNLH_SSH_HOST:-admin@8.219.7.110}
KEY=${XNLH_SSH_KEY:-$HOME/.ssh/xnlh-new}
MAX_WAIT_S=${XNLH_RELEASE_MAX_WAIT:-14400}
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-$HOME/.cargo_target_cache/xnlh-release}
HERE=$(cd "$(dirname "$0")" && pwd)

die() { echo "FAILED: $*" >&2; exit 1; }

PROXY=""
pick_proxy() {
  local p
  for attempt in $(seq 1 25); do
    for p in 7897 10808; do
      if timeout 25 ssh -o "ProxyCommand=nc -X 5 -x 127.0.0.1:$p %h %p" -i "$KEY" -o BatchMode=yes -o ConnectTimeout=12 -p 2222 "$HOST" 'echo pong' 2>/dev/null | grep -q pong; then
        PROXY="nc -X 5 -x 127.0.0.1:$p %h %p"; return 0
      fi
    done
    sleep 6
  done
  die "server unreachable through both proxy ports"
}
remote() { pick_proxy; timeout "${REMOTE_TIMEOUT:-120}" ssh -o "ProxyCommand=$PROXY" -i "$KEY" -o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=15 -p 2222 "$HOST" "$@"; }
# Retries cover the link dropping; every remote step here is safe to repeat.
remote_retry() { local rc; for attempt in 1 2 3 4 5 6; do remote "$@"; rc=$?; [ $rc -ne 255 ] && return $rc; sleep 6; done; return 255; }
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
merge_main() {
  pick_proxy
  export GIT_SSH_COMMAND="ssh -o ProxyCommand='$PROXY' -o ConnectTimeout=15"
  local main
  main=$(git -C "$REPO" ls-remote origin refs/heads/main | cut -f1)
  [ -n "$main" ] || die "cannot read origin/main"
  if [ "$main" = "$SHA" ]; then echo "main already at $SHA"; return 0; fi
  git -C "$REPO" fetch -q origin refs/heads/main || die "fetch failed"
  git -C "$REPO" merge-base --is-ancestor "$main" "$SHA" || die "$SHA does not fast-forward $main"
  git -C "$REPO" push origin "$SHA:refs/heads/main" 2>&1 | tail -1
  [ "$(git -C "$REPO" ls-remote origin refs/heads/main | cut -f1)" = "$SHA" ] || die "main did not move"
  echo "main fast-forwarded $main -> $SHA"
}

SHA=$(git -C "$REPO" rev-parse --verify "$COMMIT^{commit}") || die "unknown commit $COMMIT"

if [ "$MODE" = "--docs" ]; then
  main=$(git -C "$REPO" rev-parse refs/remotes/origin/main)
  changed=$(git -C "$REPO" diff --name-only "$main" "$SHA" | grep -vE '\.md$' || true)
  [ -z "$changed" ] || die "not documentation-only: $changed"
  merge_main; exit 0
fi

prepare_tree() {
  [ -e "$GWT" ] || git -C "$REPO" worktree add --detach "$GWT" "$SHA" >/dev/null 2>&1 || die "worktree add failed"
  git -C "$GWT" checkout -q --detach "$SHA" || die "checkout failed"
  [ -z "$(git -C "$GWT" status --porcelain)" ] || die "gate worktree is dirty"
}

if [ "$MODE" != "--check" ]; then
  prepare_tree
  rm -rf "$INPUT"; mkdir -p "$INPUT"; cp -a "$INPUT_SRC/live" "$INPUT_SRC/pinned-baseline" "$INPUT/"
  diff <(cd "$INPUT_SRC" && find live pinned-baseline -type f -print0 | sort -z | xargs -0 sha256sum) \
       <(cd "$INPUT" && find live pinned-baseline -type f -print0 | sort -z | xargs -0 sha256sum) >/dev/null || die "gate input copy differs"
  (cd "$GWT/quant-rs" && cargo build --release --offline -p xnlh-real -p xnlh-ops -p backtest-cli 2>&1 | tail -1) || die "build failed"
  mkdir -p "$GWT/quant-rs/target/release"
  cp "$CARGO_TARGET_DIR/release/xnlh-real" "$CARGO_TARGET_DIR/release/xnlh-ops" "$CARGO_TARGET_DIR/release/backtest-cli" "$GWT/quant-rs/target/release/"
  export XNLH_DATA_DIR=$INPUT/live BASELINE_DATA_DIR=$INPUT/pinned-baseline
  ln -sfn "$XNLH_DATA_DIR/universe.db" "$GWT/quant/universe/universe.db"
  GATE_LOG=$(mktemp)
  (cd "$GWT" && /home/man_shan_ji/xnlh-venv/bin/python quant/scripts/code_check.py --full --report-dir scratch/release-gate) 2>&1 | tee "$GATE_LOG" | grep -E "RESULT|FAIL|结果已保存" | cut -c1-200
  grep -q "RESULT: 13/13 PASS" "$GATE_LOG" || die "gate did not pass 13/13; nothing merged"
  [ "$(git -C "$GWT" rev-parse HEAD)" = "$SHA" ] || die "gate worktree moved"
  merge_main
  [ "$MODE" = "--no-deploy" ] && exit 0
else
  prepare_tree
  [ -x "$GWT/quant-rs/target/release/xnlh-real" ] || die "no built binary to rehearse with"
fi

BIN=$GWT/quant-rs/target/release/xnlh-real
NEW=$(sha256sum "$BIN" | cut -d' ' -f1)
RUNNING=$(remote_retry sha256sum /opt/xnlh/bin/xnlh-real | cut -d' ' -f1)
if [ "$NEW" = "$RUNNING" ] && [ "$MODE" != "--check" ]; then echo "binary unchanged ($NEW), nothing to deploy"; exit 0; fi

SHORT=${SHA:0:7}
WORK=/tmp/xnlh-release-$SHORT
STAGE=/opt/xnlh/bin/.xnlh-real.stage-$SHORT
BACKUP=/opt/xnlh/backup/release-$SHORT
remote_retry "rm -rf $WORK; mkdir -p $WORK" || die "cannot prepare $WORK"
upload "$HERE/release_cutover.py" "$WORK/release_cutover.py"
GZ=$(mktemp --suffix=.gz); gzip -c "$BIN" > "$GZ"
upload "$GZ" "$WORK/xnlh-real.gz"; rm -f "$GZ"
remote_retry "gzip -dc $WORK/xnlh-real.gz > $WORK/xnlh-real && [ \"\$(sha256sum $WORK/xnlh-real | cut -d' ' -f1)\" = $NEW ] && sudo install -o root -g root -m 755 $WORK/xnlh-real $STAGE && rm -f $WORK/xnlh-real $WORK/xnlh-real.gz && echo STAGED" | grep -q STAGED || die "staging failed"

ARGS="--new $NEW --stage $STAGE --backup-dir $BACKUP --work $WORK"
if [ "$MODE" = "--check" ]; then
  remote_retry "python3 -I $WORK/release_cutover.py $ARGS --check --force-window"; rc=$?
  remote_retry "sudo rm -f $STAGE; rm -rf $WORK" >/dev/null
  exit $rc
fi

# Wait for a flat book inside the window; each attempt changes nothing unless every check passes.
deadline=$(( $(date +%s) + MAX_WAIT_S ))
while :; do
  REMOTE_TIMEOUT=60 remote_retry "cd $WORK && [ ! -e cutover.log ] || grep -q 'DONE rc=9' cutover.log && (nohup setsid python3 -I release_cutover.py $ARGS > cutover.log 2>&1 < /dev/null & ) ; echo started" >/dev/null
  rc=""
  for i in $(seq 1 60); do
    out=$(REMOTE_TIMEOUT=60 remote_retry "cat $WORK/cutover.log" 2>/dev/null) || continue
    if echo "$out" | grep -q '^DONE rc='; then rc=$(echo "$out" | grep -oE 'DONE rc=[0-9]+' | tail -1 | cut -d= -f2); break; fi
    sleep 5
  done
  if [ "$rc" = "9" ] && [ "$(date +%s)" -lt "$deadline" ]; then echo "$out" | tail -2 | cut -c1-140; sleep 120; continue; fi
  break
done
echo "$out" | cut -c1-260
remote_retry "sudo rm -f $STAGE; rm -rf $WORK" >/dev/null
[ "$rc" = "0" ] && echo "RELEASE_OK sha=$SHA binary=$NEW" || echo "RELEASE_NOT_COMPLETED rc=${rc:-unknown}"
exit "${rc:-1}"
