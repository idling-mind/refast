"""Component registry for custom React components."""

import threading
from dataclasses import dataclass
from typing import Any, TypeVar

from refast.components.base import Component, serialize_action

_T = TypeVar("_T", bound=Component)


@dataclass
class ComponentRegistration:
    """Registration info for a custom component."""

    name: str
    component_class: _T
    package: str | None = None
    module: str | None = None


_registry: dict[str, ComponentRegistration] = {}
_registry_lock = threading.RLock()


def register_component(
    name: str,
    package: str | None = None,
    module: str | None = None,
):
    """
    Decorator to register a custom React component.

    Args:
        name: The React component name
        package: NPM package containing the component
        module: Export name from the package

    Example:
        ```python
        @register_component(
            name="Chart",
            package="refast-chartjs",
            module="Chart"
        )
        class Chart(Component):
            ...
        ```
    """

    def decorator(cls: _T) -> _T:
        cls.component_type = name
        with _registry_lock:
            _registry[name] = ComponentRegistration(
                name=name,
                component_class=cls,
                package=package,
                module=module,
            )
        return cls

    return decorator


def get_component(name: str) -> ComponentRegistration | None:
    """Get a registered component by name."""
    with _registry_lock:
        return _registry.get(name)


def list_components() -> list[str]:
    """List all registered component names."""
    with _registry_lock:
        return list(_registry.keys())


def get_component_packages() -> dict[str, str]:
    """Get mapping of component names to packages."""
    with _registry_lock:
        return {name: reg.package for name, reg in _registry.items() if reg.package}


def clear_registry() -> None:
    """Clear the component registry. Useful for testing."""
    with _registry_lock:
        _registry.clear()


class ReactComponent(Component):
    """
    Base class for wrapping external React components.

    Use this when wrapping a React component from an external package.

    Example:
        ```python
        @register_component("MyChart", package="my-charts", module="Chart")
        class MyChart(ReactComponent):
            def __init__(self, data: list, on_click: Callback = None):
                super().__init__(
                    props={"data": data},
                    events={"on_click": on_click}
                )
        ```
    """

    def __init__(
        self,
        props: dict[str, Any] | None = None,
        events: dict[str, Any] | None = None,
        id: str | None = None,
        class_name: str = "",
        style: dict[str, Any] | None = None,
        parent_style: dict[str, Any] | None = None,
        extra_props: dict[str, Any] | None = None,
    ):
        super().__init__(
            id=id,
            class_name=class_name,
            style=style,
            parent_style=parent_style,
            extra_props=extra_props,
        )
        self._props = props or {}
        self._events = events or {}

    def render(self) -> dict[str, Any]:
        # Convert camelCase event keys to snake_case and serialize
        serialized_events = {}
        for event_name, callback in self._events.items():
            if callback is not None:
                # Convert camelCase to snake_case (e.g., onClick -> on_click)
                snake_name = self._camel_to_snake(event_name)
                serialized_events[snake_name] = serialize_action(callback)

        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                **self._props,
                **serialized_events,
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": self._render_children(),
        }

    @staticmethod
    def _camel_to_snake(name: str) -> str:
        """Convert camelCase to snake_case."""
        import re

        # Insert underscore before uppercase letters and lowercase them
        s1 = re.sub("(.)([A-Z][a-z]+)", r"\1_\2", name)
        return re.sub("([a-z0-9])([A-Z])", r"\1_\2", s1).lower()
