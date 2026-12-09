#!/bin/sh
set -eu
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
cd "$scratch"
temurin=OpenJDK16U-jdk_x64_linux_hotspot_16.0.2_7.tar.gz
curl -fSL "https://github.com/adoptium/temurin16-binaries/releases/download/jdk-16.0.2%2B7/$temurin" -o "$temurin"
echo "323d6d7474a359a28eff7ddd0df8e65bd61554a8ed12ef42fd9365349e573c2c  $temurin" | sha256sum -c -
mkdir /opt/jdk
tar -xzf "$temurin" --strip-components=1 -C /opt/jdk
/opt/jdk/bin/java -version 2>&1 | grep '64-Bit'
mdk=forge-1.17.1-37.1.1-mdk.zip
curl -fSL "https://maven.minecraftforge.net/net/minecraftforge/forge/1.17.1-37.1.1/$mdk" -o "$mdk"
echo "ef5c002322919c85179f934a85084c147dd02408  $mdk" | sha1sum -c -
unzip -q "$mdk" -d /opt/mdk
grep 'ForgeGradle' /opt/mdk/build.gradle
grep -E 'channel: .official., version: .1\.17\.1.' /opt/mdk/build.gradle
properties=/opt/mdk/gradle/wrapper/gradle-wrapper.properties
cat "$properties"
case "$(grep '^distributionUrl=' "$properties")" in
  *gradle-7.2-bin.zip) sha=f581709a9c35e9cb92e16f585d2c4bc99b2b1a5f85d2badbd3dc6bff59e1e6dd ;;
  *gradle-7.2-all.zip) sha=a8da5b02437a60819cad23e10fc7e9cf32bcb57029d9cb277e26eeff76ce014b ;;
  *) echo "Unexpected Gradle distribution in verified MDK" >&2; exit 1 ;;
esac
printf '\ndistributionSha256Sum=%s\n' "$sha" >> "$properties"
chmod +x /opt/mdk/gradlew
