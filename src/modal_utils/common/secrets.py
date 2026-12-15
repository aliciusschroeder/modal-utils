"""Utilities for common Modal secrets: enums and helpers to build secret mappings."""

from dataclasses import dataclass
from enum import Enum
from typing import Mapping, overload

import modal


@dataclass(frozen=True)
class SecretInfo:
    """Representation of a Modal secret.

    Attributes:
        name_on_modal (str): The secret's identifier/name as known to Modal, used to reference the secret.
        required_keys (tuple[str, ...]): Tuple of keys that must be present in the secret.
    """

    name_on_modal: str
    required_keys: tuple[str, ...] = ()


class Secrets(Enum):
    """Common Modal secrets with their identifiers and required keys."""

    RCLONE_CONFIG = SecretInfo(
        name_on_modal="rclone-config",
        required_keys=(
            "type",
            "client_id",
            "client_secret",
            "scope",
            "token",
            "root_folder_id",
        ),
    )

    HUGGINGFACE_TOKEN = SecretInfo(
        name_on_modal="huggingface-token",
        required_keys=("HF_TOKEN",),
    )


class CommonSecrets:
    """Builder for commonly used Modal secrets.

    Use this helper to select standard secrets (HuggingFace, rclone, etc.)
    and to produce sequences suitable for Modal class definitions or function decorators.
    """

    def __init__(self):
        """Initialize an empty selection of common secrets."""
        self._selected: set[SecretInfo] = set()
        self._added_dotenvs: list[tuple[str, str]] = []
        self._added_dicts: list[dict[str, str | None]] = []

    @overload
    def add(self, *, secret_info: SecretInfo) -> "CommonSecrets": ...

    @overload
    def add(self, *, secret_enum: Secrets) -> "CommonSecrets": ...

    @overload
    def add(
        self, *, name_on_modal: str, required_keys: tuple[str, ...] = ()
    ) -> "CommonSecrets": ...

    @overload
    def add(
        self, *, dotenv_path: str, dotenv_filename: str | None
    ) -> "CommonSecrets": ...

    @overload
    def add(self, *, secret_dict: dict[str, str | None]) -> "CommonSecrets": ...

    def add(
        self,
        *,
        secret_info: SecretInfo | None = None,
        secret_enum: Secrets | None = None,
        name_on_modal: str | None = None,
        required_keys: tuple[str, ...] = (),
        dotenv_path: str | None = None,
        dotenv_filename: str | None = None,
        secret_dict: dict[str, str | None] | None = None,
    ) -> "CommonSecrets":
        """Add a custom secret or a predefined common secret to the selection.

        Args:
            secret_info: The secret to add as a SecretInfo instance.
            secret_enum: The secret to add as a Secrets enum member.
            name_on_modal: The Modal name for a custom secret.
            required_keys: Tuple of required keys for a custom secret.
            dotenv_path: Path to a .env file to add as a secret.
            dotenv_filename: Optional filename to use for the .env secret.
            secret_dict: A dictionary to add as a secret.

        Returns:
            CommonSecrets: self, to allow chaining.
        """
        if secret_info is not None:
            self._selected.add(secret_info)
        elif secret_enum is not None:
            self._selected.add(secret_enum.value)
        elif name_on_modal is not None:
            self._selected.add(
                SecretInfo(name_on_modal=name_on_modal, required_keys=required_keys)
            )
        elif dotenv_path is not None:
            self._added_dotenvs.append((dotenv_path, dotenv_filename or ".env"))
        elif secret_dict is not None:
            self._added_dicts.append(secret_dict)
        else:
            raise ValueError(
                "Invalid arguments to add(). Provide either secret_info, secret_enum, "
                "or name_on_modal."
            )
        return self

    def build(self) -> list[modal.Secret]:
        """Build a list of Modal Secret objects for use in decorators/classes.

        Returns:
            list[modal.Secret]: Secret objects for Modal usage.
        """
        secrets: list[modal.Secret] = []
        from_names = [
            modal.Secret.from_name(info.name_on_modal) for info in self._selected
        ]
        from_dotenvs = [
            modal.Secret.from_dotenv(path, filename=filename)
            for path, filename in self._added_dotenvs
        ]
        from_dicts = [
            modal.Secret.from_dict(secret_dict) for secret_dict in self._added_dicts
        ]
        secrets.extend(from_names)
        secrets.extend(from_dotenvs)
        secrets.extend(from_dicts)
        return secrets

    @property
    def selected_secrets(self) -> set[SecretInfo]:
        """Return the set of selected SecretInfo instances."""
        return self._selected.copy()

    @property
    def names(self) -> list[str]:
        """Return a list of selected secret names.

        Returns:
            list[str]: List of Modal secret names.
        """
        return [info.name_on_modal for info in self._selected]

    def use_huggingface(self, *, token: str | None = None) -> "CommonSecrets":
        """Select the HuggingFace token secret for inclusion.

        Returns:
            CommonSecrets: self, to allow chaining.
        """
        if token is None:
            self._selected.add(Secrets.HUGGINGFACE_TOKEN.value)
        else:
            self._added_dicts.append(
                {Secrets.HUGGINGFACE_TOKEN.value.name_on_modal: token}
            )
        return self

    def use_rclone(self) -> "CommonSecrets":
        """Select the rclone config secret for inclusion.

        Returns:
            CommonSecrets: self, to allow chaining.
        """
        self._selected.add(Secrets.RCLONE_CONFIG.value)
        return self
