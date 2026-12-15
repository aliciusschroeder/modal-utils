from dataclasses import dataclass, field
from typing import Callable, Literal, Self

import modal

from ..helpers.registry import Registry

BUILDER_APP_PREFIX = "imgb-"


def _get_builder_app(image_name: str) -> modal.App:
    app_name = f"{BUILDER_APP_PREFIX}{image_name}"
    return modal.App.lookup(app_name, create_if_missing=True)


@dataclass
class ImageItem:
    """
    Docstring for ImageItem
    """

    name: str
    image: modal.Image | None = None
    image_fn: Callable[[], modal.Image] = field(
        default=lambda: modal.Image.debian_slim()
    )
    depends_on: str | None = None

    is_built: bool = field(default=False, init=False)
    is_build_failed: bool = field(default=False, init=False)

    def build(
        self,
        app: modal.App | None = None,
        show_output: bool = True,
    ) -> tuple[str, str]:
        """
        Builds the image using the provided app. If the image is already built, it will skip the build process.
        Args:
            app (modal.App): The Modal app to use for building the image. If None, it will use or create a builder app based on the image name.
            show_output (bool): Whether to show the build output in the console. Defaults to True.
        Returns:
            tuple[str, str]: [name, id] - A tuple containing the image name and its ID after building.
        Raises:
            Exception: If the build process fails, it will raise the exception and mark the build as failed.
        """
        try:
            app = app or self.builder_app
            self.image = self.image_fn() if self.image is None else self.image
            if show_output:
                with modal.enable_output():
                    self.image.build(app)
            else:
                self.image.build(app)

            self.is_built = True
            return self.name, self.id
        except Exception as e:
            self.is_build_failed = True
            raise e

    @property
    def id(self):
        self.image = self.image_fn() if self.image is None else self.image
        if self.image.is_hydrated:
            return self.image.object_id
        else:
            # return None
            raise ValueError("Image is not hydrated yet.")

    @property
    def image_from_id(self):
        if not self.is_built:
            raise ValueError("Image is not built yet.")
        if self.is_build_failed:
            raise ValueError("Image build failed previously.")
        return modal.Image.from_id(self.id)

    @property
    def builder_app(self) -> modal.App:
        return _get_builder_app(image_name=self.name)

    def __call__(
        self, source: Literal["from_id", "image_fn", "image"] = "from_id"
    ) -> modal.Image:
        if not self.is_built and not self.is_build_failed:
            self.build()

        if source == "from_id":
            return self.image_from_id
        elif source == "image_fn":
            return self.image_fn()
        elif source == "image":
            if self.image is None:
                raise ValueError("Image is not set.")
            return self.image
        else:
            raise ValueError(f"Invalid source '{source}' for ImageItem call.")


ImageRegistry = Registry[str, ImageItem]


@dataclass
class ImageCollection:
    images: list[ImageItem] = field(default_factory=list)
    ignore_duplicates: bool = False

    _image_dict: dict[str, ImageItem] = field(init=False, default_factory=dict)

    def __post_init__(self):
        for item in self.images:
            self._duplicate_check(item.name)
            self._image_dict[item.name] = item

    @classmethod
    def from_registry(cls, registry: ImageRegistry) -> Self:
        collection = cls()
        for key in registry.list_keys():
            item = registry.get(key)
            collection.add_item(item)
        return collection

    def _duplicate_check(self, name: str):
        if self.ignore_duplicates:
            return
        if name in self._image_dict:
            raise ValueError(f"Image with name '{name}' already exists.")

    def _exists_check(self, name: str):
        if name not in self._image_dict:
            raise ValueError(f"Image with name '{name}' does not exist.")

    def add_item(self, item: ImageItem):
        self._duplicate_check(item.name)
        # self._exists_check(item.depends_on) if item.depends_on else None
        self.images.append(item)
        self._image_dict[item.name] = item

    def add_collection(self, other: "ImageCollection"):
        for item in other.images:
            self.add_item(item)

    def get_item(self, name: str) -> ImageItem:
        item = self._image_dict.get(name)
        if item is None:
            raise ValueError(f"Image with name '{name}' not found.")
        return item

    def build_item(
        self, name: str, app: modal.App, show_output: bool = True
    ) -> tuple[str, str]:
        try:
            item = self.get_item(name)
            print(
                f"Image '{name}' is already built."
                if item.is_built
                else f"Building image '{name}'..."
            )

            if item.depends_on is not None:
                dep_item = self.get_item(item.depends_on)
                if not dep_item.is_built:
                    raise ValueError(
                        f"Dependency image '{item.depends_on}' must be built first."
                    )
            return item.build(app, show_output)
        except Exception as e:
            print(f"Error building image '{name}': {e}")
            return name, f"ERROR: {e}"

    def get_buildable_names(self) -> list[str]:
        buildable = []
        for item in self.images:
            if item.is_built or item.is_build_failed:
                continue
            if item.depends_on is not None:
                if (
                    item.depends_on not in self._image_dict
                    or not self._image_dict[item.depends_on].is_built
                ):
                    continue
            buildable.append(item.name)
        return buildable

    def merge(self, other: "ImageCollection") -> Self:
        for item in other.images:
            self.add_item(item)
        return self
