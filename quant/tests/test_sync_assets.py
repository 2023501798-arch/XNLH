"""
单元测试: 面板静态资源双源镜像同步工具 (quant/scripts/sync_assets.py)
===================================================================
验证重点:
  1. 防隐式覆盖: 显式单向同步能够免疫目标端 mtime 倒挂（目标端更新不导致错误覆盖基准端）；
  2. 防缺失逃逸: 两端缺失或源端缺失必须准确拦截并返回 False，绝不能假报成功；
  3. CLI 守卫: 无参数或参数冲突时阻断执行并返回非零码。
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

from quant.scripts.sync_assets import (
    check_assets,
    main,
    parse_args,
    sha256_file,
    sync_assets,
)


@pytest.fixture
def asset_env(tmp_path: Path):
    """构建隔离的 Python 与 Go 双端前端资产沙箱目录。"""
    py_dir = tmp_path / "quant" / "dashboard"
    go_dir = tmp_path / "quant-go" / "pkg" / "serve" / "assets"

    py_dir.mkdir(parents=True)
    go_dir.mkdir(parents=True)

    pairs = [
        ("templates/terminal_v6.html", "templates/terminal_v6.html"),
        ("static/js/panel.js", "static/js/panel.js"),
        ("static/css/panel.css", "static/css/panel.css"),
    ]

    # 初始化为完全一致的内容
    for rel_py, rel_go in pairs:
        f_py = py_dir / rel_py
        f_go = go_dir / rel_go
        f_py.parent.mkdir(parents=True, exist_ok=True)
        f_go.parent.mkdir(parents=True, exist_ok=True)
        content = f"/* content for {rel_py} */\n".encode("utf-8")
        f_py.write_bytes(content)
        f_go.write_bytes(content)

    return py_dir, go_dir, pairs


def test_check_assets_match(asset_env):
    py_dir, go_dir, _ = asset_env
    assert check_assets(py_dir=py_dir, go_dir=go_dir, verbose=False) is True


def test_check_assets_detects_drift(asset_env):
    py_dir, go_dir, _ = asset_env
    # 破坏 js 一致性
    (py_dir / "static/js/panel.js").write_bytes(b"console.log('py modified');")
    assert check_assets(py_dir=py_dir, go_dir=go_dir, verbose=False) is False


def test_check_assets_detects_missing_py(asset_env):
    py_dir, go_dir, _ = asset_env
    (py_dir / "static/css/panel.css").unlink()
    assert check_assets(py_dir=py_dir, go_dir=go_dir, verbose=False) is False


def test_check_assets_detects_missing_go(asset_env):
    py_dir, go_dir, _ = asset_env
    (go_dir / "templates/terminal_v6.html").unlink()
    assert check_assets(py_dir=py_dir, go_dir=go_dir, verbose=False) is False


def test_check_assets_detects_missing_both(asset_env):
    py_dir, go_dir, _ = asset_env
    (py_dir / "static/js/panel.js").unlink()
    (go_dir / "static/js/panel.js").unlink()
    assert check_assets(py_dir=py_dir, go_dir=go_dir, verbose=False) is False


def test_sync_to_go_overrides_newer_target_mtime(asset_env):
    """
    关键验证: 即使 Go 端由于 git/编辑原因拥有更新的 mtime，
    指定 --to-go 仍必须以 Python 为准，严禁反向覆盖 Python。
    """
    py_dir, go_dir, pairs = asset_env
    py_file = py_dir / "static/js/panel.js"
    go_file = go_dir / "static/js/panel.js"

    correct_py_code = b"const VERSION = 'correct_python_v2';\n"
    stale_go_code = b"const VERSION = 'stale_go_v1';\n"

    py_file.write_bytes(correct_py_code)
    go_file.write_bytes(stale_go_code)

    # 人为将 Go 文件的 mtime 设置为未来 10 小时
    future_time = time.time() + 36000
    os.utime(go_file, (future_time, future_time))

    assert go_file.stat().st_mtime > py_file.stat().st_mtime

    # 执行 --to-go 同步
    ok, count, errors = sync_assets("to-go", py_dir=py_dir, go_dir=go_dir, asset_pairs=pairs, verbose=False)
    assert ok is True
    assert count == 1
    assert len(errors) == 0

    # 验证: Go 端被更新为 Python 正确代码，Python 端未被篡改
    assert go_file.read_bytes() == correct_py_code
    assert py_file.read_bytes() == correct_py_code


def test_sync_to_py_overrides_newer_target_mtime(asset_env):
    """
    关键验证: 指定 --to-py 时以 Go 为基准单向同步覆盖至 Python。
    """
    py_dir, go_dir, pairs = asset_env
    py_file = py_dir / "static/css/panel.css"
    go_file = go_dir / "static/css/panel.css"

    stale_py_css = b"body { color: red; }\n"
    correct_go_css = b"body { color: green; }\n"

    py_file.write_bytes(stale_py_css)
    go_file.write_bytes(correct_go_css)

    # 人为将 Py 文件的 mtime 设置为未来 10 小时
    future_time = time.time() + 36000
    os.utime(py_file, (future_time, future_time))

    assert py_file.stat().st_mtime > go_file.stat().st_mtime

    ok, count, errors = sync_assets("to-py", py_dir=py_dir, go_dir=go_dir, asset_pairs=pairs, verbose=False)
    assert ok is True
    assert count == 1
    assert len(errors) == 0

    assert py_file.read_bytes() == correct_go_css
    assert go_file.read_bytes() == correct_go_css


def test_sync_fails_when_both_files_missing(asset_env):
    """
    关键验证: 两端均缺失某资产时，绝不可假装成功，必须返回 ok=False 并输出具体错误。
    """
    py_dir, go_dir, _ = asset_env
    # 模拟两端完全缺失 test_ghost.js
    pairs = [("static/js/test_ghost.js", "static/js/test_ghost.js")]

    ok, count, errors = sync_assets("to-go", py_dir=py_dir, go_dir=go_dir, asset_pairs=pairs, verbose=False)
    assert ok is False
    assert count == 0
    assert len(errors) == 1
    assert "两端均缺失文件" in errors[0]


def test_sync_fails_when_source_missing(asset_env):
    """
    关键验证: 源端缺失时不可盲目执行，必须报错阻断。
    """
    py_dir, go_dir, pairs = asset_env
    (py_dir / "templates/terminal_v6.html").unlink()

    ok, count, errors = sync_assets("to-go", py_dir=py_dir, go_dir=go_dir, asset_pairs=pairs, verbose=False)
    assert ok is False
    assert len(errors) == 1
    assert "源端缺失文件" in errors[0]
    # 目标端保留未受损
    assert (go_dir / "templates/terminal_v6.html").exists()


def test_sync_invalid_direction(asset_env):
    py_dir, go_dir, pairs = asset_env
    with pytest.raises(ValueError, match="无效的同步方向"):
        sync_assets("bidirectional", py_dir=py_dir, go_dir=go_dir, asset_pairs=pairs, verbose=False)


def test_cli_requires_explicit_arguments():
    """验证不带参数运行时被 CLI 校验直接拦截（退出码 2）。"""
    with pytest.raises(SystemExit) as exc_info:
        main([])
    assert exc_info.value.code == 2


def test_cli_prohibits_mutually_exclusive_args():
    """验证同时传入 --to-go 和 --to-py 被拦截（退出码 2）。"""
    with pytest.raises(SystemExit) as exc_info:
        main(["--to-go", "--to-py"])
    assert exc_info.value.code == 2


def test_cli_check_clean_on_repo():
    """验证当前仓库真实前端资源同源检查返回 0。"""
    assert main(["--check"]) == 0
