"""Base component classes."""

import logging
import os
import re
import uuid
from abc import ABC, abstractmethod
from typing import Any, Literal, Self, Union, cast

ComponentSize = Literal["xs", "sm", "md", "lg", "xl"]

logger = logging.getLogger(__name__)

# Enable prop validation in development mode
_VALIDATE_PROPS = os.environ.get("REFAST_VALIDATE_PROPS", "").lower() in ("1", "true", "yes")

# Type alias for children
ChildrenType = Union[
    list[Union["Component", str, dict[str, Any], None]],
    "Component",
    str,
    dict[str, Any],
    None,
]


def _has_camel_case(key: str) -> bool:
    """Check if a key appears to be camelCase (has lowercase followed by uppercase)."""
    # Skip keys that are all lowercase or start with underscore
    if "_" in key or key.startswith("_"):
        return False
    return bool(re.search(r"[a-z][A-Z]", key))


def _validate_prop_keys(props: dict[str, Any], component_type: str) -> None:
    """
    Validate that prop keys use snake_case convention.

    In development mode (REFAST_VALIDATE_PROPS=1), this will log warnings
    for any camelCase keys found in props.
    """
    if not _VALIDATE_PROPS:
        return

    camel_keys = [key for key in props.keys() if _has_camel_case(key)]
    if camel_keys:
        logger.warning(
            f"[{component_type}] Props contain camelCase keys which should be snake_case: "
            f"{camel_keys}. The frontend will NOT convert these correctly. "
            f"Use snake_case (e.g., 'icon_position' instead of 'iconPosition')."
        )


class Component(ABC):
    """
    Base class for all Refast components.

    Components are Python objects that render to a dictionary structure
    that the frontend can interpret and render as React components.

    Example:
        ```python
        class MyButton(Component):
            component_type = "Button"

            def __init__(self, label: str, on_click: Callback | None = None):
                super().__init__()
                self.label = label
                self.on_click = on_click

            def render(self) -> dict[str, Any]:
                return {
                    "type": self.component_type,
                    "id": self.id,
                    "props": {"label": self.label},
                    "children": [],
                }
        ```
    """

    component_type: str = "Component"

    def __init__(
        self,
        id: str | None = None,
        class_name: str = "",
        style: dict[str, Any] | None = None,
        parent_style: dict[str, Any] | None = None,
        extra_props: dict[str, Any] | None = None,
    ):
        self.id = id or str(uuid.uuid4())
        self.class_name = class_name
        self.style = style or {}
        self.parent_style = parent_style or {}
        self.extra_props = extra_props or {}
        self._children: ChildrenType = []

    def add_children(self, children: ChildrenType) -> Self:
        """Add multiple children or a single child."""
        if children is None:
            return self

        children_list: list[Component | str | None]
        if isinstance(self._children, list):
            children_list = cast(list[Component | str | None], self._children)
        elif self._children is None:
            children_list = []
        else:
            children_list = [self._children]

        if isinstance(children, list):
            children_list.extend(cast(list[Component | str | None], children))
        else:
            children_list.append(children)

        self._children = children_list

        return self

    def _traversal_children(self) -> "list[Component]":
        """Return direct child :class:`Component` instances for tree traversal.

        Override this in subclasses that carry extra component references
        (e.g. a ``fallback`` field) that should be included in traversals.
        """
        if not isinstance(self._children, list):
            children_seq = [self._children] if self._children else []
        else:
            children_seq = self._children
        return [c for c in children_seq if isinstance(c, Component)]

    def _render_children(self) -> list[dict[str, Any] | str]:
        """Render all children to dicts, filtering out None values."""
        result = []
        if isinstance(self._children, (str, Component, dict)):
            self._children = [self._children]
        elif self._children is None:
            self._children = []
        for child in self._children:
            if child is None:
                continue
            if isinstance(child, Component):
                result.append(child.render())
            elif isinstance(child, dict):
                result.append(child)
            else:
                result.append(str(child))
        return result

    def _serialize_extra_props(self) -> dict[str, Any]:
        """Serialize extra_props, handling Callback objects."""
        result = {}
        for key, value in self.extra_props.items():
            if hasattr(value, "serialize") and callable(value.serialize):
                # Keep snake_case - frontend will convert to camelCase
                result[key] = value.serialize()
            else:
                result[key] = value

        if self.style:
            result["style"] = self.style
        if self.parent_style:
            result["parent_style"] = self.parent_style

        return result

    def _validate_props(self, props: dict[str, Any]) -> None:
        """
        Validate that props use snake_case convention.

        Call this in development to catch camelCase prop keys early.
        Enable validation by setting REFAST_VALIDATE_PROPS=1 environment variable.

        Args:
            props: The props dictionary to validate
        """
        _validate_prop_keys(props, self.component_type)

    @abstractmethod
    def render(self) -> dict[str, Any]:
        """
        Render the component to a dictionary.

        Returns:
            Dictionary with type, id, props, and children
        """
        pass

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(id={self.id!r})"


class Container(Component):
    """
    Generic container component.

    Example:
        ```python
        Container(
            id="main",
            class_name="p-4",
            children=[
                Text("Hello"),
                Button("Click me"),
            ]
        )
        ```
    """

    component_type: str = "Container"

    def __init__(
        self,
        children: ChildrenType = None,
        on_click: Any = None,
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
        self.add_children(children)
        self.on_click = on_click

    def render(self) -> dict[str, Any]:
        props = {
            "class_name": self.class_name,
            "style": self.style,
            **self._serialize_extra_props(),
        }
        if self.on_click is not None:
            props["on_click"] = (
                self.on_click.serialize()
                if hasattr(self.on_click, "serialize") and callable(self.on_click.serialize)
                else self.on_click
            )
        return {
            "type": self.component_type,
            "id": self.id,
            "props": props,
            "children": self._render_children(),
        }


class Text(Component):
    """
    Text component for displaying text content.

    Example:
        ```python
        Text("Hello, World!", class_name="text-lg font-bold")
        ```
    """

    component_type: str = "Text"

    def __init__(
        self,
        content: str,
        on_click: Any = None,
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
        self.content = content
        self.on_click = on_click

    def render(self) -> dict[str, Any]:
        props = {
            "class_name": self.class_name,
            "style": self.style,
            **self._serialize_extra_props(),
        }
        if self.on_click is not None:
            props["on_click"] = (
                self.on_click.serialize()
                if hasattr(self.on_click, "serialize") and callable(self.on_click.serialize)
                else self.on_click
            )
        return {
            "type": self.component_type,
            "id": self.id,
            "props": props,
            "children": [self.content],
        }


class Fragment(Component):
    """
    Fragment component for grouping without a wrapper element.

    Example:
        ```python
        Fragment([
            Text("Line 1"),
            Text("Line 2"),
        ])
        ```
    """

    component_type: str = "Fragment"

    def __init__(self, children: ChildrenType = None):
        super().__init__()
        self.add_children(children)

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {},
            "children": self._render_children(),
        }
