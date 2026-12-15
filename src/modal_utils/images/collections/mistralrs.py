from ..registry import image_registry
from ..types import ImageItem


image_registry(
    "mistralrs-base",
    ImageItem(
        name="mistralrs-base",
        depends_on="cu129-devel",
        image_fn=lambda: (
            image_registry.get("cu129-devel")()
            .uv_pip_install("mistralrs-cuda")
            .uv_pip_install("mistralrs-cuda")
            .run_commands(
                "curl https://sh.rustup.rs -sSf | bash -s -- -y",
            )
            .run_commands(". $HOME/.cargo/env && cargo install sccache")
            .run_commands(
                "git clone https://github.com/EricLBuehler/mistral.rs.git /mistralrssrc"
            )
            .env(
                {
                    "RUSTC_WRAPPER": "sccache",
                    "CARGO_TARGET_DIR": "/mistralrssrc/target",
                    "RUSTFLAGS": "-C target-cpu=x86-64-v3",
                }
            )
            .dockerfile_commands("ENV PATH=/root/.cargo/bin:$PATH")
            .run_commands("rustup update nightly && rustup default nightly")
            .workdir("/mistralrssrc")
            .run_commands("cargo fetch")
            .run_commands(
                "cargo install --path mistralrs-cli", env={"CUDA_COMPUTE_CAP": "80"}
            )
        ),
    ),
)

# image_registry.register(
#     "mistralrs-turing",
#     ImageItem(
#         name="mistralrs-turing",
#         image_fn=lambda: base_image().run_commands(
#             'cargo install --path mistralrs-cli --features "cuda cudnn"',
#             env={"CUDA_COMPUTE_CAP": "75"},
#         ),
#         depends_on="mistralrs-base",
#     )
# )

image_registry(
    "mistralrs-lovelace",
    ImageItem(
        name="mistralrs-lovelace",
        depends_on="mistralrs-base",
        image_fn=lambda: image_registry.get("mistralrs-base")().run_commands(
            'cargo install --path mistralrs-cli --features "cuda cudnn flash-attn"',
            env={"CUDA_COMPUTE_CAP": "89"},
        ),
    ),
)

# mistralrs_coll.add_item(
#     ImageItem(
#         name="mistralrs-hopper",
#         image_fn=lambda: base_image().run_commands(
#             'cargo install --path mistralrs-cli --features "cuda cudnn flash-attn flash-attn-v3"',
#             env={"CUDA_COMPUTE_CAP": "90"},
#         ),
#         depends_on="mistralrs-base",
#     )
# )
