import importlib
import pkgutil

# Import all submodules so their decorators/registrations run
for _, module_name, _ in pkgutil.iter_modules(__path__):
    importlib.import_module(f"{__name__}.{module_name}")
