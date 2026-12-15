import modal

from ..registry import image_registry
from ..setups import install_multiple
from ..types import ImageItem

image_registry(
    "slim-py313",
    ImageItem(
        name="slim-py313",
        image=install_multiple(
            modal.Image.debian_slim(python_version="3.13"),
            uv_default_python="3.13",
        ),
    ),
)

image_registry(
    "pytorch280-cu128-devel",
    ImageItem(
        name="pytorch280-cu128-devel",
        image=install_multiple(
            modal.Image.from_registry("pytorch/pytorch:2.8.0-cuda12.8-cudnn9-devel"),
            # Python 3.11.13 baked in via /opt/conda/bin/python
        ),
    ),
)

image_registry(
    "pytorch2100-cu130-runtime",
    ImageItem(
        name="pytorch2100-cu130-runtime",
        image=install_multiple(
            modal.Image.from_registry("pytorch/pytorch:2.10.0-cuda13.0-cudnn9-runtime"),
            # Python 3.11.13 baked in via /opt/conda/bin/python
        ),
    ),
)

image_registry(
    "cu121-runtime",
    ImageItem(
        name="cu121-runtime",
        image=install_multiple(
            modal.Image.from_registry("nvidia/cuda:12.1.0-runtime-ubuntu22.04"),
            uv_default_python="3.11",
        ),
    ),
)

image_registry(
    "cu128-runtime",
    ImageItem(
        name="cu128-runtime",
        image=install_multiple(
            modal.Image.from_registry("nvidia/cuda:12.8.1-cudnn-runtime-ubuntu22.04"),
            uv_default_python="3.11",
        ),
    ),
)

image_registry(
    "cu129-devel",
    ImageItem(
        name="cu129-devel",
        image=install_multiple(
            modal.Image.from_registry("nvidia/cuda:12.9.1-cudnn-devel-ubuntu24.04"),
            uv_default_python="3.12",
        ),
    ),
)

image_registry(
    "cu130-devel",
    ImageItem(
        name="cu130-devel",
        image=install_multiple(
            modal.Image.from_registry("nvidia/cuda:13.0.2-cudnn-devel-ubuntu24.04"),
            uv_default_python="3.12",
        ),
    ),
)
