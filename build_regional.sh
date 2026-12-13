#!/usr/bin/env bash
# Build both BirdSpotter databases from an authorized regional eBird ZIP.
set -euo pipefail

if [[ $# -lt 1 || $# -gt 2 ]]; then
    printf 'Usage: bash build_regional.sh /path/to/regional-ebd.zip [output-directory]\n' >&2
    exit 2
fi

archive=$1
output=${2:-data/regional}
project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
member=$(python3 - "$archive" <<'PY'
from pathlib import PurePosixPath
import sys
from zipfile import ZipFile

with ZipFile(sys.argv[1]) as archive:
    members = []
    for member in archive.namelist():
        name = PurePosixPath(member).name
        if name.startswith('ebd_') and name.endswith('.txt') and not name.endswith('_provisional.txt'):
            members.append(member)
    if len(members) != 1:
        sys.exit('Expected one approved eBird observation TXT member in the ZIP.')
    with archive.open(members[0]) as data:
        header = data.readline().decode('utf-8-sig').rstrip('\r\n').split('\t')
    expected = {
        4: 'CATEGORY', 6: 'COMMON NAME', 7: 'SCIENTIFIC NAME',
        11: 'OBSERVATION COUNT', 17: 'COUNTRY CODE', 19: 'STATE CODE',
        20: 'COUNTY', 21: 'COUNTY CODE', 26: 'LOCALITY', 27: 'LOCALITY ID',
        28: 'LOCALITY TYPE', 29: 'LATITUDE', 30: 'LONGITUDE',
        31: 'OBSERVATION DATE', 35: 'SAMPLING EVENT IDENTIFIER',
        45: 'ALL SPECIES REPORTED', 46: 'GROUP IDENTIFIER', 48: 'APPROVED',
    }
    if len(header) < max(expected) or any(header[i - 1] != field for i, field in expected.items()):
        sys.exit('This archive does not match the EBD column layout used by filter_birds.awk.')
    print(members[0])
PY
)

mkdir -p -- "$(dirname -- "$output")"
mkdir -- "$output"
reduced="$output/reduced.tsv.gz"
compile_to="$output/birdspotter-native"
filter="$project_dir/filter_birds.awk"

unzip -p "$archive" "$member" | LC_ALL=C awk -f "$filter" | gzip -1 -c > "$reduced.partial"
gzip -t "$reduced.partial"
mv -- "$reduced.partial" "$reduced"

c++ -std=c++17 -O3 "$project_dir/aggregate_native.cpp" -lsqlite3 -lz -o "$compile_to"
python3 "$project_dir/build_fast.py" --input "$reduced" --db "$output/hotspots.sqlite" --binary "$compile_to"
python3 "$project_dir/build_knowledge.py" --input "$reduced" --db "$output/knowledge.sqlite" \
    --national-db "$output/hotspots.sqlite" --binary "$compile_to"
printf '\nFrom the repository root, run:\nstreamlit run streamlit_app.py --server.address 127.0.0.1 -- --sites %q --knowledge %q\n' \
    "$output/hotspots.sqlite" "$output/knowledge.sqlite"
