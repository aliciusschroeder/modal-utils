import os
import pathlib
from typing import overload, Literal, Union

import modal


T_SANDBOX_VOLUMES = dict[
    Union[str, os.PathLike],
    Union[modal.volume.Volume,
                 modal.cloud_bucket_mount.CloudBucketMount],
]

T_CLS_VOLUMES = dict[
    Union[str, pathlib.PurePosixPath],
    Union[modal.volume.Volume,
                 modal.cloud_bucket_mount.CloudBucketMount],
]

ModalVolumeDict = T_SANDBOX_VOLUMES | T_CLS_VOLUMES

def _volume(name: str) -> modal.volume.Volume:
    return modal.Volume.from_name(name, create_if_missing=True, version=2)

def volumes_from_dict(vol_dict: dict[str, str]) -> T_CLS_VOLUMES:
    return {mount_path: _volume(vol_name) for mount_path, vol_name in vol_dict.items()}

@overload
def cast_volumes(
    volumes_input: T_CLS_VOLUMES | T_SANDBOX_VOLUMES,
    *,
    target: Literal["sandbox"]
) -> T_SANDBOX_VOLUMES: ...


@overload
def cast_volumes(
    volumes_input: T_CLS_VOLUMES | T_SANDBOX_VOLUMES,
    *,
    target: Literal["cls"]
) -> T_CLS_VOLUMES: ...


def cast_volumes(
    volumes_input: T_CLS_VOLUMES | T_SANDBOX_VOLUMES | None,
    *,
    target: Literal["sandbox", "cls"]
) -> T_SANDBOX_VOLUMES | T_CLS_VOLUMES:
    """Convert volumes dict to required format."""
    if volumes_input is None:
        return {}

    # The dict comprehension creates a new dict, resolving invariance issues
    return {key: value for key, value in volumes_input.items()}
