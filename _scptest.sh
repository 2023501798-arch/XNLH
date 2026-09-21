#!/bin/bash
cd /tmp
echo hello-xnlh > _t.txt
for P in 7897 10808; do
  echo "=== proxy $P : ssh 命令通道 ==="
  timeout 20 ssh -o "ProxyCommand=nc -X 5 -x 127.0.0.1:$P %h %p" -o ConnectTimeout=10 -o BatchMode=yes -i ~/.ssh/xnlh-new -p 2222 admin@8.219.7.110 'echo ssh-ok' 2>&1 | tail -2
  echo "=== proxy $P : scp -O ==="
  timeout 25 scp -O -o "ProxyCommand=nc -X 5 -x 127.0.0.1:$P %h %p" -o ConnectTimeout=10 -i ~/.ssh/xnlh-new -P 2222 _t.txt admin@8.219.7.110:/tmp/_t_scp.txt 2>&1 | tail -2
  echo "=== proxy $P : scp 传统协议+无压缩 (无 -C) ==="
  timeout 25 scp -O -o "ProxyCommand=nc -X 5 -x 127.0.0.1:$P %h %p" -o ConnectTimeout=10 -i ~/.ssh/xnlh-new -P 2222 _t.txt admin@8.219.7.110:/tmp/_t_scp2.txt 2>&1 | tail -2
  echo "=== proxy $P : ssh cat 通道传文件 ==="
  timeout 25 ssh -o "ProxyCommand=nc -X 5 -x 127.0.0.1:$P %h %p" -o ConnectTimeout=10 -o BatchMode=yes -i ~/.ssh/xnlh-new -p 2222 admin@8.219.7.110 'cat > /tmp/_t_sshcat.txt && echo cat-ok' < _t.txt 2>&1 | tail -2
done
