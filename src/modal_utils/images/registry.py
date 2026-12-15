from ..helpers.registry import Registry
from .types import ImageItem

image_registry = Registry[str, ImageItem]("image_registry")
