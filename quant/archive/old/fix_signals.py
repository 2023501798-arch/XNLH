"""Fix dashboard app.py - move signals function before __main__"""
content = open('/opt/xnlh/quant/dashboard/app.py').read()

main_idx = content.find("if __name__")
sig_start = content.find("@app.route('/api/signals')")

if main_idx > 0 and sig_start > main_idx:
    # Everything before __main__
    before = content[:main_idx]
    # The signals function (from @app.route to end of file)
    signals_func = content[sig_start:]
    # The __main__ block
    main_block = content[main_idx:sig_start]

    new_content = before + signals_func + '\n\n' + main_block
    open('/opt/xnlh/quant/dashboard/app.py', 'w').write(new_content)
    print('Fixed: signals moved before __main__')
else:
    print(f'main={main_idx}, sig_start={sig_start}')
