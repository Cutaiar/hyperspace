"""The Transfer effect's network weights: 3.7 GB, downloaded once from where their
authors publish them, each file at a fixed revision and checked against its hash.

They are Stable Diffusion 1.5 (its network, text encoder and tokenizer), the one-step
weights merged into it (Hyper-SD), a ControlNet that follows brightness and a small
picture coder (TAESD). `fetch` keeps them in ``transfer/`` in the weights folder; a
download that stopped goes on from where it was."""

from __future__ import annotations

import hashlib
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

HOST = "https://huggingface.co"
CONFIG = "config.json"
LORA = "Hyper-SD15-1step-lora.safetensors"
CHUNK = 1 << 20


class File(NamedTuple):
    part: str       # the folder it is kept in
    repo: str
    revision: str
    path: str
    size: int
    sha256: str


_SD = ("stable-diffusion-v1-5/stable-diffusion-v1-5", "451f4fe16113bff5a5d2269ed5ad43b0592e9a14")
_HYPER = ("ByteDance/Hyper-SD", "bc08d970a87c74c71209491d64e3525845698863")
_TAESD = ("madebyollin/taesd", "614f76814bbe30edbe2e627ace1c2234c81a2c0e")
_CONTROL = ("monster-labs/control_v1p_sd15_qrcode_monster", "560fb7b15d0badb409f8cd578a2bfe63bd4b8046")
FILES = (
    File("tokenizer", *_SD, "tokenizer/tokenizer_config.json", 806,
         "00439066fcba73de57644cf41e4e3b9f2dbb09d7f3fc2005898ba52399045882"),
    File("tokenizer", *_SD, "tokenizer/special_tokens_map.json", 472,
         "c4864a9376a8401918425bed71fc14fc0e81f9b59ec45c1cf96cccb2df508eac"),
    File("tokenizer", *_SD, "tokenizer/merges.txt", 524619,
         "9fd691f7c8039210e0fced15865466c65820d09b63988b0174bfe25de299051a"),
    File("tokenizer", *_SD, "tokenizer/vocab.json", 1059962,
         "e089ad92ba36837a0d31433e555c8f45fe601ab5c221d4f607ded32d9f7a4349"),
    File("text", *_SD, "text_encoder/config.json", 617,
         "845df614cb9327ae7bbea027316246fae917827407da6df13572e41b5f93b4cc"),
    File("unet", *_SD, "unet/config.json", 743,
         "78f474de6bab3d893868f37be97b636ae65c0df3073ed3256ca458ff599b5f96"),
    File("coder", *_TAESD, "config.json", 597,
         "3ebefd1aa96ac474cc6430fe6ea81febccf7ee82461715691ee9315c884adeef"),
    File("control", *_CONTROL, "config.json", 955,
         "c6488d01fc339c83d777b6d71df4f5bc36c035b2c977f987e8a5c0a54c79b706"),
    File("coder", *_TAESD, "diffusion_pytorch_model.safetensors", 9793292,
         "db169d69145ec4ff064e49d99c95fa05d3eb04ee453de35824a6d0f325513549"),
    File("text", *_SD, "text_encoder/model.fp16.safetensors", 246144864,
         "77795e2023adcf39bc29a884661950380bd093cf0750a966d473d1718dc9ef4e"),
    File("lora", *_HYPER, LORA, 269127096,
         "a04fd9a535c1e56d38f7590ee72a13fd5ca0409853b4fff021e5a9482cf1ca3b"),
    File("control", *_CONTROL, "diffusion_pytorch_model.safetensors", 1445157120,
         "8c10457d104cf6adc318fee3a981d3a1a2e60796259e54420a0f933a68dbdeda"),
    File("unet", *_SD, "unet/diffusion_pytorch_model.fp16.safetensors", 1719125304,
         "c83908253f9a64d08c25fc90874c9c8aef9a329ce1ca5fb909d73b0c83d1ea21"),
)
BYTES = sum(f.size for f in FILES)


def have(folder: Path, files: tuple[File, ...] = FILES) -> bool:
    """Is every file there, whole."""
    return all(_at(folder, f).is_file() and _at(folder, f).stat().st_size == f.size for f in files)


def _at(folder: Path, f: File) -> Path:
    return Path(folder) / "transfer" / f.part / f.path.rpartition("/")[2]


def fetch(folder: Path, say: Callable[[str], None] = lambda _: None, *,
          files: tuple[File, ...] = FILES, host: str = HOST) -> dict[str, Path]:
    """Each part's folder, its files downloaded if they are not there; `say` is told how
    far it is."""
    total = sum(f.size for f in files)
    done = 0
    for f in files:
        to = _at(folder, f)
        if not (to.is_file() and to.stat().st_size == f.size):
            to.parent.mkdir(parents=True, exist_ok=True)
            _download(f, to, host, lambda n, done=done: say(
                f"downloading the network, once: {(done + n) / 1e9:.1f} of {total / 1e9:.1f} GB"))
        done += f.size
    return {f.part: _at(folder, f).parent for f in files}


def _download(f: File, to: Path, host: str, say: Callable[[int], None]) -> None:
    part = to.with_name(to.name + ".part")
    have = part.stat().st_size if part.is_file() else 0
    if have > f.size:
        have = 0
    if have < f.size:
        ask = urllib.request.Request(f"{host}/{f.repo}/resolve/{f.revision}/{f.path}",
                                     headers={"Range": f"bytes={have}-"} if have else {})
        try:
            with urllib.request.urlopen(ask, timeout=30) as got:
                if have and got.status != 206:      # it sends the whole file again
                    have = 0
                with part.open("ab" if have else "wb") as out:
                    while chunk := got.read(CHUNK):
                        out.write(chunk)
                        have += len(chunk)
                        say(have)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise OSError(f"the network's download stopped ({getattr(e, 'reason', e)}): "
                          "it goes on from there when tried again") from e
    if have < f.size:
        raise OSError("the network's download stopped: it goes on from there when tried again")
    said = hashlib.sha256()
    with part.open("rb") as src:
        while chunk := src.read(CHUNK * 8):
            said.update(chunk)
    if said.hexdigest() != f.sha256:
        part.unlink()
        raise ValueError(f"{f.repo}'s {f.path} is not the file this was made with")
    part.replace(to)
