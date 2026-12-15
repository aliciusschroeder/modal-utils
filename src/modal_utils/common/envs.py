from typing import overload

from .volumes import Volumes


class CommonEnvs:
    def __init__(
        self,
        *,
        use_debian_noninteractive_frontend: bool = True,
        add_default_hf_home: bool = True,
    ):
        self._env: dict[str, str | None] = {}
        if use_debian_noninteractive_frontend:
            self._env["DEBIAN_FRONTEND"] = "noninteractive"
        if add_default_hf_home:
            self.use_hf_home()

    @overload
    def add(self, *, env: dict[str, str | None]) -> "CommonEnvs": ...

    @overload
    def add(self, *, key: str, value: str | None) -> "CommonEnvs": ...

    def add(
        self,
        env: dict[str, str | None] | None = None,
        key: str | None = None,
        value: str | None = None,
    ) -> "CommonEnvs":
        if env is not None:
            self._env.update(env)
        elif key is not None:
            self._env[key] = value
        else:
            raise ValueError("Either env or key + value must be provided.")
        return self

    def build(self) -> dict[str, str | None]:
        return self._env.copy()

    def build_without_none(self) -> dict[str, str]:
        return {k: v for k, v in self._env.items() if v is not None}

    @property
    def env(self) -> dict[str, str | None]:
        return self._env.copy()

    def use_torch_cache(self, cache_dir: str = "/cache") -> "CommonEnvs":
        self._env.update(
            {
                "TORCHINDUCTOR_CACHE_DIR": f"{cache_dir}/torch_inductor",
                "TRITON_CACHE_DIR": f"{cache_dir}/triton",
                "CUDA_CACHE_PATH": f"{cache_dir}/cuda",
                "TORCHINDUCTOR_FX_GRAPH_CACHE": "1",
                "CUDA_CACHE_MAXSIZE": "4294967296",
            }
        )
        return self

    def use_hf_home(self, hf_home_path: str | None = None) -> "CommonEnvs":
        self._env.update(
            {"HF_HOME": hf_home_path or Volumes.HUGGINGFACE_CACHE.value.mount_path}
        )
        return self

    def use_constraints(
        self, constraint_path: str, for_pip: bool = True, for_uv: bool = True
    ) -> "CommonEnvs":
        if for_pip:
            self._env["PIP_CONSTRAINT"] = constraint_path
        if for_uv:
            self._env["UV_CONSTRAINT"] = constraint_path
        return self

    def use_cuda_config(self, cuda_major: int, cuda_minor: int) -> "CommonEnvs":
        self._env.update(
            {
                "CUDA_HOME": "/usr/local/cuda",
                "LD_LIBRARY_PATH": f"/usr/local/cuda-{cuda_major}.{cuda_minor}/lib64:/usr/lib/x86_64-linux-gnu:/usr/local/cuda/lib64",
            }
        )
        return self

    def use_uv_config(
        self,
        *,
        uv_cache_dir: str | None = None,
        torch_backend_major: int | None = None,
        torch_backend_minor: int | None = None,
        uv_system_python: bool | None = None,
    ) -> "CommonEnvs":
        if uv_cache_dir is not None:
            self._env["UV_CACHE_DIR"] = uv_cache_dir
        if torch_backend_major is not None and torch_backend_minor is not None:
            self._env["UV_TORCH_BACKEND"] = (
                f"cu{torch_backend_major}{torch_backend_minor}"
            )
        if uv_system_python is not None:
            self._env["UV_SYSTEM_PYTHON"] = "true" if uv_system_python else "false"
        return self
