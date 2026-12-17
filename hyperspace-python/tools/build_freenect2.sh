#!/usr/bin/env bash
# Builds libfreenect2 (the Xbox One Kinect's driver) and hs_freenect2 (the C
# ABI hyperspace/kinect2.py loads) into vendor/freenect2-shim/out/:
#   out/lib/libfreenect2.*  out/lib/libhs_freenect2.*  out/bin/Protonect
#
#   tools/build_freenect2.sh                 every pipeline this machine can build
#   tools/build_freenect2.sh --no-opencl     without the OpenCL pipeline
#   tools/build_freenect2.sh --no-opengl     without the OpenGL pipeline (and Protonect's viewer)
#   tools/build_freenect2.sh --clean         the build folders removed first
#
# On a Mac it installs what it needs with Homebrew (libusb, jpeg-turbo, glfw,
# cmake, pkg-config). Elsewhere those come from the system's packages
# (libusb-1.0-0-dev, libturbojpeg0-dev, libglfw3-dev, cmake). Run from
# anywhere; it works in hyperspace-python/.
set -euo pipefail

REV=fd64c5d9b214df6f6a55b4419357e51083f15d93     # libfreenect2's master: undistortDepth and the colour settings are after 0.2.0
HERE="$(cd "$(dirname "$0")/.." && pwd)"
SHIM="$HERE/vendor/freenect2-shim"
WORK="$SHIM/build"
OUT="$SHIM/out"
OPENCL=ON
OPENGL=ON

for arg in "$@"; do
  case "$arg" in
    --no-opencl) OPENCL=OFF ;;
    --no-opengl) OPENGL=OFF ;;
    --clean) rm -rf "$WORK" "$OUT" ;;
    *) echo "unknown option $arg" >&2; exit 2 ;;
  esac
done

if [[ "$(uname)" == "Darwin" ]]; then
  command -v brew >/dev/null || { echo "Homebrew is needed: https://brew.sh" >&2; exit 1; }
  for pkg in libusb jpeg-turbo glfw cmake pkg-config; do
    brew list --versions "$pkg" >/dev/null || brew install "$pkg"
  done
  export TurboJPEG_ROOT="$(brew --prefix jpeg-turbo)"
  PREFIXES="$(brew --prefix libusb);$(brew --prefix jpeg-turbo);$(brew --prefix glfw)"
  JOBS="$(sysctl -n hw.ncpu)"
else
  PREFIXES=""
  JOBS="$(nproc)"
fi

mkdir -p "$WORK"
SRC="$WORK/libfreenect2"
if [[ ! -d "$SRC/.git" ]]; then
  git init -q "$SRC"
  git -C "$SRC" remote add origin https://github.com/OpenKinect/libfreenect2.git
fi
if [[ "$(git -C "$SRC" rev-parse -q --verify HEAD 2>/dev/null || true)" != "$REV" ]]; then
  git -C "$SRC" fetch -q --depth 1 origin "$REV"
  git -C "$SRC" checkout -q --detach FETCH_HEAD
fi
# our patches to libfreenect2, each applied once onto the pinned commit
for patch in "$SHIM"/*.patch; do
  [[ -e "$patch" ]] || continue
  if git -C "$SRC" apply --check "$patch" 2>/dev/null; then
    git -C "$SRC" apply "$patch"
  elif ! git -C "$SRC" apply --reverse --check "$patch" 2>/dev/null; then
    echo "$(basename "$patch") applies neither way to libfreenect2 $REV" >&2
    exit 1
  fi
done

# CMAKE_POLICY_VERSION_MINIMUM: libfreenect2 asks for CMake 2.8, which CMake 4 refuses without it
cmake -S "$SRC" -B "$WORK/lf2" \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$OUT" \
  -DCMAKE_PREFIX_PATH="$PREFIXES" \
  -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
  -DENABLE_CXX11=ON \
  -DENABLE_OPENCL="$OPENCL" -DENABLE_OPENGL="$OPENGL" \
  -DENABLE_CUDA=OFF -DENABLE_VAAPI=OFF -DENABLE_TEGRAJPEG=OFF \
  -DBUILD_OPENNI2_DRIVER=OFF -DBUILD_EXAMPLES=ON
cmake --build "$WORK/lf2" -j "$JOBS"
cmake --install "$WORK/lf2"
mkdir -p "$OUT/bin"
if [[ -x "$WORK/lf2/bin/Protonect" ]]; then
  cp "$WORK/lf2/bin/Protonect" "$OUT/bin/"
fi

cmake -S "$SHIM" -B "$WORK/shim" \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$OUT" \
  -DCMAKE_PREFIX_PATH="$OUT;$PREFIXES" \
  -DCMAKE_POLICY_VERSION_MINIMUM=3.5
cmake --build "$WORK/shim" -j "$JOBS"
cmake --install "$WORK/shim"

echo
echo "built into $OUT"
ls "$OUT/lib" | grep -E 'freenect2|hs_freenect2' || true
