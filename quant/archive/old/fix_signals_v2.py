"""Fix dashboard app.py - ensure proper structure"""
content = open('/opt/xnlh/quant/dashboard/app.py').read()

# Strategy: rebuild the file properly
# 1. Find all route functions
# 2. Put signals function before __main__
# 3. Ensure __main__ has app.run

# Remove any app.run() that's inside route functions
import re

# Find the signals function and extract it
sig_match = re.search(r"(@app\.route\('/api/signals'\).*?return jsonify\(\{.*?\}\))", content, re.DOTALL)
if sig_match:
    signals_func = sig_match.group(1)
else:
    print("Could not find signals function")
    exit(1)

# Remove the signals function from its current position
content_without_signals = content.replace(signals_func, '')

# Find the __main__ block
main_match = re.search(r"(if __name__ == '__main__':\s*\n\s*app\.run\(.*?\))", content_without_signals)
if not main_match:
    # Find just the if __name__ line
    main_idx = content_without_signals.find("if __name__ == '__main__':")
    if main_idx > 0:
        before_main = content_without_signals[:main_idx]
        # Add app.run if missing
        after_main = content_without_signals[main_idx:]
        if 'app.run' not in after_main:
            after_main = "if __name__ == '__main__':\n    app.run(host='0.0.0.0', port=5002, debug=False)\n"
        new_content = before_main + signals_func + '\n\n' + after_main
    else:
        print("Could not find __main__ block")
        exit(1)
else:
    main_block = main_match.group(1)
    before_main = content_without_signals[:main_match.start()]
    new_content = before_main + signals_func + '\n\n' + main_block + '\n'

open('/opt/xnlh/quant/dashboard/app.py', 'w').write(new_content)
print('Dashboard fixed')
