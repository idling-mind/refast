"""Radial chart components."""

from typing import Any

from refast.components.base import ChildrenType, Component


class RadialBarChart(Component):
    """
    Radial bar chart component.

    Example:
        ```python
        RadialBarChart(
            data=data,
            inner_radius="10%",
            outer_radius="80%",
            RadialBar(background=True, data_key="uv"),
        )
        ```
    """

    component_type: str = "RadialBarChart"

    def __init__(
        self,
        data: list[dict[str, Any]],
        margin: dict[str, int] | None = None,
        cx: str | int = "50%",
        cy: str | int = "50%",
        inner_radius: int | str = "10%",
        outer_radius: int | str = "80%",
        bar_size: int | None = None,
        start_angle: int = 90,
        end_angle: int = -270,
        name_key: str | None = None,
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
        # Auto-inject fill colors by index when data items have no fill
        processed = data
        if processed and not any("fill" in item for item in processed):
            processed = [
                {**item, "fill": f"hsl(var(--chart-{(i % 8) + 1}))"}
                for i, item in enumerate(processed)
            ]
        # Remap name_key → "name" so Recharts legend/tooltip can read entry.name
        if name_key and name_key != "name":
            processed = [{**item, "name": item[name_key]} for item in processed]
        self.data = processed
        self.margin = margin or {"top": 0, "right": 0, "left": 0, "bottom": 0}
        self.cx = cx
        self.cy = cy
        self.inner_radius = inner_radius
        self.outer_radius = outer_radius
        self.bar_size = bar_size
        self.start_angle = start_angle
        self.end_angle = end_angle

        self.add_children(children)

    def render(self) -> dict[str, Any]:
        props: dict[str, Any] = {
            "data": self.data,
            "margin": self.margin,
            "cx": self.cx,
            "cy": self.cy,
            "inner_radius": self.inner_radius,
            "outer_radius": self.outer_radius,
            "bar_size": self.bar_size,
            "start_angle": self.start_angle,
            "end_angle": self.end_angle,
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


class RadialBar(Component):
    """
    Radial bar component for RadialBarChart.

    Args:
        data_key: Key from data
        min_angle: Minimum angle
        background: Whether to show background track
        label: Label configuration
        corner_radius: Corner radius
    """

    component_type: str = "RadialBar"

    def __init__(
        self,
        data_key: str,
        min_angle: int = 0,
        background: bool | dict[str, Any] = False,
        label: bool | dict[str, Any] | None = None,
        corner_radius: int | str | None = None,
        fill: str = "hsl(var(--chart-1))",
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
        self.data_key = data_key
        self.min_angle = min_angle
        self.background = background
        self.label = label
        self.corner_radius = corner_radius
        self.fill = fill
        self.add_children(children)

    def render(self) -> dict[str, Any]:
        props: dict[str, Any] = {
            "data_key": self.data_key,
            "minAngle": self.min_angle,
            "background": self.background,
            "label": self.label,
            "cornerRadius": self.corner_radius,
            "fill": self.fill,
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
