from dataclasses import dataclass
from enum import Enum
from typing import Literal

import modal
from typing_extensions import Self

CudaFormattings = Literal[
    "major.minor.patch", "major.minor", "major", "cu[major][minor]"
]


@dataclass(frozen=True)
class CudaVersionSetting:
    major: int
    minor: int
    patch: int

    def format(self, formatting: CudaFormattings) -> str:
        if formatting == "major.minor.patch":
            return f"{self.major}.{self.minor}.{self.patch}"
        elif formatting == "major.minor":
            return f"{self.major}.{self.minor}"
        elif formatting == "major":
            return f"{self.major}"
        elif formatting == "cu[major][minor]":
            return f"cu{self.major}{self.minor}"
        else:
            raise ValueError(f"Unsupported formatting: {formatting}")


class CudaVersion(Enum):
    CUDA_130 = CudaVersionSetting(13, 0, 2)
    CUDA_129 = CudaVersionSetting(12, 9, 1)
    CUDA_128 = CudaVersionSetting(12, 8, 1)
    CUDA_126 = CudaVersionSetting(12, 6, 3)


@dataclass(frozen=True)
class CudaImageConfig:
    cuda_version: CudaVersion
    python_version: str = "3.13"
    cudnn: bool = True
    devel: bool = True
    ubuntu_version: str = "22.04"

    def get_registry_tag(self) -> str:
        cuda_str = "nvidia/cuda:"
        cuda_str += self.cuda_version.value.format("major.minor.patch")
        if self.cudnn:
            cuda_str += "-cudnn"
        cuda_str += "-devel" if self.devel else "-runtime"
        cuda_str += f"-ubuntu{self.ubuntu_version}"
        return cuda_str


apt_packages = {
    "compilers": [  # Default: True # Default: True
        "build-essential",
        "gcc",
        "g++",
        "clang",
        "cmake",
        "ninja-build",
        "pkg-config",
        "ccache",
    ],
    "devlibs": [  # Default: True
        "libglib2.0-0",
        "libcurl4-openssl-dev",
        "libzmq3-dev",
        "libmimalloc2.0",
        "libopenmpi-dev",
        "libgomp1",
        "libssl-dev",
    ],
    "graphiclibs": [  # Default: True
        "libgl1",
        "libgl1-mesa-glx",
        "libsm6",
        "libxext6",
        "libxrender-dev",
    ],
    "sysutils": [  # Default: True
        "sudo",
        "locales",
        "locales-all",
        "unzip",
        "nano",
        "supervisor",
        "tini",
        "htop",
        "nvtop",
        "tmux",
        "vim",
    ],
    "netutils": [  # Default: True
        "curl",
        "wget",
        "rsync",
        "ssh",
        "ca-certificates",
        "gnupg",
        "net-tools",
        "openssh-server",
    ],
    "multimedia": [  # Default: True
        "ffmpeg"
    ],
    "git": [  # Default: True
        "git",
        "git-lfs",
    ],
}

py_pkgs = {
    "ai": [  # Default: False
        "einops",
        "timm",
        "transformers>=5.0.0",
        "tokenizers",
        "sentencepiece",
        "safetensors",
        "accelerate",
        "peft",
    ],
    "hf": [  # Default: True
        "huggingface_hub",
        "hf_transfer",
        "datasets",
    ],
    "scientific": [  # Default: True
        "numpy",
        "scipy",
        "scikit-learn",
        "pandas",
        "matplotlib",
    ],
    "multimedia": [  # Default: False
        "pillow",
        "kornia",
    ],
    "web": [  # Default: False
        "fastapi",
        "flask",
        "gradio>=6.0.0",
        "gunicorn",
        "python-multipart",
    ],
    "jupyter": [  # Default: False
        "jupyterlab",
        "ipywidgets",
    ],
    "config_serialization": [  # Default: True
        "pydantic",
        "pyyaml",
        "toml",
    ],
    "logging": [  # Default: False
        "tensorboard",
        "wandb",
        "lpips",
    ],
    "visualization": [  # Default: False
        "plotly",
        "networkx",
        "rich",
    ],
    "utils": [  # Default: True
        "tqdm",
        "python-dotenv",
        "typing_extensions",
        "psutil",
        "joblib",
        "dill",
        "iopath",
        "requests",
    ],
    "build_tools": [  # Default: True
        "packaging",
        "setuptools",
        "wheel",
        "hatchling",
        "editables",
        "jinja2",
    ],
}


