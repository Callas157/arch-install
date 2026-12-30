#!/usr/bin/env bash
# Monta o aplicativo Callas OS para Android, sem Gradle.
#   ANDROID_SDK=/caminho CHAVE=/caminho/callas-os.jks SENHA=/caminho/senha.txt ./construir.sh
# Precisa de Java 17 ou mais novo, curl, unzip, zip e do SDK do Android com
# platforms/android-36 e build-tools/36.1.0. A chave de assinatura NÃO fica no
# repositório: com outra chave, o Android não instala por cima do que já existe.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=${TRABALHO:-$here/.montagem}
tools=$ANDROID_SDK/build-tools/36.1.0
android=$ANDROID_SDK/platforms/android-36/android.jar
out=${1:-$here/../callas-os.apk}
central=https://repo1.maven.org/maven2
mkdir -p "$work/lib"
get() { # nome, endereço, sha256
    [[ -f $work/lib/$1 ]] || curl -fsSL --retry 3 -o "$work/lib/$1" "$central/$2"
    printf '%s  %s\n' "$3" "$work/lib/$1" | sha256sum -c --quiet
}
get iroh.jar computer/iroh/iroh/2.0.0/iroh-2.0.0.jar \
    6708f3654aec694b5caee0291915b144e94f6a34c4d347f1928f9d616d7ddc8e
get iroh-android.aar computer/iroh/iroh-android/2.0.0/iroh-android-2.0.0.aar \
    e0d3c4b550eafa95e41f88e2d64787c0c4f59b20184e380b662d3e10974d6b28
get jna.aar net/java/dev/jna/jna/5.17.0/jna-5.17.0.aar \
    4dbeffffa665d97ad5aa7eee297531d3c841a86716ab7f774fd6956422b3cf38
get coroutines.jar org/jetbrains/kotlinx/kotlinx-coroutines-core-jvm/1.9.0/kotlinx-coroutines-core-jvm-1.9.0.jar \
    ad89c2892235e670f222d819cb3d81188143cb19a05b59df9889ae4269f5c70a
get coroutines-android.jar org/jetbrains/kotlinx/kotlinx-coroutines-android/1.9.0/kotlinx-coroutines-android-1.9.0.jar \
    bd783acd2f9738845d58380f46f45b5cde95d0cb03027d56725338b26bfc4d72
get stdlib.jar org/jetbrains/kotlin/kotlin-stdlib/2.2.21/kotlin-stdlib-2.2.21.jar \
    6558a3d233da56a20934b32159f9db5f86ed5816ef098f78a2c223dc6abb79dd
get zxing.jar com/google/zxing/core/3.5.3/core-3.5.3.jar \
    8d8064c1636fdaef7189dd9055c7d59950a8940a12f2293956446ec3c109fd82
get k-compiler.jar org/jetbrains/kotlin/kotlin-compiler-embeddable/2.2.21/kotlin-compiler-embeddable-2.2.21.jar \
    9588fa696ac5507af764fd5660df6894185e12704ec1bc3f5cb772af4987f295
get k-script.jar org/jetbrains/kotlin/kotlin-script-runtime/2.2.21/kotlin-script-runtime-2.2.21.jar \
    2b1519b427b514d1536c1b425674b03fe914af637924028e9959c6625442df51
get k-reflect.jar org/jetbrains/kotlin/kotlin-reflect/1.6.10/kotlin-reflect-1.6.10.jar \
    3277ac102ae17aad10a55abec75ff5696c8d109790396434b496e75087854203
get k-daemon.jar org/jetbrains/kotlin/kotlin-daemon-embeddable/2.2.21/kotlin-daemon-embeddable-2.2.21.jar \
    91c0673c22e44b054ae0314d323860ebe1f3aff3f0ebc74fff82c4733dde09be
get k-trove.jar org/jetbrains/intellij/deps/trove4j/1.0.20200330/trove4j-1.0.20200330.jar \
    c5fd725bffab51846bf3c77db1383c60aaaebfe1b7fe2f00d23fe1b7df0a439d
