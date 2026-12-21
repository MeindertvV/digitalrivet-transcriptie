#!/bin/bash
# The contents of a naslagwerk rebuilt from its print: python3 with pymupdf and numpy.
#   naslag/inhoud/run.sh kersten-dogmatiek-1 <working dir>      -> <working dir>/toc.json and outline.txt
# The scan's pages are its printed pages plus OFF (kersten-dogmatiek-1: bl. 5 is scan 9 of 1, so 3 of 0).
set -euo pipefail
WORK=$1; DIR=$2; OFF=${OFF:-3}; HERE=$(cd "$(dirname "$0")" && pwd)
SITE=https://calvintomoor.com; UA="Mozilla/5.0"
mkdir -p "$DIR/pages" && cd "$DIR"
[ -s meta.json ] || curl -fsS -A "$UA" -o meta.json "$SITE/data/naslag/lezen/$WORK/meta.json"
N=$(python3 -c "import json; d=json.load(open('meta.json')); print((len(d['pages']) + d['chunk'] - 1) // d['chunk'])")
for c in $(seq 0 $((N - 1))); do
  [ -s pages/$c.json ] || curl -fsS -A "$UA" -o pages/$c.json "$SITE/data/naslag/lezen/$WORK/la/$c.json"
done
PDF=$(python3 -c "import json; print(json.load(open('meta.json'))['naslag']['scan']['pdf'])")
[ -s scan.pdf ] || curl -fsS -A "$UA" -o scan.pdf "$SITE/$PDF"
python3 -I "$HERE/lines.py" pages lines.json
python3 -I "$HERE/vlines.py" scan.pdf vlines.json
python3 -I "$HERE/cands.py" lines.json vlines.json cands.json "$OFF" scan.pdf
python3 -I "$HERE/classify.py" cands.json kinds.json
python3 -I "$HERE/build.py" kinds.json "$HERE/$WORK.ovr.json" toc.json > outline.txt
tail -1 outline.txt
