import modal

from ..registry import image_registry
from ..setups import install_multiple
from ..types import ImageItem

image_registry(
    "raw-nvidia-cu129-devel",
    ImageItem(
        name="raw-nvidia-cu129-devel",
        image=modal.Image.from_registry("nvidia/cuda:12.9.1-cudnn-devel-ubuntu24.04"),
    ),
)

image_registry(
    "cu129-base",
    ImageItem(
        name="cu129-base",
        depends_on="raw-nvidia-cu129-devel",
        image_fn=lambda: (
            install_multiple(
                image_registry.get("raw-nvidia-cu129-devel")(),
                uv_default_python="3.12",
            ).uv_pip_install("hf")
        ),
    ),
)
