"""Local gate process capture. No gate assertions or production operations live here."""
import hashlib
import json
import math
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

EXPECTED_CHECKS = ('SYNTAX', 'F821', 'CONTRACTS', 'DOCS_AUDIT', 'TESTS', 'RUST_TESTS')


def utc_stamp():
    return datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def source_context(root):
    result = {'commit': None, 'dirty': None, 'worktree_listing_sha256': None}
    for field, args in [('commit', ['rev-parse', 'HEAD']), ('listing', ['status', '--porcelain=v1', '--untracked-files=all'])]:
        try:
            process = subprocess.run(['git', *args], cwd=root, capture_output=True, timeout=5)
            if process.returncode:
                continue
            if field == 'commit':
                result['commit'] = process.stdout.decode('ascii').strip()
            else:
                result['dirty'] = bool(process.stdout.strip())
                result['worktree_listing_sha256'] = hashlib.sha256(process.stdout).hexdigest()
        except (OSError, UnicodeError, subprocess.TimeoutExpired):
            continue
    return result


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    with temporary.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def append_event(path, name, status, detail, elapsed, sequence):
    event = dict(seq=sequence, name=name, status=status, detail=str(detail), elapsed_s=elapsed)
    with Path(path).open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + '\n')


def read_events(path):
    checks, errors, seen = [], [], set()
    try:
        with Path(path).open('rb') as stream:
            raw = stream.read(2 * 1024 * 1024 + 1)
    except OSError:
        return [], ['events file unavailable']
    if len(raw) > 2 * 1024 * 1024:
        return [], ['events exceed 2MiB']
    for index, line in enumerate(raw.splitlines(), 1):
        try:
            def unique_fields(pairs):
                fields = {}
                for key, value in pairs:
                    if key in fields:
                        raise ValueError("duplicate event field")
                    fields[key] = value
                return fields
            event = json.loads(line, object_pairs_hook=unique_fields)
            elapsed = event.get('elapsed_s')
            if (type(event.get('seq')) is not int or event['seq'] != index
                    or event.get('name') not in EXPECTED_CHECKS or event['name'] in seen
                    or event.get('status') not in ('PASS', 'FAIL', 'SKIP')
                    or not isinstance(event.get('detail'), str)
                    or (elapsed is not None and (type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < 0))):
                raise ValueError('invalid event fields')
            seen.add(event['name'])
            checks.append(event)
        except (ValueError, TypeError, AttributeError):
            errors.append(f'invalid event at line {index}')
    return checks, errors


class CaptureInterrupted(BaseException):
    def __init__(self, signum):
        self.signum = signum


def stop_process(process, signum):
    if process is None or process.poll() is not None:
        return
    if os.name == 'nt' or not hasattr(os, 'killpg'):
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=2)
        return
    try:
        os.killpg(process.pid, signum)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=2)


def echo(stream, data):
    try:
        if hasattr(stream, 'buffer'):
            stream.buffer.write(data)
        else:
            stream.write(data.decode('utf-8', errors='replace'))
        stream.flush()
        return True
    except (OSError, ValueError):
        return False


