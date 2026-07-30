"""Fix dashboard app.py - move signal_history before __main__"""
import re

content = open('/opt/xnlh/quant/dashboard/app.py').read()

# Find signal_history function
pattern = r"(@app\.route\('/api/signal_history'\).*?return jsonify\(\{[^}]*\}\))"
match = re.search(pattern, content, re.DOTALL)

if not match:
    print("Could not find signal_history function")
    exit(1)

sig_func = match.group(1)

# Remove it from content
content_no_sig = content[:match.start()] + content[match.end():]

# Remove ALL __main__ blocks and app.run() calls
# Split by __main__ and take everything before it
main_idx = content_no_sig.find("if __name__ == '__main__':")
if main_idx > 0:
    before_main = content_no_sig[:main_idx].rstrip()
else:
    before_main = content_no_sig.rstrip()

# Build clean file
new_content = before_main + "\n\n" + sig_func + "\n\n"
new_content += "if __name__ == '__main__':\n"
new_content += "    app.run(host='0.0.0.0', port=5002, debug=False)\n"

open('/opt/xnlh/quant/dashboard/app.py', 'w').write(new_content)
print("Dashboard app.py fixed")
