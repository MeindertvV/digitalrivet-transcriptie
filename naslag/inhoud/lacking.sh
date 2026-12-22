#!/bin/bash
# Printed pages the site lacks, for one work: fetches only what pages.py needs (meta.json, the site's pages around
# the lacking ones, the scan), runs it, and removes the scan again. python3 with pymupdf.
#   naslag/inhoud/lacking.sh <work> <working dir>      -> <working dir>/pages.json
# When the text of a lacking page is not next to it, it fetches all the site's pages of the work, to look for it.
set -euo pipefail
WORK=$1; DIR=$2; HERE=$(cd "$(dirname "$0")" && pwd)
SITE=https://calvintomoor.com; UA="Mozilla/5.0"
get() {
  for i in 1 2 3 4; do curl -fsS -A "$UA" -o "$1" "$2" && return 0; rm -f "$1"; sleep $((5 * i)); done
  return 1
}
chunk() { [ -s "pages/$1.json" ] || get "pages/$1.json" "$SITE/data/naslag/lezen/$WORK/la/$1.json"; }
mkdir -p "$DIR/pages" && cd "$DIR"
[ -s meta.json ] || get meta.json "$SITE/data/naslag/lezen/$WORK/meta.json"
CHUNKS=$(python3 -I -c "
import json, sys; sys.path.insert(0, '$HERE'); import book
m = json.load(open('meta.json')); ok, _ = book.at_pages(m); idx = {p: i for i, (p, _) in enumerate(m['pages'])}
want = {p for (a, sa), (b, sb) in zip(ok, ok[1:]) if b - a > 1 and sb - sa == b - a for p in (a, b)}
print(' '.join(sorted({str(idx[p] // m['chunk']) for p in want if p in idx})))")
[ -n "$CHUNKS" ] || { echo "[]" > pages.json; echo "$WORK: none lacking"; exit 0; }
for c in $CHUNKS; do chunk $c; done
PDF=$(python3 -I -c "import json; print(json.load(open('meta.json'))['naslag']['scan']['pdf'])")
[ -s vlines.json ] || { get scan.pdf "$SITE/$PDF"; python3 -I "$HERE/vlines.py" scan.pdf vlines.json; rm -f scan.pdf; }
python3 -I "$HERE/lines.py" pages lines.json > /dev/null
python3 -I "$HERE/pages.py" meta.json lines.json vlines.json > pages.json 2> base.txt
if python3 -I -c "import json, sys
sys.exit(not any('elsewhere' in x and not x.get('list') for x in json.load(open('pages.json'))))"; then
  N=$(python3 -I -c "import json; d = json.load(open('meta.json')); print(-(-len(d['pages']) // d['chunk']))")
  for c in $(seq 0 $((N - 1))); do chunk $c; done
  python3 -I "$HERE/lines.py" pages lines.json > /dev/null
  python3 -I "$HERE/pages.py" meta.json lines.json vlines.json > pages.json 2> base.txt
fi
python3 -I -c "
import json, collections
def kind(x):
    if x.get('blank') or x.get('title'): return 'blank or title'
    if x['begins_at']: return 'next to it'
    if x.get('list'): return 'contents or register'
    return 'elsewhere' if x.get('elsewhere') else 'not on the site'
d = json.load(open('pages.json')); n = collections.Counter(map(kind, d))
print('$WORK:', len(d), 'lacking;', ', '.join('%d %s' % (v, k) for k, v in n.items()) + ';',
      sum(len(x['contents']) for x in d), 'contents entries on them')"