@dataclass(frozen=True)
class GitDependency:
    repo_url: str
    branch: str | None = None
    commit_hash: str | None = None
    limit_depth: bool = True
    target_dir: str | None = None
    install_target: str = "."
    extra_options: str = ""

    def get_command(self) -> str:
        cmd = "git clone "
        if self.limit_depth:
            if self.commit_hash is not None:
                raise ValueError(
                    "Cannot use limit_depth=True when commit_hash is specified."
                )
            cmd += "--depth 1 "
        if self.branch is not None:
            cmd += f"-b {self.branch} "
        cmd += f"{self.repo_url} "
        if self.target_dir is not None:
            cmd += f"{self.target_dir} "
        if self.commit_hash is not None:
            dir_part = self.target_dir or self.repo_url.split("/")[-1].replace(
                ".git", ""
            )
            cmd += f"&& cd {dir_part} && git checkout {self.commit_hash} "
        dir_part = self.target_dir or self.repo_url.split("/")[-1].replace(".git", "")
        cmd += f"&& cd {dir_part} && uv pip install --system {self.extra_options} -e {self.install_target}"
        return cmd


class CommonImage:
    def __init__(
        self,
        *,
        # Base Config
        image_config: CudaImageConfig | None = None,
        image_tag: str | None = None,
        python_version: str | None = None,
        base_env: dict[str, str] | None = None,
        # Apt Packages
        apt_skip_all: bool = False,
        apt_compilers: bool = True,
        apt_devlibs: bool = True,
        apt_graphiclibs: bool = True,
        apt_sysutils: bool = True,
        apt_netutils: bool = True,
        apt_multimedia: bool = True,
        apt_git: bool = True,
        # Python Packages
        py_skip_all: bool = False,
        py_torch: bool | None = False,
        py_ai: bool = False,
        py_hf: bool = True,
        py_scientific: bool = True,
        py_multimedia: bool = False,
        py_web: bool = False,
        py_jupyter: bool = False,
        py_config_serialization: bool = True,
        py_logging: bool = False,
        py_visualization: bool = False,
        py_utils: bool = True,
        py_build_tools: bool = True,
    ) -> None:
        self.py_git_deps: list[GitDependency] = []
        if py_torch is not None:
            self.py_torch = py_torch
        else:
            self.py_torch = True if not py_skip_all else False

        # region --- Base Image ---
        if image_config is not None and image_tag is None:
            self.torch_image_config = image_config
            registry_tag = image_config.get_registry_tag()
            self._image = modal.Image.from_registry(
                registry_tag, add_python=python_version or image_config.python_version
            )
        elif image_tag is not None and image_config is None:
            if self.py_torch:
                print(
                    "Warning: Will install cpu version of torch when using custom image_tag."
                )
            if image_tag in ["base", "debian_slim", "slim"]:
                self._image = modal.Image.debian_slim(
                    python_version=python_version,
                )
            else:
                self._image = modal.Image.from_registry(
                    image_tag, add_python=python_version
                )
        else:
            raise ValueError(
                "Either image_config or image_tag must be provided, but not both."
            )
        # endregion

        if base_env is not None:
            self._image = self._image.env(base_env)

        # region --- Apt Packages ---
        self.apt_pkgs: list[str] = []
        if not apt_skip_all:
            if apt_compilers:
                self.apt_pkgs.extend(apt_packages["compilers"])
            if apt_devlibs:
                self.apt_pkgs.extend(apt_packages["devlibs"])
            if apt_graphiclibs:
                self.apt_pkgs.extend(apt_packages["graphiclibs"])
            if apt_sysutils:
                self.apt_pkgs.extend(apt_packages["sysutils"])
            if apt_netutils:
                self.apt_pkgs.extend(apt_packages["netutils"])
            if apt_multimedia:
                self.apt_pkgs.extend(apt_packages["multimedia"])
            if apt_git:
                self.apt_pkgs.extend(apt_packages["git"])
        # endregion

        # region --- Python Packages ---
        self.py_pkgs: list[str] = []
        if not py_skip_all:
            if py_ai:
                self.py_pkgs.extend(py_pkgs["ai"])
            if py_hf:
                self.py_pkgs.extend(py_pkgs["hf"])
            if py_scientific:
                self.py_pkgs.extend(py_pkgs["scientific"])
            if py_multimedia:
                self.py_pkgs.extend(py_pkgs["multimedia"])
            if py_web:
                self.py_pkgs.extend(py_pkgs["web"])
            if py_jupyter:
                self.py_pkgs.extend(py_pkgs["jupyter"])
            if py_config_serialization:
                self.py_pkgs.extend(py_pkgs["config_serialization"])
            if py_logging:
                self.py_pkgs.extend(py_pkgs["logging"])
            if py_visualization:
                self.py_pkgs.extend(py_pkgs["visualization"])
            if py_utils:
                self.py_pkgs.extend(py_pkgs["utils"])
            if py_build_tools:
                self.py_pkgs.extend(py_pkgs["build_tools"])
        # endregion

        self._install_apt_packages()
        self._install_torch()
        self._install_py_packages()

    def _install_apt_packages(self) -> Self:
        if self.apt_pkgs:
            self.apt_pkgs = list(set(self.apt_pkgs))
            self.apt_pkgs.sort()
            self._image = self._image.apt_install(
                *self.apt_pkgs, env={"DEBIAN_FRONTEND": "noninteractive"}
            )
            self.apt_pkgs = []
        return self

    def _install_py_packages(self) -> Self:
        if self.py_pkgs:
            self.py_pkgs = list(set(self.py_pkgs))
            self.py_pkgs.sort()
            self._image = self._image.uv_pip_install(*self.py_pkgs)
            self.py_pkgs = []
        return self

    def _install_torch(self) -> Self:
        if self.py_torch:
            if hasattr(self, "torch_image_config"):
                cuda_str = self.torch_image_config.cuda_version.value.format(
                    "cu[major][minor]"
                )
                torch_index = f"https://download.pytorch.org/whl/{cuda_str}"
                self._image = self._image.env({"UV_TORCH_BACKEND": cuda_str})
            else:
                cuda_str = "cpu"
                torch_index = "https://download.pytorch.org/whl/cpu"

            self._image = self._image.uv_pip_install(
                "torch",
                "torchvision",
                "torchaudio",
                index_url=torch_index,
            )
        return self

    def add_apt(self, *packages: str) -> Self:
        self.apt_pkgs.extend(packages)
        return self

    def add_py(self, *packages: str) -> Self:
        self.py_pkgs.extend(packages)
        return self

    def add_py_via_git(self, *git_deps: GitDependency) -> Self:
        self.py_git_deps.extend(git_deps)
        return self

    def build(self) -> modal.Image:
        self.apt_pkgs = list(set(self.apt_pkgs))
        self.py_pkgs = list(set(self.py_pkgs))

        self._install_apt_packages()
        self._install_py_packages()

        for git_dep in self.py_git_deps:
            self._image = self._image.run_commands(git_dep.get_command())

        self._image = self._image.add_local_python_source("modal_utils", copy=True)

        return self._image