get k-annotations.jar org/jetbrains/annotations/13.0/annotations-13.0.jar \
    ace2a10dc8e2d5fd34925ecac03e4988b2c0f851650c94b8cef49ba1bd111478
rm -rf "${work:?}/make"; mkdir -p "$work/make/pack/lib" "$work/make/dex"
cd "$work/make"
for pair in iroh-android:iroh jna:jna; do
    mkdir "${pair%%:*}"; unzip -q "$work/lib/${pair%%:*}.aar" -d "${pair%%:*}"
    for abi in arm64-v8a armeabi-v7a; do mkdir -p "pack/lib/$abi"; cp "${pair%%:*}/jni/$abi/"*.so "pack/lib/$abi/"; done
done
# Só as classes: o pacote também traz a biblioteca para Windows, Mac e Linux.
mkdir iroh; unzip -q "$work/lib/iroh.jar" 'computer/*' 'META-INF/*' -d iroh; (cd iroh; zip -qr ../iroh.jar .)
libs=$PWD/iroh.jar:$PWD/iroh-android/classes.jar:$PWD/jna/classes.jar:$work/lib/coroutines.jar:$work/lib/coroutines-android.jar:$work/lib/stdlib.jar:$work/lib/zxing.jar

"$tools/aapt2" compile --dir "$here/res" -o res.zip
"$tools/aapt2" link -o base.apk -I "$android" --manifest "$here/AndroidManifest.xml" --java gen res.zip
mkdir classes
javac -nowarn -source 17 -target 17 -classpath "$android" -d classes $(find gen -name '*.java') 2>/dev/null
java -cp "$(printf '%s:' "$work"/lib/k-*.jar)$work/lib/coroutines.jar:$work/lib/stdlib.jar" org.jetbrains.kotlin.cli.jvm.K2JVMCompiler \
    -no-stdlib -no-reflect -jvm-target 17 -classpath "$android:$libs:classes" -d classes "$here"/src/*.kt
(cd classes; zip -qr ../app.jar .)
printf -- '-keep class io.github.callas157.remoto.* extends android.app.** { <init>(); }\n' > app.pro
java -cp "$tools/lib/d8.jar" com.android.tools.r8.R8 --release --min-api 26 --lib "$android" \
    --pg-conf "$here/regras.pro" --pg-conf app.pro --output dex app.jar ${libs//:/ }
cp base.apk full.apk
(cd dex; zip -q ../full.apk classes*.dex)
cp full.apk full64.apk
(cd pack; zip -qr9 ../full.apk lib; zip -qr9 ../full64.apk lib/arm64-v8a)
finish() { # pronto, assinado
    "$tools/zipalign" -P 16 -f 4 "$1" aligned.apk
    "$tools/apksigner" sign --ks "$CHAVE" --ks-pass "file:$SENHA" --ks-key-alias callas-os --v1-signing-enabled false --v4-signing-enabled false --out "$2" aligned.apk
    "$tools/apksigner" verify --min-sdk-version 26 "$2"
    ls -l "$2"
}
finish full.apk "$out"
finish full64.apk "${out%.apk}-64.apk"  # só para a atualização de celulares de 64 bits; o outro serve em todos
# O aplicativo instalado lê esta ficha para saber que há versão nova.
python3 -I - "$out" "$here" <<'FICHA'
import hashlib, json, pathlib, re, sys
apk, here = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
manifest, data = (here / 'AndroidManifest.xml').read_text(), apk.read_bytes()
small = apk.with_name(apk.stem + '-64.apk').read_bytes()
apk.with_name('versao.json').write_text(json.dumps({
    'versao': int(re.search(r'versionCode="(\d+)"', manifest)[1]), 'nome': re.search(r'versionName="([^"]+)"', manifest)[1],
    'novidades': (here / 'novidades.txt').read_text().strip(), 'sha256': hashlib.sha256(data).hexdigest(), 'tamanho': len(data),
    'arm64': {'sha256': hashlib.sha256(small).hexdigest(), 'tamanho': len(small)}},
    ensure_ascii=False, indent=1) + '\n')
FICHA
