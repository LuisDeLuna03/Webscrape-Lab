import glob
import re
import os
import difflib

files = sorted(glob.glob('Starlink_account_*.html'))
print('FILES', files)
print()
for path in files:
    text = open(path, 'r', encoding='utf-8', errors='ignore').read()
    idx = text.find('Total Data Usage')
    snippet = text[max(0, idx-200):idx+400].replace('\n', ' ')
    print('===', os.path.basename(path), '===')
    print('Total snippet:', snippet)
    sub = text[idx:idx+800]
    m = re.findall(r'<h6[^>]*>([^<]+)</h6>', sub)
    print('Nearby h6 labels:', m[:20])
    print()

for s in ['Starlink_account_Nov-Dec.html', 'Starlink_account_May-Jun.html']:
    text1 = open(s, 'r', encoding='utf-8', errors='ignore').read()
    for t in files:
        if t == s:
            continue
        text2 = open(t, 'r', encoding='utf-8', errors='ignore').read()
        ratio = difflib.SequenceMatcher(None, text1, text2).ratio()
        print(os.path.basename(s), 'vs', os.path.basename(t), 'ratio=', round(ratio, 4))
