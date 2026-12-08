#!/bin/sh
# Compila um ffmpeg mínimo para o download de vídeos do Pingo Desk: só junta
# (remux) vídeo e áudio já prontos, sem converter nada. Resultado: poucos MB.
#
# Uso (Git Bash):  sh installer/build_ffmpeg.sh FONTE_FFMPEG ZIG_EXE SAIDA_EXE
# O installer/build.py chama este script quando installer/ffmpeg.exe não existe.
set -eu
SRC=$1
ZIG=$2
OUT=$3
WORK=$(dirname "$SRC")/ffmpeg-build
mkdir -p "$WORK/bin"

# Wrappers sem espaços no caminho (o configure do FFmpeg não lida com espaços).
# O linker do zig não aceita --pic-executable (o configure pede no mingw): remove.
cat > "$WORK/bin/zcc" <<EOF
#!/bin/sh
for arg do
  shift
  case "\$arg" in -Wl,*--pic-executable*) arg=\$(printf %s "\$arg" | sed 's/,--pic-executable//');; esac
  set -- "\$@" "\$arg"
done
exec "$ZIG" cc -target x86_64-windows-gnu "\$@"
EOF
cat > "$WORK/bin/zar" <<EOF
#!/bin/sh
exec "$ZIG" ar "\$@"
EOF
cat > "$WORK/bin/zranlib" <<EOF
#!/bin/sh
exec "$ZIG" ranlib "\$@"
EOF
chmod +x "$WORK/bin/"*
export PATH="$WORK/bin:$PATH"
export TMPDIR=/tmp TMP=/tmp TEMP=/tmp

cd "$WORK"
# Aquece o cache do zig (libc) antes do configure: na primeira vez ele compila a
# libc e testes de link concorrentes podem falhar e esconder funções do sistema.
printf 'int main(void){return 0;}' > warm.c && zcc -o warm.exe warm.c && rm -f warm.c warm.exe
"$SRC/configure" \
  --prefix="$WORK/out" \
  --target-os=mingw32 --arch=x86_64 --enable-cross-compile \
  --cc=zcc --ld=zcc --host-cc=zcc --host-ld=zcc --ar=zar --ranlib=zranlib --nm=true --strip=true \
  --pkg-config=false \
  --disable-everything --disable-autodetect --disable-network --disable-doc \
  --disable-debug --disable-ffplay --disable-ffprobe --disable-avdevice \
  --disable-swscale --disable-asm --disable-pthreads \
  --enable-small --enable-static --disable-shared \
  --enable-protocol=file,pipe \
  --enable-demuxer=mov,matroska,aac,mp3,ogg,flv,mpegts,wav \
  --enable-muxer=mp4,mov,ipod,matroska,webm,mp3,adts,ogg,opus,null \
  --enable-parser=h264,hevc,aac,aac_latm,mpegaudio,vp8,vp9,av1,opus,vorbis \
  --enable-bsf=aac_adtstoasc,h264_mp4toannexb,hevc_mp4toannexb,extract_extradata,vp9_superframe \
  --enable-filter=null,anull,aresample,format,aformat \
  --extra-cflags="-Os" --extra-ldflags="-s"
# O zig às vezes falha de forma passageira (antivírus segurando arquivos): continua de onde parou.
make -j4 || make -j2 || make -j1
cp ffmpeg_g.exe "$OUT"  # já sem símbolos (-s); o "strip" do configure é um no-op
echo "ffmpeg mínimo: $OUT"