def capture_gate(script, args, root, report_base=None, stdout=None, stderr=None, requested_args=None):
    """Parent owns Popen.returncode; every invocation owns an exclusive report directory."""
    collector_started = time.monotonic()
    stdout = stdout if stdout is not None else sys.stdout
    stderr = stderr if stderr is not None else sys.stderr
    root, script = Path(root).resolve(), Path(script).resolve()
    try:
        scratch = root / 'scratch'
        base = Path(report_base) if report_base is not None else scratch / 'code-check'
        if not base.is_absolute():
            base = root / base
        base = base.resolve()
        if not base.is_relative_to(scratch) or scratch.is_symlink():
            raise ValueError('报告目录须在当前工作区 scratch 内，不能通过软链逃逸')
        base.mkdir(parents=True, exist_ok=True)
        directory = Path(tempfile.mkdtemp(prefix=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f-'), dir=base))
        events = directory / 'events.jsonl'
        events.touch(mode=0o600, exist_ok=False)
        log = directory / 'output.log'
        log.touch(mode=0o600, exist_ok=False)
        started = dict(schema_version=1, status='started', collector_pid=os.getpid(), root=str(root), started_utc=utc_stamp(), source_before=source_context(root), requested_args=list(requested_args) if requested_args is not None else list(args), mode='full' if '--full' in args else 'fast', interpreter=dict(path=sys.executable, resolved=str(Path(sys.executable).resolve()), version=sys.version.split()[0], sha256=digest(sys.executable)), data_environment={key: os.environ[key] for key in ('XNLH_DATA_DIR', 'BASELINE_DATA_DIR', 'XNLH_SHM_DATA_DIR') if key in os.environ})
        started['producer_sha256'] = {str(path): digest(path) for path in (script, Path(__file__)) if path.is_file()}
        write_json(directory / 'started.json', started)
    except (OSError, ValueError) as exc:
        print(f'无法创建门禁记录：{exc}', file=stderr)
        return 2

    console_available = echo(stdout, ('门禁记录：' + str(directory) + '\n').encode())
    argv = [sys.executable, '-u', '-B', str(script), *args, '--_gate-events', str(events)]
    process, interrupted, capture_error = None, None, None
    previous_handlers = {}
    if threading.current_thread() is threading.main_thread():
        def interrupt(signum, _frame):
            raise CaptureInterrupted(signum)
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous_handlers[signum] = signal.signal(signum, interrupt)
    started_clock = time.monotonic()
    try:
        with log.open('ab', buffering=0) as stream:
            process = subprocess.Popen(argv, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                while True:
                    chunk = process.stdout.read1(65536)
                    if not chunk:
                        break
                    if stream.write(chunk) != len(chunk):
                        raise OSError("incomplete gate log write")
                    if console_available:
                        console_available = echo(stdout, chunk)
                process.wait()
            finally:
                if process.stdout is not None:
                    process.stdout.close()
    except CaptureInterrupted as exc:
        interrupted = exc.signum
        # Ignore repeat signals while terminating only this gate's own process group.
        for signum in previous_handlers:
            signal.signal(signum, signal.SIG_IGN)
        stop_process(process, interrupted)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        capture_error = f'{type(exc).__name__}: {exc}'
        stop_process(process, signal.SIGTERM)
    finally:
        elapsed = time.monotonic() - started_clock
        for signum, handler in previous_handlers.items():
            signal.signal(signum, handler)

    code = process.returncode if process is not None else None
    parent_code = code if code is not None and code >= 0 else 128-code if code is not None else 2
    checks, event_errors = read_events(events)
    names = {row['name'] for row in checks}
    missing = [name for name in EXPECTED_CHECKS if name not in names]
    failures = [row['name'] for row in checks if row['status'] == 'FAIL']
    skips = [row['name'] for row in checks if row['status'] == 'SKIP']
    status = 'passed' if code == 0 else 'failed' if code is not None else 'launch_failed'
    if code == 0 and missing:
        status, parent_code = 'incomplete', 2
    if code == 0 and failures:
        status, parent_code = 'inconsistent_results', 2
    if capture_error or event_errors:
        status, parent_code = 'recording_failed', 2
    if interrupted is not None:
        status, parent_code = 'interrupted', 128 + interrupted
    hashes = {}
    for label, path in [('log_sha256', log), ('events_sha256', events)]:
        try:
            hashes[label] = digest(path)
        except OSError:
            hashes[label] = None
            capture_error = f'{label} unavailable'
            status, parent_code = 'recording_failed', 2
    receipt = dict(started, status=status, finished_utc=utc_stamp(), elapsed_s=elapsed, actual_child_argv=argv, proc_returncode=code, parent_returncode=parent_code, interrupted_signal=interrupted, capture_error=capture_error, event_errors=event_errors, console_available=console_available, source_after=source_context(root), log=str(log), **hashes, checks=checks, missing_checks=missing, failed_checks=failures, skipped_checks=skips)
    receipt['child_elapsed_s'] = elapsed
    receipt['elapsed_s'] = time.monotonic() - collector_started
    receipt['elapsed_scope'] = 'collector start through metadata finalization; excludes final receipt serialization'
    receipt['full_gate_passed'] = started['mode'] == 'full' and status == 'passed' and not missing and not skips and len(checks) == len(EXPECTED_CHECKS)
    try:
        write_json(directory / 'receipt.json', receipt)
    except (OSError, ValueError) as exc:
        print(f'门禁已结束，但结果保存失败：{exc}；原日志保留在 {directory}', file=stderr)
        return 2
    echo(stdout, ('结果已保存：' + str(directory / 'receipt.json') + '\n').encode())
    return parent_code
