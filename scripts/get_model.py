"""Downloads the meaning model for the ATS check: minishlab/potion-base-8M (MIT licence, about 30 MB).

    python scripts/get_model.py [folder]          # default: models/potion-base-8M

Then set OFFERSEAL_EMBED_MODEL to that folder. The Docker image runs this at build time. The revision is pinned,
so every build gets the same model. Needs `pip install offerseal[ai]` (model2vec brings huggingface_hub).
"""

from __future__ import annotations

import sys

REPO = "minishlab/potion-base-8M"
REVISION = "bf8b056651a2c21b8d2565580b8569da283cab23"  # read on 11 Dec 2026; the model card says MIT
FILES = ["config.json", "model.safetensors", "tokenizer.json", "modules.json", "README.md"]


def main(folder: str = "models/potion-base-8M") -> None:
    from huggingface_hub import snapshot_download

    path = snapshot_download(REPO, revision=REVISION, local_dir=folder, allow_patterns=FILES)
    from model2vec import StaticModel

    StaticModel.from_pretrained(path).encode(["check that it loads"])
    print(f"The model is in {path}. Set OFFERSEAL_EMBED_MODEL={path}")


if __name__ == "__main__":
    main(*sys.argv[1:2])
