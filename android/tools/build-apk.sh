#!/usr/bin/env bash
# U-뉴스 APK 빌드 — Gradle/AndroidX 없이 JDK 17 + Android build-tools 34 로 조립한다.
#
# 필요한 환경 변수
#   JAVA_HOME    JDK 17 경로 (javac, keytool)
#   BUILD_TOOLS  android build-tools 폴더 (aapt2, d8, zipalign, apksigner)
#   ANDROID_JAR  platforms/android-34/android.jar
# 선택
#   KEYSTORE     서명 키 (기본: android/keystore/release.keystore)
#   KS_ALIAS     키 별칭 (기본: unews)
#   KS_PASS      키 비밀번호 (키 파일을 새로 만들 때도 이 값 사용)
#   OUT          중간 산출물 폴더 (기본: android/build)
#   VERSION_CODE / VERSION_NAME (기본: 4 / 1.1.2)
#
# 사용: android/tools/build-apk.sh [/출력/경로.apk]
#
# 웹 UI 는 docs/index.html 하나를 고쳐 쓰고(깃허브 페이지와 같은 파일),
# 빌드할 때 android/app/src/main/assets/index.html 로 복사해 APK 에 넣는다.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ANDROID_DIR=$(dirname "$HERE")
REPO_DIR=$(dirname "$ANDROID_DIR")
MAIN="$ANDROID_DIR/app/src/main"

: "${JAVA_HOME:?JAVA_HOME 을 JDK 17 경로로 지정하세요}"
: "${BUILD_TOOLS:?BUILD_TOOLS 를 build-tools 폴더로 지정하세요}"
: "${ANDROID_JAR:?ANDROID_JAR 를 android.jar 경로로 지정하세요}"

KEYSTORE=${KEYSTORE:-$ANDROID_DIR/keystore/release.keystore}
KS_ALIAS=${KS_ALIAS:-unews}
KS_PASS=${KS_PASS:?KS_PASS 를 지정하세요}
OUT=${OUT:-$ANDROID_DIR/build}
APK_OUT=${1:-$REPO_DIR/UNews.apk}
PKG=com.kimtaeyoun.unews
VERSION_CODE=${VERSION_CODE:-4}
VERSION_NAME=${VERSION_NAME:-1.1.2}

export PATH="$JAVA_HOME/bin:$PATH"

rm -rf "$OUT"
mkdir -p "$OUT/classes" "$OUT/dex" "$OUT/gen"

echo "== 0. 웹 UI 복사 (docs/index.html -> assets/index.html)"
mkdir -p "$MAIN/assets"
cp -f "$REPO_DIR/docs/index.html" "$MAIN/assets/index.html"

echo "== 1. 리소스 컴파일 (aapt2 compile)"
"$BUILD_TOOLS/aapt2" compile --dir "$MAIN/res" -o "$OUT/res.zip"

echo "== 2. 리소스 링크 (aapt2 link)"
sed -e "s|<manifest xmlns:android=\"http://schemas.android.com/apk/res/android\">|<manifest xmlns:android=\"http://schemas.android.com/apk/res/android\" package=\"$PKG\">|" \
    -e "s|android:versionCode=\"[^\"]*\"|android:versionCode=\"$VERSION_CODE\"|" \
    -e "s|android:versionName=\"[^\"]*\"|android:versionName=\"$VERSION_NAME\"|" \
  "$MAIN/AndroidManifest.xml" > "$OUT/AndroidManifest.xml"
grep -q "package=\"$PKG\"" "$OUT/AndroidManifest.xml"
grep -q "android:versionCode=\"$VERSION_CODE\"" "$OUT/AndroidManifest.xml"

"$BUILD_TOOLS/aapt2" link -o "$OUT/base.apk" \
  -I "$ANDROID_JAR" \
  --manifest "$OUT/AndroidManifest.xml" \
  -R "$OUT/res.zip" \
  -A "$MAIN/assets" \
  --java "$OUT/gen" \
  --min-sdk-version 26 \
  --target-sdk-version 34 \
  --version-code "$VERSION_CODE" \
  --version-name "$VERSION_NAME" \
  --auto-add-overlay
find "$OUT/gen" -name 'R.java'

echo "== 3. Java 컴파일 (소스 + 생성된 R.java)"
# shellcheck disable=SC2046
javac -nowarn -encoding UTF-8 -source 11 -target 11 -classpath "$ANDROID_JAR" -d "$OUT/classes" \
  $(find "$MAIN/java" "$OUT/gen" -name '*.java')

echo "== 4. dex 생성 (d8, min-api 26)"
# shellcheck disable=SC2046
"$BUILD_TOOLS/d8" --lib "$ANDROID_JAR" --min-api 26 --output "$OUT/dex" \
  $(find "$OUT/classes" -name '*.class')
ls -la "$OUT/dex"

echo "== 5. classes.dex 를 APK 에 넣기"
python3 - "$OUT" <<'PY'
import sys, zipfile, os
out = sys.argv[1]
apk = os.path.join(out, 'base.apk')
with zipfile.ZipFile(apk, 'a', zipfile.ZIP_DEFLATED) as z:
    z.write(os.path.join(out, 'dex', 'classes.dex'), 'classes.dex')
with zipfile.ZipFile(apk) as z:
    print('entries:', z.namelist())
PY

echo "== 6. zipalign"
"$BUILD_TOOLS/zipalign" -f -p 4 "$OUT/base.apk" "$OUT/aligned.apk"

echo "== 7. 서명 (v1+v2+v3)"
if [ ! -f "$KEYSTORE" ]; then
  mkdir -p "$(dirname "$KEYSTORE")"
  keytool -genkeypair -v -keystore "$KEYSTORE" -alias "$KS_ALIAS" \
    -keyalg RSA -keysize 2048 -validity 10000 -storetype PKCS12 \
    -storepass "$KS_PASS" -keypass "$KS_PASS" \
    -dname "CN=U-News, OU=Personal, O=Kimtaeyoun, C=KR" 2>&1 | tail -3
  echo "새 서명 키 생성: $KEYSTORE (다음 버전 덮어쓰기 설치에 같은 키가 필요합니다)"
fi

mkdir -p "$(dirname "$APK_OUT")"
"$BUILD_TOOLS/apksigner" sign \
  --ks "$KEYSTORE" --ks-key-alias "$KS_ALIAS" \
  --ks-pass "pass:$KS_PASS" --key-pass "pass:$KS_PASS" \
  --v1-signing-enabled true --v2-signing-enabled true --v3-signing-enabled true \
  --min-sdk-version 26 \
  --out "$APK_OUT" "$OUT/aligned.apk"

echo "== 8. 서명 검증"
"$BUILD_TOOLS/apksigner" verify --verbose --print-certs "$APK_OUT"
ls -l "$APK_OUT"
sha256sum "$APK_OUT"
"$BUILD_TOOLS/aapt2" dump badging "$APK_OUT" | head -6
