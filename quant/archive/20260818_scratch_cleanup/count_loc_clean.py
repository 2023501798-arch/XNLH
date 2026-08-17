import os
import json
from collections import defaultdict

EXCLUDE_DIRS = {'.git', '.venv', '.pytest_cache', '.qoder', '.trae-html-share-packages', '.workbuddy', '__pycache__', 'node_modules', 'tmp_cache', '.claude'}
TEXT_EXTS = {'.py', '.html', '.css', '.js', '.md', '.txt', '.json', '.yaml', '.yml', '.service', '.sh', '.sql', '.toml', '.example'}

def run():
    root = r'd:\XNLH'
    active_by_ext = defaultdict(lambda: {'files': 0, 'lines': 0, 'code': 0, 'comment': 0, 'blank': 0, 'bytes': 0, 'chars': 0})
    archive_by_ext = defaultdict(lambda: {'files': 0, 'lines': 0, 'bytes': 0})
    active_by_mod = defaultdict(lambda: {'files': 0, 'lines': 0, 'bytes': 0})

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
        rel_dir = os.path.relpath(dirpath, root)
        is_archive = 'archive' in rel_dir.lower() or 'llm-trading-phase01-review' in rel_dir.lower()

        parts = rel_dir.split(os.sep)
        mod_name = parts[0] if parts[0] != '.' else 'root'
        if len(parts) > 1 and parts[0] == 'quant':
            mod_name = f"quant/{parts[1]}"

        for f in filenames:
            ext = os.path.splitext(f)[1].lower()
            if ext not in TEXT_EXTS and f not in {'CLAUDE.md', '.gitignore'}:
                continue

            full_path = os.path.join(dirpath, f)
            try:
                with open(full_path, 'r', encoding='utf-8', errors='ignore') as fp:
                    content = fp.read()
                    lines = content.splitlines()

                fsize = os.path.getsize(full_path)
                chars = len(content)
                line_count = len(lines)
                blank_cnt = 0
                comment_cnt = 0
                code_cnt = 0
                for l in lines:
                    s = l.strip()
                    if not s:
                        blank_cnt += 1
                    elif s.startswith('#') or s.startswith('//') or s.startswith('/*') or s.startswith('<!--') or s.startswith('*'):
                        comment_cnt += 1
                    else:
                        code_cnt += 1

                if is_archive:
                    archive_by_ext[ext]['files'] += 1
                    archive_by_ext[ext]['lines'] += line_count
                    archive_by_ext[ext]['bytes'] += fsize
                else:
                    active_by_ext[ext]['files'] += 1
                    active_by_ext[ext]['lines'] += line_count
                    active_by_ext[ext]['code'] += code_cnt
                    active_by_ext[ext]['comment'] += comment_cnt
                    active_by_ext[ext]['blank'] += blank_cnt
                    active_by_ext[ext]['bytes'] += fsize
                    active_by_ext[ext]['chars'] += chars

                    active_by_mod[mod_name]['files'] += 1
                    active_by_mod[mod_name]['lines'] += line_count
                    active_by_mod[mod_name]['bytes'] += fsize
            except Exception:
                pass

    res = {
        'active_by_ext': {k: dict(v) for k, v in active_by_ext.items()},
        'archive_by_ext': {k: dict(v) for k, v in archive_by_ext.items()},
        'active_by_mod': {k: dict(v) for k, v in active_by_mod.items()},
    }
    with open(r'd:\XNLH\quant\scratch\loc_result.json', 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=2)

if __name__ == '__main__':
    run()
