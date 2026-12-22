#!/bin/bash
# The contents of a naslagwerk rebuilt from its print: python3 with pymupdf and numpy.
#   naslag/inhoud/run.sh kersten-dogmatiek-1 <working dir>      -> <working dir>/toc.json and outline.txt
# Which scan holds which printed page comes from meta.json (naslag.scan.at); OFF=<n> instead takes scan = page + n.
# Without naslag/inhoud/<work>.json it stops after the drafts: inhoud.txt (the printed INHOUD), missing.txt, and
# pages.json (printed pages the site lacks).
set -euo pipefail
WORK=$1; DIR=$2; HERE=$(cd "$(dirname "$0")" && pwd)
SITE=https://calvintomoor.com; UA="Mozilla/5.0"
mkdir -p "$DIR/pages" && cd "$DIR"
[ -s meta.json ] || curl -fsS -A "$UA" -o meta.json "$SITE/data/naslag/lezen/$WORK/meta.json"
N=$(python3 -I -c "import json; d=json.load(open('meta.json')); print((len(d['pages']) + d['chunk'] - 1) // d['chunk'])")
for c in $(seq 0 $((N - 1))); do
  [ -s pages/$c.json ] || curl -fsS -A "$UA" -o pages/$c.json "$SITE/data/naslag/lezen/$WORK/la/$c.json"
done
PDF=$(python3 -I -c "import json; print(json.load(open('meta.json'))['naslag']['scan']['pdf'])")
[ -s scan.pdf ] || curl -fsS -A "$UA" -o scan.pdf "$SITE/$PDF"
python3 -I "$HERE/lines.py" pages lines.json
python3 -I "$HERE/vlines.py" scan.pdf vlines.json
if [ -n "${OFF:-}" ]; then SCANS=$OFF; else
  SCANS=scans.json
  python3 -I -c "import json; d=json.load(open('meta.json')); json.dump({str(p): s - 1 for p, s in d['naslag']['scan']['at']}, open('scans.json', 'w'))"
fi
python3 -I "$HERE/inhoud.py" vlines.json > inhoud.txt
python3 -I "$HERE/missing.py" lines.json vlines.json "$SCANS" scan.pdf missing.json > missing.txt
python3 -I "$HERE/pages.py" meta.json lines.json vlines.json > pages.json
python3 -I "$HERE/cands.py" lines.json vlines.json cands.json "$SCANS" scan.pdf
python3 -I "$HERE/classify.py" cands.json kinds.json
[ -f "$HERE/$WORK.json" ] || { echo "no $HERE/$WORK.json: see inhoud.txt, missing.txt and kinds.json"; exit 0; }
python3 -I "$HERE/build.py" kinds.json "$HERE/$WORK.json" toc.json > outline.txt
tail -1 outline.txt
