#!/bin/sh
set -eu

root=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)
analyzer=${1:-"$root/services/source-analysis/target/source-analysis.jar"}
if [ ! -r "$analyzer" ]; then
    echo "Build the source analyzer JAR first." >&2
    exit 1
fi

scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
cp "$analyzer" "$scratch/source-analysis.jar"
chmod 0644 "$scratch/source-analysis.jar"
docker run --rm --network none \
    --volume "$scratch/source-analysis.jar:/source-analysis.jar:ro" \
    modbackport-forge-smoke sh -ec '
        java -jar /source-analysis.jar index /smoke/build/analysis-classpath.txt /tmp/types.json
        cat /tmp/types.json
    ' > "$scratch/target-index.json"
docker build --file "$root/services/worker/SourceParser.Dockerfile" \
    --tag modbackport-source-parser:local "$scratch"
