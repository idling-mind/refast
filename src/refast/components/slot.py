"""Slot component for dynamic content placeholders."""

from typing import Any

from refast.components.base import ChildrenType, Component


class Slot(Component):
    """
    Placeholder component that can be replaced dynamically.

    Slots are useful for content that will be loaded or replaced later.

    Example:
        ```python
        Container([
            Header("My App"),
            Slot(
                id="main-content",
                children=[Text("Loading...")]
            ),
        ])

        # Later, replace the slot
        await ctx.replace("main-content", ActualContent())
        ```
    """

    component_type: str = "Slot"

    def __init__(
        self,
        children: ChildrenType = None,
        id: str | None = None,
        class_name: str = "",
        fallback: Component | None = None,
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
        self.fallback = fallback

    def _traversal_children(self) -> list[Component]:
        """Include ``fallback`` in tree traversal when present."""
        children = super()._traversal_children()
        if isinstance(self.fallback, Component):
            children = children + [self.fallback]
        return children

    def render(self) -> dict[str, Any]:
        children = self._render_children()
        if not children and self.fallback:
            children = [
                self._render_component(self.fallback)
                if isinstance(self.fallback, Component)
                else self.fallback
            ]

        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": children,
        }
