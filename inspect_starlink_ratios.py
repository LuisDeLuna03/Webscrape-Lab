import glob
import difflib
import os

files = sorted(glob.glob('Starlink_account_*.html'))
suspicious = ['Starlink_account_Nov-Dec.html', 'Starlink_account_May-Jun.html']
for s in suspicious:
    text1 = open(s, 'r', encoding='utf-8', errors='ignore').read()
    print('---', os.path.basename(s), '---')
    for t in files:
        if t == s:
            continue
        text2 = open(t, 'r', encoding='utf-8', errors='ignore').read()
        ratio = difflib.SequenceMatcher(None, text1, text2).ratio()
        print(os.path.basename(s), 'vs', os.path.basename(t), 'ratio=', round(ratio, 4))
