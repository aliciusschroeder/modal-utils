import os
import pathlib
from typing import overload, Literal
import typing

import modal

T_SANDBOX_VOLUMES = dict[
    typing.Union[str, os.PathLike],
    typing.Union[modal.volume.Volume,
                 modal.cloud_bucket_mount.CloudBucketMount],
]

T_CLS_VOLUMES = dict[
    typing.Union[str, pathlib.PurePosixPath],
    typing.Union[modal.volume.Volume,
                 modal.cloud_bucket_mount.CloudBucketMount],
]

ModalVolumeDict = T_SANDBOX_VOLUMES | T_CLS_VOLUMES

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
