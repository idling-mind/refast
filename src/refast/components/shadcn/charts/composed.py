"""Composed chart components for mixed chart types."""

from typing import Any, Literal

from refast.components.base import ChildrenType, Component, serialize_action
from refast.context import Callback


class ComposedChart(Component):
    """
    Composed chart component for combining Bar, Line, and Area.

    Example:
        ```python
        ComposedChart(
            data=data,
            Bar(data_key="uv", fill="hsl(var(--chart-1))"),
            Line(data_key="pv", stroke="hsl(var(--chart-2))"),
            Area(data_key="amt", fill="hsl(var(--chart-3))"),
        )
        ```

    Args:
        data: List of data dictionaries
        margin: Chart margins
        layout: Chart layout direction
        bar_category_gap: Gap between bar categories
        bar_gap: Gap between bars in same category
        bar_size: Default bar size
        sync_id: ID for syncing multiple charts
        sync_method: How to sync charts
        on_click: Click event handler
        on_mouse_enter: Mouse enter handler
        on_mouse_leave: Mouse leave handler
        on_mouse_move: Mouse move handler
    """

    component_type: str = "ComposedChart"

    def __init__(
        self,
        data: list[dict[str, Any]],
        margin: dict[str, int] | None = None,
        layout: Literal["horizontal", "vertical"] = "horizontal",
        bar_category_gap: str | int | None = None,
        bar_gap: str | int | None = None,
        bar_size: int | None = None,
        sync_id: str | None = None,
        sync_method: Literal["index", "value"] | None = None,
        on_click: Callback | None = None,
        on_mouse_enter: Callback | None = None,
        on_mouse_leave: Callback | None = None,
        on_mouse_move: Callback | None = None,
        children: ChildrenType = None,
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
        self.data = data
        self.margin = margin or {"top": 20, "right": 20, "left": 20, "bottom": 20}
        self.layout = layout
        self.bar_category_gap = bar_category_gap
        self.bar_gap = bar_gap
        self.bar_size = bar_size
        self.sync_id = sync_id
        self.sync_method = sync_method
        self.on_click = on_click
        self.on_mouse_enter = on_mouse_enter
        self.on_mouse_leave = on_mouse_leave
        self.on_mouse_move = on_mouse_move

        self.add_children(children)

    def render(self) -> dict[str, Any]:
        props: dict[str, Any] = {
            "data": self.data,
            "margin": self.margin,
            "layout": self.layout,
            "bar_category_gap": self.bar_category_gap,
            "bar_gap": self.bar_gap,
            "bar_size": self.bar_size,
            "syncId": self.sync_id,
            "syncMethod": self.sync_method,
            "on_click": serialize_action(self.on_click),
            "on_mouse_enter": serialize_action(self.on_mouse_enter),
            "on_mouse_leave": serialize_action(self.on_mouse_leave),
            "on_mouse_move": serialize_action(self.on_mouse_move),
            **self._serialize_extra_props(),
        }
        if self.class_name:
            props["class_name"] = self.class_name
        return {
            "type": self.component_type,
            "id": self.id,
            "props": props,
            "children": self._render_children(),
        }
