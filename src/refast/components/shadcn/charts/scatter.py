"""Scatter chart components."""

from typing import Any, Literal

from refast.components.base import ChildrenType, Component, serialize_action
from refast.components.shadcn.charts.base import SeriesMixin
from refast.context import Callback


class ScatterChart(Component):
    """
    Scatter chart component for 2D/3D scatter plots.

    Example:
        ```python
        ScatterChart(
            data=data,
            Scatter(data_key="value", fill="hsl(var(--chart-1))"),
            XAxis(data_key="x", type="number"),
            YAxis(data_key="y", type="number"),
        )
        ```

    Args:
        data: List of data dictionaries (optional, can be set on Scatter)
        margin: Chart margins
        layout: Chart layout direction
        sync_id: ID for syncing multiple charts
        sync_method: How to sync charts
        on_click: Click event handler
        on_mouse_enter: Mouse enter handler
        on_mouse_leave: Mouse leave handler
        on_mouse_move: Mouse move handler
    """

    component_type: str = "ScatterChart"

    def __init__(
        self,
        children: ChildrenType = None,
        data: list[dict[str, Any]] | None = None,
        margin: dict[str, int] | None = None,
        layout: Literal["horizontal", "vertical"] = "horizontal",
        sync_id: str | None = None,
        sync_method: Literal["index", "value"] | None = None,
        on_click: Callback | None = None,
        on_mouse_enter: Callback | None = None,
        on_mouse_leave: Callback | None = None,
        on_mouse_move: Callback | None = None,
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


class Scatter(SeriesMixin, Component):
    """
    Scatter component for ScatterChart.

    Args:
        data: Scatter data points
        data_key: Data key for values
        label: Human-readable label for tooltip/legend (used by ChartContainer
            to build config automatically)
        color: Series color. ``None`` = auto-assigned; ``int`` = palette index;
            ``str`` = any CSS color value.
        x_axis_id: XAxis reference
        y_axis_id: YAxis reference
        z_axis_id: ZAxis reference (for size)
        line: Connecting line configuration
        line_type: Line type
        line_joint_type: Line curve type
        shape: Point shape ("circle", "cross", "diamond", "square", "star",
               "triangle", "wye")
        active_shape: Active shape configuration
        legend_type: Legend icon type
        name: Series name for tooltip/legend. Also used to derive the config key.
        fill: Fill color. Defaults to ``var(--color-{series_key})``.
        scatter_label: Label configuration
        is_animation_active: Enable animation
        animation_begin: Animation delay (ms)
        animation_duration: Animation duration (ms)
        animation_easing: Easing function
        hide: Hide the scatter
    """

    component_type: str = "Scatter"

    def __init__(
        self,
        data: list[dict[str, Any]] | None = None,
        data_key: str | None = None,
        label: str | None = None,
        color: str | int | None = None,
        x_axis_id: str | int | None = None,
        y_axis_id: str | int | None = None,
        z_axis_id: str | int | None = None,
        line: bool | dict[str, Any] = False,
        line_type: Literal["joint", "fitting"] = "joint",
        line_joint_type: str = "linear",
        shape: str = "circle",
        active_shape: dict[str, Any] | None = None,
        legend_type: str | None = None,
        name: str | None = None,
        fill: str | None = None,
        scatter_label: bool | dict[str, Any] | None = None,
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
        self.data = data
        self.data_key = data_key
        self.label = label
        self.color = color
        self.name = name
        self.fill = fill if fill is not None else f"var(--color-{self.series_key})"
        self.x_axis_id = x_axis_id
        self.y_axis_id = y_axis_id
        self.z_axis_id = z_axis_id
        self.line = line
        self.line_type = line_type
        self.line_joint_type = line_joint_type
        self.shape = shape
        self.active_shape = active_shape
        self.legend_type = legend_type
        self.scatter_label = scatter_label
        self.is_animation_active = is_animation_active
        self.animation_begin = animation_begin
        self.animation_duration = animation_duration
        self.animation_easing = animation_easing
        self.hide = hide

    @property
    def series_key(self) -> str:
        """Derive config key from name (normalized) or data_key."""
        if self.name:
            return self.name.lower().replace(" ", "_").replace("-", "_")
        if self.data_key:
            return self.data_key
        return str(self.id)

    def render(self) -> dict[str, Any]:
        # Inject the series fill into each data point so that the tooltip
        # indicator dot can pick up item.payload?.fill. Recharts v3 explicitly
        # erases color/fill from scatter tooltip dimension entries, so the only
        # reliable source is the data-point payload itself.
        data_with_fill = (
            [{**item, "fill": self.fill} for item in self.data] if self.data is not None else None
        )
        props: dict[str, Any] = {
            "data": data_with_fill,
            "data_key": self.data_key,
            "x_axis_id": self.x_axis_id,
            "y_axis_id": self.y_axis_id,
            "zAxisId": self.z_axis_id,
            "line": self.line,
            "lineType": self.line_type,
            "lineJointType": self.line_joint_type,
            "shape": self.shape,
            "activeShape": self.active_shape,
            "legend_type": self.legend_type,
            "name": self.name,
            "fill": self.fill,
            "label": self.scatter_label,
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


class ZAxis(Component):
    """
    Z-axis component for ScatterChart (controls point size).

    Args:
        z_axis_id: Unique axis ID
        data_key: Data key for Z values
        type: Axis type
        name: Axis name
        unit: Unit string
        range: Size range [min, max]
        scale: Scale type
        domain: Domain values
    """

    component_type: str = "ZAxis"

    def __init__(
        self,
        z_axis_id: str | int | None = None,
        data_key: str | None = None,
        type: Literal["number", "category"] = "number",
        name: str | None = None,
        unit: str | None = None,
        range: list[int] | None = None,
        scale: str = "auto",
        domain: list[Any] | None = None,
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
        self.z_axis_id = z_axis_id
        self.data_key = data_key
        self.type = type
        self.name = name
        self.unit = unit
        self.range = range or [60, 400]
        self.scale = scale
        self.domain = domain

    def render(self) -> dict[str, Any]:
        props: dict[str, Any] = {
            "zAxisId": self.z_axis_id,
            "data_key": self.data_key,
            "type": self.type,
            "name": self.name,
            "unit": self.unit,
            "range": self.range,
            "scale": self.scale,
            "domain": self.domain,
            **self._serialize_extra_props(),
        }
        if self.class_name:
            props["class_name"] = self.class_name
        return {
            "type": self.component_type,
            "id": self.id,
            "props": props,
        }
