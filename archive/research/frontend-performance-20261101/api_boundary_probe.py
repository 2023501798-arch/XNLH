"""Source-only companion audit; no Flask import, .env, database, or network."""
import argparse
import ast
import concurrent.futures
import hashlib
import json
from pathlib import Path
import re
import threading
import time


def inspect(root):
    source = (root / 'quant/dashboard/app.py').read_text(encoding='utf-8')
    tree = ast.parse(source)
    definition = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'get_cached')
    scope = {'time': time, '_CACHE_STORE': {}}
    exec(compile(ast.Module(body=[definition], type_ignores=[]), 'actual_get_cached', 'exec'), scope)
    barrier = threading.Barrier(4)
    calls = []

    def fetcher():
        calls.append(True)
        barrier.wait(timeout=3)
        return {'synthetic': True}

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: scope['get_cached']('same-key', 1.5, fetcher), range(4)))
    assert len(calls) == 4 and all(r == {'synthetic': True} for r in results)
    assets = {}
    for relative in ('static/js/panel.js', 'static/css/panel.css', 'templates/terminal_v6.html'):
        first = root / 'quant/dashboard' / relative
        second = root / 'quant-go/pkg/serve/assets' / relative
        raw = first.read_bytes()
        assets[relative] = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
                            'go_mirror_equal': raw == second.read_bytes()}
        assert assets[relative]['go_mirror_equal']
    js = (root / 'quant/dashboard/static/js/panel.js').read_text(encoding='utf-8')
    start = js.index('async function init()')
    initial = js[start:js.index('  renderStats();', start)]
    init_calls = len(re.findall(r'\bfetch[A-Z]\w*\(\)', initial))
    assert init_calls == 14
    html = (root / 'quant/dashboard/templates/terminal_v6.html').read_text(encoding='utf-8')
    css = (root / 'quant/dashboard/static/css/panel.css').read_text(encoding='utf-8')
    return {'scope': 'source AST and synthetic concurrency only; no backend request or real database',
            'concurrent_cold_requests': 4, 'same_key_fetcher_executions': len(calls),
            'initial_parallel_api_calls': init_calls, 'assets': assets,
            'canvas_dpr_cap_present': 'Math.min(window.devicePixelRatio || 1, 2)' in js,
            'snow_visibility_pause_present': 'if (!document.hidden)' in js,
            'reduced_motion_css_present': 'prefers-reduced-motion' in css,
            'current_background_is_image': '<img id="bg-video"' in html,
            'video_element_present': '<video' in html,
            'app_py_sha256': hashlib.sha256(source.encode()).hexdigest()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    options = parser.parse_args()
    result = inspect(options.root.resolve())
    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))
