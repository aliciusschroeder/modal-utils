import modal

from ...common.image_helpers import use_cf_tunnel
from ..registry import image_registry
from ..types import ImageItem

llama_factory_image = (
    modal.Image.from_registry(
        "hiyouga/pytorch:th2.6.0-cu124-flashattn2.7.4-cxx11abi0-devel"
    )
    .entrypoint([])
    .shell(["/bin/bash", "-c"])
    .uv_pip_install(
        "uv",
        "packaging",
        "wheel",
        "setuptools",
        "editables",
        "hatchling>=1.18.0",
    )
    .run_commands(
        "git clone --depth 1 https://github.com/hiyouga/LlamaFactory.git /app",
    )
    .workdir("/app")
    .run_commands("uv pip install --system --no-cache-dir --no-build-isolation -e .")
    .run_commands(
        "uv pip install --system --no-cache-dir --no-build-isolation -r requirements/metrics.txt -r requirements/deepspeed.txt"
    )
)

image_registry(
    "llama-factory",
    ImageItem(
        name="llama-factory",
        image=use_cf_tunnel(llama_factory_image),
    ),
)
