from dataclasses import dataclass, field

import modal

from .envs import CommonEnvs
from .secrets import CommonSecrets, SecretInfo
from .secrets import Secrets as CommonSecretsEnum
from .volumes import CommonVolumes
from .volumes import VolumeInfo as VolumeInfo
from .volumes import Volumes as CommonVolumesEnum

DF = {
    # Huggingface
    "hf_volume_name": CommonVolumesEnum.HUGGINGFACE_CACHE.value.name_on_modal,
    "hf_volume_path": CommonVolumesEnum.HUGGINGFACE_CACHE.value.mount_path,
    "hf_cache_env_var": "HUGGINGFACE_HUB_CACHE",
    "hf_cache_suffix": "/hub",
    "hf_home_path": CommonVolumesEnum.HUGGINGFACE_CACHE.value.mount_path,
    # Torch
    "torch_cache_volume_name": CommonVolumesEnum.TORCH_CACHE.value.name_on_modal,
    "torch_cache_volume_path": CommonVolumesEnum.TORCH_CACHE.value.mount_path,
}


@dataclass
class Commons:
    """
    A class to hold common configuration for Modal functions, including environment variables, secrets, and volumes.

    Example usage:
    ```python
    config = Commons()
    env, secrets, volumes = config.env_secrets_volumes
    ```
    """

    use_huggingface: bool = field(default=True)
    hf_token: str | None = field(default=None)
    hf_volume_name: str = field(default=DF["hf_volume_name"])
    hf_volume_path: str = field(default=DF["hf_volume_path"])
    hf_home_path: str = field(default=DF["hf_home_path"])
    hf_cache_path: str = field(default=DF["hf_home_path"] + DF["hf_cache_suffix"])

    use_torch: bool = field(default=True)
    torch_cache_volume_name: str = field(default=DF["torch_cache_volume_name"])
    torch_cache_volume_path: str = field(default=DF["torch_cache_volume_path"])

    uv_system_python: bool | None = field(default=True)

    @property
    def base_env(self) -> CommonEnvs:
        env = CommonEnvs(
            use_debian_noninteractive_frontend=False, add_default_hf_home=False
        )
        if self.use_huggingface:
            env = env.add(
                key="HF_HOME",
                value=self.hf_home_path,
            ).add(
                key=DF["hf_cache_env_var"],
                value=self.hf_home_path + DF["hf_cache_suffix"],
            )
        if self.use_torch:
            env = env.use_torch_cache(cache_dir=self.torch_cache_volume_path)
        if self.uv_system_python is not None:
            env = env.use_uv_config(uv_system_python=self.uv_system_python)
        return env

    @property
    def volumes(self) -> CommonVolumes:
        volumes = CommonVolumes()
        if self.use_huggingface:
            volumes = volumes.use_huggingface(
                mount_path=self.hf_volume_path, name_on_modal=self.hf_volume_name
            )

        if self.use_torch:
            volumes = volumes.use_torch(
                mount_path=self.torch_cache_volume_path,
                name_on_modal=self.torch_cache_volume_name,
            )

        return volumes

    @property
    def secrets(self) -> CommonSecrets:
        secrets = CommonSecrets()
        if self.use_huggingface:
            secrets = secrets.use_huggingface(token=self.hf_token)
        return secrets

    @property
    def env_secrets_volumes(
        self,
    ) -> tuple[dict[str, str], list[modal.Secret], dict[str, modal.volume.Volume]]:
        return (
            self.base_env.build_without_none(),
            self.secrets.build(),
            self.volumes.path_volume_dict,
        )


__all__ = [
    "Commons",
    # Envs
    "CommonEnvs",
    # Secrets
    "CommonSecrets",
    "CommonSecretsEnum",
    "SecretInfo",
    # Volumes
    "CommonVolumes",
    "CommonVolumesEnum",
    "VolumeInfo",
]
