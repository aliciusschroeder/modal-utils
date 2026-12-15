from ..registry import image_registry
from ..types import ImageItem

image_registry(
    "vllm-16",
    ImageItem(
        name="vllm-16",
        depends_on="cu130-devel",
        image_fn=lambda: (
            image_registry.get("cu130-devel")()
            .env({"UV_TORCH_BACKEND": "cu130"})
            .uv_pip_install(
                "https://github.com/vllm-project/vllm/releases/download/v0.16.0/vllm-0.16.0+cu130-cp38-abi3-manylinux_2_35_x86_64.whl",
                extra_index_url="https://download.pytorch.org/whl/cu130",
                extra_options=("--index-strategy unsafe-best-match"),
            )
        ),
    ),
)

image_registry(
    "vllm-16.1rc1",
    ImageItem(
        name="vllm-16.1rc1",
        depends_on="vllm-16",
        image_fn=lambda: (
            image_registry.get("vllm-16")()
            .uv_pip_install(
                "vllm",
                extra_options=("--upgrade --force-reinstall --no-deps"),
                index_url="https://wheels.vllm.ai/3827c8c55aaa6622fd96b0c846a38b94444ebb80/cu130",
            )
            .uv_pip_install(
                "vllm",
                extra_index_url="https://wheels.vllm.ai/3827c8c55aaa6622fd96b0c846a38b94444ebb80/cu130",
            )
        ),
    ),
)
