#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
home="$HOME/.cache/vfp"
mkdir -p "$home"
rev=14cda36b68ca5df18f78837e2f0a771009bdbb53
docker build -t vfp:demo - < runtime/Dockerfile.demo
if [ ! -f "$home/source.tgz" ]; then
    curl -fLsS "https://codeload.github.com/ccache/ccache/tar.gz/$rev" -o "$home/source.tgz.part"
    mv "$home/source.tgz.part" "$home/source.tgz"
fi
echo "deace40d4d3083a3e0a97f95401d2fdab1154deecbc70549cd3d3b3bd02daef8  $home/source.tgz" | sha256sum -c -
dir=$(mktemp -d "$home/input.XXXXXXXX")
mkdir "$dir"/{seed,cold}
for variant in base A B; do
    mkdir "$dir/$variant"
    tar xzf "$home/source.tgz" -C "$dir/$variant" --strip-components=1
    if [ "$variant" != base ]; then
        git -C "$dir/$variant" apply --reverse "$PWD"/fixtures/patches/"$variant"-*.patch
    fi
done
chmod 755 "$dir"
docker run --rm --network none --cpus 4 --memory 3072m --memory-swap 3072m \
    --user "$(id -u):$(id -g)" -v "$dir/base:/src:ro" -v "$dir/seed:/seed" \
    -v "$PWD/runtime/build-demo.sh:/build.sh:ro" vfp:demo bash /build.sh
ln -sfn "$dir" "$home/current"
echo "Seed ready: $dir"
