"""Utilities for common Modal volumes: enums and helpers to build volume mappings."""

from dataclasses import dataclass
from enum import Enum
from typing import overload

import modal

from ..helpers.volumes import (
    T_CLS_VOLUMES,
    T_SANDBOX_VOLUMES,
    _volume,
    cast_volumes,
    volumes_from_dict,
)


@dataclass(frozen=True)
class VolumeInfo:
    """Representation of a volume used by Modal.

    Attributes:
        mount_path (str): Path inside the container where the volume is mounted.
        name_on_modal (str): The volume's identifier/name as known to Modal, used to reference the volume.
    """

    mount_path: str
    name_on_modal: str


class Volumes(Enum):
    """Common Modal volumes with their mount paths and identifiers."""

    HUGGINGFACE_CACHE = VolumeInfo("/root/.cache/huggingface", "hf-cache")
    VLLM_CACHE = VolumeInfo("/root/.cache/vllm", "vllm-cache")
    TORCH_CACHE = VolumeInfo("/cache", "torch-cache")


class CommonVolumes:
    """Builder for commonly used Modal volumes.

    Use this helper to select standard volumes (HuggingFace, vLLM, Torch)
    and to produce mappings suitable for Modal class definitions or sandbox runs.
    """

    def __init__(self):
        """Initialize an empty selection of common volumes."""
        self._selected: set[VolumeInfo] = set()

    @overload
    def add(self, *, volume_info: VolumeInfo) -> "CommonVolumes": ...

    @overload
    def add(self, *, volume_enum: Volumes) -> "CommonVolumes": ...

    @overload
    def add(self, *, mount_path: str, name_on_modal: str) -> "CommonVolumes": ...

    def add(
        self,
        *,
        volume_info: VolumeInfo | None = None,
        volume_enum: Volumes | None = None,
        mount_path: str | None = None,
        name_on_modal: str | None = None,
    ) -> "CommonVolumes":
        """Add a custom volume or a predefined common volume to the selection.

        Args:
            volume_info: The volume to add as a VolumeInfo instance.
            volume_enum: The volume to add as a Volumes enum member.
            mount_path: The mount path for a custom volume.
            name_on_modal: The Modal name for a custom volume.

        Returns:
            CommonVolumes: self, to allow chaining.
        """
        if volume_info is not None:
            self._selected.add(volume_info)
        elif volume_enum is not None:
            self._selected.add(volume_enum.value)
        elif mount_path is not None and name_on_modal is not None:
            self._selected.add(
                VolumeInfo(mount_path=mount_path, name_on_modal=name_on_modal)
            )
        else:
            raise ValueError(
                "Invalid arguments to add(). Provide either volume_info, volume_enum, "
                "or both mount_path and name_on_modal."
            )
        return self

    def build_for_cls(self) -> T_CLS_VOLUMES:
        """Build a mapping of mount paths to Modal volume names for class definitions.

        Returns:
            T_CLS_VOLUMES: A mapping suitable for use when defining Modal classes.
        """
        return volumes_from_dict(self.path_name_dict)

    def build_for_sandbox(self) -> T_SANDBOX_VOLUMES:
        """Build a mapping of mount paths to Modal volume objects for sandbox runs.

        Returns:
            T_SANDBOX_VOLUMES: Volume objects cast for sandbox usage.
        """
        volumes = volumes_from_dict(self.path_name_dict)
        return cast_volumes(volumes, target="sandbox")

    @property
    def selected_volumes(self) -> set[VolumeInfo]:
        """Return the set of selected VolumeInfo instances."""
        return self._selected.copy()

    @property
    def path_name_dict(self) -> dict[str, str]:
        """Return a dict mapping mount paths to Modal volume names.

        Returns:
            dict[str, str]: {mount_path: name_on_modal}
        """
        return {vol.mount_path: vol.name_on_modal for vol in self._selected}

    @property
    def path_volume_dict(self) -> dict[str, modal.volume.Volume]:
        """Return a dict mapping mount paths to actual modal.volume.Volume objects.

        Returns:
            dict[str, modal.volume.Volume]: {mount_path: modal.volume.Volume(...)}
        """
        return {vol.mount_path: _volume(vol.name_on_modal) for vol in self._selected}

    def use_huggingface(
        self, mount_path: str | None = None, name_on_modal: str | None = None
    ) -> "CommonVolumes":
        """Select the HuggingFace cache volume for inclusion.

        Returns:
            CommonVolumes: self, to allow chaining.
        """
        preset = Volumes.HUGGINGFACE_CACHE.value
        element = VolumeInfo(
            mount_path=mount_path or preset.mount_path,
            name_on_modal=name_on_modal or preset.name_on_modal,
        )
        self._selected.add(element)
        return self

    def use_vllm(
        self, mount_path: str | None = None, name_on_modal: str | None = None
    ) -> "CommonVolumes":
        """Select the vLLM cache volume for inclusion.

        Returns:
            CommonVolumes: self, to allow chaining.
        """
        preset = Volumes.VLLM_CACHE.value
        element = VolumeInfo(
            mount_path=mount_path or preset.mount_path,
            name_on_modal=name_on_modal or preset.name_on_modal,
        )
        self._selected.add(element)
        return self

    def use_torch(
        self, mount_path: str | None = None, name_on_modal: str | None = None
    ) -> "CommonVolumes":
        """Select the Torch cache volume for inclusion.

        Returns:
            CommonVolumes: self, to allow chaining.
        """
        preset = Volumes.TORCH_CACHE.value
        element = VolumeInfo(
            mount_path=mount_path or preset.mount_path,
            name_on_modal=name_on_modal or preset.name_on_modal,
        )
        self._selected.add(element)
        return self
