from collections.abc import Sequence

_MISSING = object()

class Registry[Key, Value]:
    """Generic implementation of the Registry pattern using a hash map.

    Registries with the same name share the same instance within a process.
    """

    _instances: dict[str, "Registry"] = {}
    _store: dict[Key, Value]
    _name: str

    def __new__(cls, name: str) -> "Registry[Key, Value]":
        """Return an existing registry if one with the given name exists.

        Args:
            name: The unique name identifying this registry.

        Returns:
            The existing or newly created Registry instance.
        """
        if name in cls._instances:
            return cls._instances[name]
        instance = super().__new__(cls)
        instance._store = {}
        instance._name = name
        cls._instances[name] = instance
        return instance

    def __init__(self, name: str) -> None:
        """Initialize the registry.

        Note: The actual initialization happens in __new__ to avoid
        resetting the store when retrieving an existing instance.

        Args:
            name: The unique name identifying this registry.
        """
        # All init logic is in __new__ to prevent re-initialization
        pass

    def __call__(self, key: Key, value: Value = _MISSING) -> Value:  # type: ignore[assignment]
        """Register via decorator or direct call.

        Decorator mode (classes/functions):
            @my_registry("key")
            class Foo: ...

        Direct mode (instances):
            item = my_registry("key", ImageItem(...))
        """
        if value is _MISSING:
            # Decorator mode
            def decorator(v: Value) -> Value:
                self.register(key, v)
                return v
            return decorator  # type: ignore[return-value]
        else:
            # Direct registration
            self.register(key, value)
            return value

    @property
    def name(self) -> str:
        """The name of this registry."""
        return self._name

    def register(self, key: Key, value: Value) -> None:
        """Register a key-value pair to the registry.

        This method checks for key collisions to ensure uniqueness.

        Args:
            key (Key): The unique identifier for the stored value.
            value (Value): The item (object, class, or callable) to store.

        Raises:
            ValueError: If the key is already registered.
        """
        if key in self._store:
            raise ValueError(f"Key '{key}' is already registered in '{self._name}'.")
        self._store[key] = value

    def get(self, key: Key) -> Value:
        """Retrieve a value by its key.

        Args:
            key (Key): The unique identifier to look up.

        Returns:
            Value: The stored value associated with the key.

        Raises:
            KeyError: If the key is not found in the registry.
        """
        if value := self._store.get(key):
            return value
        else:
            raise KeyError(f"Key '{key}' not found in registry '{self._name}'.")

    def unregister(self, key: Key) -> None:
        """Remove a key-value pair from the registry.

        Args:
            key (Key): The unique identifier of the item to remove.

        Raises:
            KeyError: If the key is not found in the registry.
        """
        if key not in self._store:
            raise KeyError(f"Key '{key}' not found in registry '{self._name}'.")
        del self._store[key]

    def __contains__(self, key: Key) -> bool:
        """Checks if a key exists in the registry.

        This method enables the use of the 'in' operator (e.g., `if key in registry:`).

        Args:
            key (Key): The unique identifier to check.

        Returns:
            bool: True if the key is registered, False otherwise.
        """
        return key in self._store

    def list_keys(self) -> Sequence[Key]:
        """Return a list of all keys currently registered.

        Returns:
            list[Key]: A list containing all registered keys.
        """
        return list(self._store.keys())
    
    def list_values(self) -> list[Value]:
        """Return a list of all values currently registered.

        Returns:
            list[Value]: A list containing all registered values.
        """
        return list(self._store.values())
    
    def list_items(self) -> list[tuple[Key, Value]]:
        """Return a list of all key-value pairs currently registered.

        Returns:
            list[tuple[Key, Value]]: A list of tuples containing all registered key-value pairs.
        """
        return list(self._store.items())

    def __repr__(self) -> str:
        return f"Registry(name='{self._name}', keys={self.list_keys()})"
