#!/usr/bin/env bash
# Build Nesbesss/rhyolite (Basalt fork, Qwen4-35B-A3B) with NO root and NO system CUDA toolkit.
#
#   ./build-rhyolite.sh            clone (if needed) + configure + build
#   ./build-rhyolite.sh --clean    wipe build/ first
#
# The trick: the CUDA 13 toolkit comes from pip wheels into a venv, so nvcc, headers,
# cublas and nvvm all live under site-packages. Two fixes are needed after install:
#   1. the wheels ship libcudart.so.13 with no plain .so symlink -> CMake's FindCUDAToolkit
#      fails with "Unable to find cudart library"; we create the symlinks.
#   2. pass -DCUDAToolkit_ROOT / -DCMAKE_CUDA_COMPILER explicitly.
set -euo pipefail

SRC="${RHYOLITE_SRC:-$HOME/rhyolite-src}"
VENV="${CUDA_VENV:-$HOME/rhyolite-toolchain}"
CU13="$VENV/lib/python3.12/site-packages/nvidia/cu13"
ARCH="${CUDA_ARCH:-120}"
JOBS="${JOBS:-10}"

command -v uv >/dev/null || { echo "uv not found (install uv first)"; exit 1; }

if [ ! -d "$SRC" ]; then
  git clone --depth 1 https://github.com/Nesbesss/rhyolite "$SRC"
fi

[ -d "$VENV" ] || uv venv --python 3.12 "$VENV"
uv pip install --python "$VENV/bin/python" \
  nvidia-cuda-nvcc nvidia-cuda-runtime nvidia-cuda-cccl nvidia-cuda-crt nvidia-cuda-nvrtc \
  nvidia-cublas nvidia-nvvm cmake ninja >/dev/null

# (1) the missing unversioned symlinks
for f in libcudart libcublas libcublasLt libnvrtc; do
  [ -e "$CU13/lib/$f.so" ] || ln -sf "$CU13/lib/$f.so.13" "$CU13/lib/$f.so"
done

cd "$SRC"
[ "${1:-}" = "--clean" ] && rm -rf build

PATH="$CU13/bin:$VENV/bin:$PATH" \
CUDA_HOME="$CU13" \
cmake -S . -B build -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_CUDA_ARCHITECTURES="$ARCH" \
  -DBASALT_MODELS=qwen4exp \
  -DCMAKE_CUDA_COMPILER="$CU13/bin/nvcc" \
  -DCUDAToolkit_ROOT="$CU13" \
  -DCMAKE_CXX_FLAGS="-mtune=native"

PATH="$VENV/bin:$PATH" cmake --build build --target basalt -j "$JOBS"
echo "built: $SRC/bin/basalt  ($(du -h "$SRC/bin/basalt" | cut -f1))"
echo "run it with ./start-rhyolite.sh"
