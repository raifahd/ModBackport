#!/bin/sh
set -eu

root=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)
analyzer=${1:-"$root/services/source-analysis/target/source-analysis.jar"}
if [ ! -r "$analyzer" ]; then
    echo "Build the source analyzer JAR first." >&2
    exit 1
fi

scratch=$(mktemp -d)
container=''
cleanup() {
    if [ -n "$container" ]; then
        docker rm "$container" >/dev/null 2>&1 || true
    fi
    rm -rf "$scratch"
}
trap cleanup EXIT
container=$(docker create modbackport-forge-smoke)
mkdir "$scratch/jdk"
docker cp "$container:/opt/jdk/." "$scratch/jdk/"
install -m 0644 "$analyzer" "$scratch/source-analysis.jar"

docker run --rm --network none modbackport-forge-smoke sh -ec '
    stage=$(mktemp -d)
    mkdir "$stage/dependencies"
    count=0
    while IFS= read -r jar; do
        test -n "$jar" || continue
        test -f "$jar"
        case "$jar" in *.jar) ;; *) exit 1 ;; esac
        item=$(printf "%04d" "$count")
        name=$(basename -- "$jar")
        mkdir "$stage/dependencies/$item"
        install -m 0644 "$jar" "$stage/dependencies/$item/$name"
        printf "/compiler/dependencies/%s/%s\n" "$item" "$name" >> "$stage/classpath.txt"
        count=$((count + 1))
    done < /smoke/build/analysis-classpath.txt
    test -s "$stage/classpath.txt"
    tar -C "$stage" -cf - dependencies classpath.txt
' > "$scratch/bundle.tar"
tar -xf "$scratch/bundle.tar" -C "$scratch"
rm "$scratch/bundle.tar"
docker build --platform linux/amd64 --file "$root/services/worker/SourceCompiler.Dockerfile" \
    --tag modbackport-source-compiler:local "$scratch"
