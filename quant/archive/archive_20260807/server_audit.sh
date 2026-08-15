#!/bin/bash
# List all files in /opt/xnlh/ scripts, tmp, etc
echo "=== /opt/xnlh/ top level ==="
ls -la /opt/xnlh/

echo ""
echo "=== /opt/xnlh/scripts/ ==="
ls -la /opt/xnlh/scripts/ 2>/dev/null || echo "  (not found)"

echo ""
echo "=== /opt/xnlh/quant/scripts/ ==="
ls -la /opt/xnlh/quant/scripts/ 2>/dev/null || echo "  (not found)"

echo ""
echo "=== /tmp/ .py files ==="
ls -la /tmp/*.py 2>/dev/null || echo "  (none)"

echo ""
echo "=== /opt/xnlh/data/logs/ sizes ==="
du -sh /opt/xnlh/data/logs/

echo ""
echo "=== Log file sizes ==="
ls -lh /opt/xnlh/data/logs/

echo ""
echo "=== /opt/xnlh/data/ all files ==="
ls -lh /opt/xnlh/data/

echo ""
echo "=== Disk usage ==="
df -h /opt/xnlh/

echo ""
echo "=== /opt/xnlh/ total size ==="
du -sh /opt/xnlh/
du -sh /opt/xnlh/data/
du -sh /opt/xnlh/quant/
du -sh /opt/xnlh/.venv/
