#!/usr/bin/env bash
# Install Kandinsky ImageSR 2.0 (Kandinsky Lab, MIT) as a local Diffusers bundle for the official ComfyUI pack,
# at a pinned revision, verifying every SHA-256: x1/x2/x4 image upscaling in one step (BF16 transformer and the
# FLUX.1-schnell VAE, Apache-2.0), about 8 GB, in <models>/kandinsky-imagesr/Kandinsky-ImageSR-2.0. Resumable.
set -euo pipefail

ROOT="${MEDIA_LAB_MODELS_DIR:-$HOME/models/media-lab}"

fetch() { # repo revision remote-path local-dir sha256
  local repo=$1 rev=$2 remote=$3 expected=$5
  local target="$ROOT/$4/$remote"
  mkdir -p "$(dirname "$target")"
  if printf '%s  %s\n' "$expected" "$target" | sha256sum --check --status &>/dev/null; then
    echo "[OK] $remote already verified"; return
  fi
  curl --fail --location --retry 8 --retry-all-errors --continue-at - \
    --output "$target" "https://huggingface.co/$repo/resolve/$rev/$remote"
  printf '%s  %s\n' "$expected" "$target" | sha256sum --check --status \
    || { echo "[FAIL] SHA-256 mismatch: $target" >&2; exit 1; }
  echo "[OK] $remote"
}

image() {
  local repo="kandinskylab/Kandinsky-ImageSR-2.0" rev="44f95143faaac940723baba66e82ad01e8f0cba7"
  local dir="kandinsky-imagesr/Kandinsky-ImageSR-2.0"
  fetch "$repo" "$rev" model_index.json "$dir" 30b0f0c5820935680b243b3b1e388cc57db06f2cfa2d41f091ebcb99b29bbab7
  fetch "$repo" "$rev" transformer/config.json "$dir" 6ea93df1a9e2279ca858862bbe1b03b1c3fa4568c1c26961022005b0b550bf9f
  fetch "$repo" "$rev" transformer/diffusion_pytorch_model.safetensors "$dir" \
    ec04f8d456b197bb0281d0ea7bb263f096d4ba3899233fa5c2ff8aceea8796af
  fetch "$repo" "$rev" vae/config.json "$dir" d37d708148a6d63f00080f2e9ab67904de8a52cb75b2601b1ca9dbd3674850a1
  fetch "$repo" "$rev" vae/diffusion_pytorch_model.safetensors "$dir" \
    f5b59a26851551b67ae1fe58d32e76486e1e812def4696a4bea97f16604d40a3
}

image
echo "Kandinsky ImageSR 2.0 ready in $ROOT"
