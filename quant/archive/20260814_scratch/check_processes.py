import psutil

print("=== Running Python Processes ===")
for p in psutil.process_iter(['pid', 'name', 'cmdline']):
    try:
        if 'python' in p.info['name'].lower():
            cmd = " ".join(p.info['cmdline']) if p.info['cmdline'] else ""
            print(f"PID: {p.info['pid']} | CMD: {cmd}")
    except Exception:
        pass
