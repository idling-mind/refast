"""Bar chart components."""

from typing import Any, Literal

from refast.components.base import ChildrenType, Component, serialize_action
from refast.components.shadcn.charts.base import SeriesMixin
from refast.context import Callback


class BarChart(Component):
    """
    Bar chart component.

    Example:
        ```python
        BarChart(
            data=data,
            Bar(data_key="items", fill="hsl(var(--chart-1))"),
        )
        ```

    Args:
        data: List of data dictionaries
        margin: Chart margins
        bar_category_gap: Gap between bar categories
        bar_gap: Gap between bars in same category
        bar_size: Default bar size
        layout: Chart layout direction
        stack_offset: Stack offset type
        sync_id: ID for syncing multiple charts
        sync_method: How to sync charts
        reverse_stack_order: Reverse stacking order
        max_bar_size: Maximum bar width
        on_click: Click event handler
        on_mouse_enter: Mouse enter handler
        on_mouse_leave: Mouse leave handler
        on_mouse_move: Mouse move handler
    """

    component_type: str = "BarChart"

    def __init__(
        self,
        data: list[dict[str, Any]],
        margin: dict[str, int] | None = None,
        bar_category_gap: str | int | None = None,
        bar_gap: str | int | None = None,
        bar_size: int | None = None,
        layout: Literal["horizontal", "vertical"] = "horizontal",
        stack_offset: Literal["expand", "none", "wiggle", "silhouette", "sign"] = "none",
        sync_id: str | None = None,
        sync_method: Literal["index", "value"] | None = None,
        reverse_stack_order: bool = False,
        max_bar_size: int | None = None,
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
        self.margin = margin or {"top": 10, "right": 10, "left": 10, "bottom": 0}
        self.bar_category_gap = bar_category_gap
        self.bar_gap = bar_gap
        self.bar_size = bar_size
        self.layout = layout
        self.stack_offset = stack_offset
        self.sync_id = sync_id
        self.sync_method = sync_method
        self.reverse_stack_order = reverse_stack_order
        self.max_bar_size = max_bar_size
        self.on_click = on_click
        self.on_mouse_enter = on_mouse_enter
        self.on_mouse_leave = on_mouse_leave
        self.on_mouse_move = on_mouse_move

        self.add_children(children)

    def render(self) -> dict[str, Any]:
        props: dict[str, Any] = {
            "data": self.data,
            "margin": self.margin,
            "bar_category_gap": self.bar_category_gap,
            "bar_size": self.bar_size,
            "bar_gap": self.bar_gap,
            "layout": self.layout,
            "stackOffset": self.stack_offset,
            "syncId": self.sync_id,
            "syncMethod": self.sync_method,
            "reverseStackOrder": self.reverse_stack_order,
            "maxBarSize": self.max_bar_size,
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


class Bar(SeriesMixin, Component):
    """
    Bar component for BarChart.

    Args:
        data_key: Key from data
        label: Human-readable label for tooltip/legend (used by ChartContainer
            to build config automatically)
        color: Series color. ``None`` = auto-assigned; ``int`` = palette index;
            ``str`` = any CSS color value.
        fill: Fill color. Defaults to ``var(--color-{data_key})``.
        radius: Border radius of bar
        bar_size: Bar size
        bar_gap: Gap between bars
        stack_id: Stack ID for stacked bars
        background: Whether to show background
        x_axis_id: XAxis reference
        y_axis_id: YAxis reference
        min_point_size: Minimum bar height for 0 values
        max_bar_size: Maximum bar size
        name: Name for tooltip/legend
        unit: Unit for tooltip
        legend_type: Legend icon type
        bar_label: Label configuration
        active_bar: Active bar styling
        is_animation_active: Enable animation
        animation_begin: Animation delay (ms)
        animation_duration: Animation duration (ms)
        animation_easing: Easing function
        hide: Hide the bar
    """

    component_type: str = "Bar"

    def __init__(
        self,
        data_key: str,
        label: str | None = None,
        color: str | int | None = None,
        fill: str | None = None,
        radius: int | list[int] = 0,
        bar_size: int | None = None,
        bar_gap: str | int | None = None,
        stack_id: str | None = None,
        background: bool | dict[str, Any] = False,
        x_axis_id: str | int | None = None,
        y_axis_id: str | int | None = None,
        min_point_size: int | None = None,
        max_bar_size: int | None = None,
        name: str | None = None,
        unit: str | None = None,
        legend_type: str | None = None,
        bar_label: bool | dict[str, Any] | None = None,
        active_bar: bool | dict[str, Any] | None = None,
        is_animation_active: bool | Literal["auto"] = "auto",
        animation_begin: int = 0,
        animation_duration: int = 1500,
        animation_easing: str = "ease",
        hide: bool = False,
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
        self.data_key = data_key
        self.label = label
        self.color = color
        self.fill = fill if fill is not None else f"var(--color-{data_key})"
        self.radius = radius
        self.bar_size = bar_size
        self.bar_gap = bar_gap
        self.stack_id = stack_id
        self.background = background
        self.x_axis_id = x_axis_id
        self.y_axis_id = y_axis_id
        self.min_point_size = min_point_size
        self.max_bar_size = max_bar_size
        self.name = name
        self.unit = unit
        self.legend_type = legend_type
        self.bar_label = bar_label
        self.active_bar = active_bar
        self.is_animation_active = is_animation_active
        self.animation_begin = animation_begin
        self.animation_duration = animation_duration
        self.animation_easing = animation_easing
        self.hide = hide

    def render(self) -> dict[str, Any]:
        props: dict[str, Any] = {
            "data_key": self.data_key,
            "fill": self.fill,
            "radius": self.radius,
            "bar_size": self.bar_size,
            "stack_id": self.stack_id,
            "background": self.background,
            "x_axis_id": self.x_axis_id,
            "y_axis_id": self.y_axis_id,
            "minPointSize": self.min_point_size,
            "maxBarSize": self.max_bar_size,
            "name": self.name,
            "unit": self.unit,
            "legend_type": self.legend_type,
            "label": self.bar_label,
            "activeBar": self.active_bar,
            "isAnimationActive": self.is_animation_active,
            "animationBegin": self.animation_begin,
            "animation_duration": self.animation_duration,
            "animationEasing": self.animation_easing,
            "hide": self.hide,
            **self._serialize_extra_props(),
        }
        if self.class_name:
            props["class_name"] = self.class_name
        return {
            "type": self.component_type,
            "id": self.id,
            "props": props,
        }
