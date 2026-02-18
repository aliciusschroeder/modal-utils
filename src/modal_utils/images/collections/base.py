import modal

from ..registry import image_registry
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
            # modal.Image.from_registry("nvidia/cuda:12.9.1-cudnn-devel-ubuntu24.04")
            image_registry.get("raw-nvidia-cu129-devel")()
            .apt_install(
                "git",
                "curl",
                "build-essential",
                "gcc",
                "g++",
                "clang",
                "cmake",
                "ninja-build",
                "pkg-config",
                "ccache",
            )
            .apt_install(
                "libglib2.0-0",
                "libcurl4-openssl-dev",
                "libzmq3-dev",
                "libmimalloc2.0",
                "libopenmpi-dev",
                "libgomp1",
                "libssl-dev",
                "libgl1",
                "libsm6",
                "libxext6",
                "libxrender-dev",
                "libgl1",
                "libglx-mesa0",
            )
            .run_commands(
                "curl -LsSf https://astral.sh/uv/install.sh | sh",
                "/root/.local/bin/uv python install 3.12 --default",
            )
            .dockerfile_commands("ENV PATH=/root/.local/bin:$PATH")
            .uv_pip_install("hf")
        ),
    ),
)
