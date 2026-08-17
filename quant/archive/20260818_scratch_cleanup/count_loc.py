import os
from collections import defaultdict

EXCLUDE_DIRS = {'.git', '.venv', '.pytest_cache', '.qoder', '.trae-html-share-packages', '.workbuddy', '__pycache__', 'node_modules', 'tmp_cache', '.claude'}
TEXT_EXTS = {'.py', '.html', '.css', '.js', '.md', '.txt', '.json', '.yaml', '.yml', '.service', '.sh', '.sql', '.toml'}

def count_project(root_dir):
    stats_by_ext = defaultdict(lambda: {'files': 0, 'lines': 0, 'code_lines': 0, 'blank_lines': 0, 'comment_lines': 0, 'bytes': 0, 'chars': 0})
    stats_by_dir = defaultdict(lambda: {'files': 0, 'lines': 0, 'bytes': 0})
    
    # Active vs Archive
    active_stats = {'files': 0, 'lines': 0, 'code_lines': 0, 'bytes': 0, 'chars': 0}
    archive_stats = {'files': 0, 'lines': 0, 'code_lines': 0, 'bytes': 0, 'chars': 0}

    for dirpath, dirnames, filenames in os.walk(root_dir):
        # prune exclude dirs
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
        
        rel_dir = os.path.relpath(dirpath, root_dir)
        is_archive = 'archive' in rel_dir.lower() or 'llm-trading-phase01-review' in rel_dir.lower()
        
        # determine top section
        parts = rel_dir.split(os.sep)
        top_section = parts[0] if parts[0] != '.' else 'root'
        if len(parts) > 1 and parts[0] == 'quant':
            top_section = f"quant/{parts[1]}"

        for f in filenames:
            ext = os.path.splitext(f)[1].lower()
            if ext not in TEXT_EXTS and f not in {'CLAUDE.md', '.gitignore', '.env.example'}:
                continue
            if ext == '' and f not in {'CLAUDE.md', '.gitignore', '.env.example'}:
                continue

            full_path = os.path.join(dirpath, f)
            try:
                with open(full_path, 'r', encoding='utf-8', errors='ignore') as fp:
                    content = fp.read()
                    lines = content.splitlines()
                    
                file_size = os.path.getsize(full_path)
                char_count = len(content)
                line_count = len(lines)
                
                blank_cnt = 0
                comment_cnt = 0
                code_cnt = 0
                for line in lines:
                    s = line.strip()
                    if not s:
                        blank_cnt += 1
                    elif s.startswith('#') or s.startswith('//') or s.startswith('/*') or s.startswith('<!--') or s.startswith('*'):
                        comment_cnt += 1
                    else:
                        code_cnt += 1

                ext_key = ext if ext else 'no_ext'
                stats_by_ext[ext_key]['files'] += 1
                stats_by_ext[ext_key]['lines'] += line_count
                stats_by_ext[ext_key]['code_lines'] += code_cnt
                stats_by_ext[ext_key]['blank_lines'] += blank_cnt
                stats_by_ext[ext_key]['comment_lines'] += comment_cnt
                stats_by_ext[ext_key]['bytes'] += file_size
                stats_by_ext[ext_key]['chars'] += char_count

                stats_by_dir[top_section]['files'] += 1
                stats_by_dir[top_section]['lines'] += line_count
                stats_by_dir[top_section]['bytes'] += file_size

                target_dict = archive_stats if is_archive else active_stats
                target_dict['files'] += 1
                target_dict['lines'] += line_count
                target_dict['code_lines'] += code_cnt
                target_dict['bytes'] += file_size
                target_dict['chars'] += char_count

            except Exception as e:
                pass

    return stats_by_ext, stats_by_dir, active_stats, archive_stats

if __name__ == '__main__':
    root = r'd:\XNLH'
    by_ext, by_dir, active, archive = count_project(root)
    
    print("=== 1. 活跃代码与文本汇总 (ACTIVE / 生产与开发) ===")
    print(f"活跃文件数: {active['files']} 个")
    print(f"活跃总行数: {active['lines']:,} 行 (有效代码/内容行: {active['code_lines']:,} 行)")
    print(f"活跃总字符数: {active['chars']:,} 字符 (~{active['bytes']/1024/1024:.2f} MB)")
    print()

    print("=== 2. 归档历史汇总 (ARCHIVE / 历史与废弃) ===")
    print(f"归档文件数: {archive['files']} 个")
    print(f"归档总行数: {archive['lines']:,} 行")
    print(f"归档总字符数: {archive['chars']:,} 字符 (~{archive['bytes']/1024/1024:.2f} MB)")
    print()

    print("=== 3. 全项目合计 (ACTIVE + ARCHIVE) ===")
    total_files = active['files'] + archive['files']
    total_lines = active['lines'] + archive['lines']
    total_chars = active['chars'] + archive['chars']
    total_bytes = active['bytes'] + archive['bytes']
    print(f"全量文本文件: {total_files} 个")
    print(f"全量总行数: {total_lines:,} 行")
    print(f"全量总字符: {total_chars:,} 字符 (~{total_bytes/1024/1024:.2f} MB)")
    print()

    print("=== 4. 按文件类型统计 (活跃 + 归档) ===")
    print(f"{'后缀':<10} {'文件数':<8} {'总行数':<10} {'有效行':<10} {'注释行':<10} {'空行':<8} {'大小(KB)':<10}")
    print("-" * 70)
    for ext, s in sorted(by_ext.items(), key=lambda x: x[1]['lines'], reverse=True):
        print(f"{ext:<10} {s['files']:<8} {s['lines']:<10,d} {s['code_lines']:<10,d} {s['comment_lines']:<10,d} {s['blank_lines']:<8,d} {s['bytes']/1024:<10.1f}")
    print()

    print("=== 5. 按核心目录模块统计 ===")
    print(f"{'模块目录':<25} {'文件数':<8} {'总行数':<12} {'大小(KB)':<10}")
    print("-" * 60)
    for d, s in sorted(by_dir.items(), key=lambda x: x[1]['lines'], reverse=True):
        print(f"{d:<25} {s['files']:<8} {s['lines']:<12,d} {s['bytes']/1024:<10.1f}")
