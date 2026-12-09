"""Utility and advanced data display components based on shadcn/ui."""

from typing import Any, Literal

from refast.components.base import ChildrenType, Component, ComponentSize, serialize_action
from refast.utils.url import sanitize_url


class Separator(Component):
    """
    A visual separator between content.

    Example:
        ```python
        Column(
            Heading("Title"),
            Separator(),
            Paragraph("Content below separator"),
        )
        ```
    """

    component_type: str = "Separator"

    def __init__(
        self,
        orientation: Literal["horizontal", "vertical"] = "horizontal",
        decorative: bool = True,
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
        self.orientation = orientation
        self.decorative = decorative

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "orientation": self.orientation,
                "decorative": self.decorative,
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": [],
        }


class AspectRatio(Component):
    """
    Displays content within a desired ratio.

    Example:
        ```python
        AspectRatio(
            ratio=16/9,
            children=[Image(src="...", alt="Photo")]
        )
        ```
    """

    component_type: str = "AspectRatio"

    def __init__(
        self,
        ratio: float = 1.0,
        children: ChildrenType = None,
        id: str | None = None,
        class_name: str = "",
        style: dict[str, Any] | None = None,
        parent_style: dict[str, Any] | None = None,
        extra_props: dict[str, Any] | None = None,
    ):
        """
        Args:
            ratio: Desired width-to-height ratio, e.g. ``16/9`` or ``4/3``.
                Defaults to ``1.0`` (square).
            children: Content to constrain inside the ratio box.
            id: Optional unique element ID for targeted updates.
            class_name: Additional Tailwind CSS classes.
        """
        super().__init__(
            id=id,
            class_name=class_name,
            style=style,
            parent_style=parent_style,
            extra_props=extra_props,
        )
        self.ratio = ratio
        self.add_children(children)

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "ratio": self.ratio,
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": self._render_children(),
        }


class ScrollArea(Component):
    """
    A scrollable area with custom scrollbars.

    Example:
        ```python
        ScrollArea(
            class_name="h-72 w-48",
            children=[
                # Long content here
            ]
        )
        ```
    """

    component_type: str = "ScrollArea"

    def __init__(
        self,
        children: ChildrenType = None,
        type: Literal["auto", "always", "scroll", "hover"] = "hover",
        scroll_hide_delay: int = 600,
        dir: Literal["ltr", "rtl"] | None = None,
        stick_to_bottom: bool = False,
        scroll_direction: Literal["both", "vertical", "horizontal"] = "both",
        id: str | None = None,
        class_name: str = "",
        style: dict[str, Any] | None = None,
        parent_style: dict[str, Any] | None = None,
        extra_props: dict[str, Any] | None = None,
    ):
        """
        Args:
            children: Content to render inside the scrollable area.
            type: When the scrollbar is visible — ``"hover"`` (default,
                shows on hover), ``"auto"`` (shows when overflowing),
                ``"always"``, or ``"scroll"`` (shows while scrolling).
            scroll_hide_delay: Milliseconds before the scrollbar hides
                after scrolling stops (``"hover"`` / ``"scroll"`` modes
                only). Defaults to ``600``.
            dir: Reading direction of the scroll area — ``"ltr"`` or
                ``"rtl"``. Defaults to ``None`` (inherits from document).
            stick_to_bottom: When ``True``, automatically scrolls to the
                bottom whenever content changes, unless the user has
                scrolled upwards. Re-sticks when the user scrolls back
                to the bottom. Defaults to ``False``.
            scroll_direction: Scroll direction configuration. Can be
                ``"both"``, ``"vertical"``, or ``"horizontal"``. Defaults
                to ``"both"``.
            id: Optional unique element ID for targeted updates.
            class_name: Additional Tailwind CSS classes.
        """
        super().__init__(
            id=id,
            class_name=class_name,
            style=style,
            parent_style=parent_style,
            extra_props=extra_props,
        )
        self.scroll_type = type
        self.scroll_hide_delay = scroll_hide_delay
        self.dir = dir
        self.stick_to_bottom = stick_to_bottom
        self.scroll_direction = scroll_direction
        self.add_children(children)

    def render(self) -> dict[str, Any]:
        props: dict[str, Any] = {
            "type": self.scroll_type,
            "scroll_hide_delay": self.scroll_hide_delay,
            "stick_to_bottom": self.stick_to_bottom,
            "scroll_direction": self.scroll_direction,
            "class_name": self.class_name,
            **self._serialize_extra_props(),
        }
        if self.dir is not None:
            props["dir"] = self.dir
        return {
            "type": self.component_type,
            "id": self.id,
            "props": props,
            "children": self._render_children(),
        }


class ScrollBar(Component):
    """
    A scrollbar companion for :class:`ScrollArea`.

    Usually you do not need to render this manually — ``ScrollArea`` includes
    both vertical and horizontal scrollbars automatically.

    Example:
        ```python
        ScrollBar(orientation="horizontal")
        ```

    Args:
        orientation: Scrollbar axis — ``"vertical"`` (default) or
            ``"horizontal"``.
        id: Optional unique element ID for targeted updates.
        class_name: Additional Tailwind CSS classes.
    """

    component_type: str = "ScrollBar"

    def __init__(
        self,
        orientation: Literal["horizontal", "vertical"] = "vertical",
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
        self.orientation = orientation

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "orientation": self.orientation,
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": [],
        }


class Collapsible(Component):
    """
    A component that expands/collapses content.

    Example:
        ```python
        Collapsible(
            children=[
                CollapsibleTrigger(Button("Toggle")),
                CollapsibleContent(
                    Paragraph("This content can be collapsed."),
                ),
            ]
        )
        ```
    """

    component_type: str = "Collapsible"

    def __init__(
        self,
        open: bool | None = None,
        default_open: bool = False,
        on_open_change: Any = None,
        disabled: bool = False,
        children: ChildrenType = None,
        id: str | None = None,
        class_name: str = "",
        style: dict[str, Any] | None = None,
        parent_style: dict[str, Any] | None = None,
        extra_props: dict[str, Any] | None = None,
    ):
        """
        Args:
            open: Controlled open state. When set, the component is fully
                controlled; omit to use uncontrolled behaviour.
            default_open: Initial open state for uncontrolled usage.
                Defaults to ``False``.
            on_open_change: Callback fired when the open state changes.
            disabled: When ``True`` the collapsible cannot be toggled.
                Defaults to ``False``.
            children: Typically a :class:`CollapsibleTrigger` followed by
                a :class:`CollapsibleContent`.
            id: Optional unique element ID for targeted updates.
            class_name: Additional Tailwind CSS classes.
        """
        super().__init__(
            id=id,
            class_name=class_name,
            style=style,
            parent_style=parent_style,
            extra_props=extra_props,
        )
        self.open = open
        self.default_open = default_open
        self.on_open_change = on_open_change
        self.disabled = disabled
        self.add_children(children)

    def render(self) -> dict[str, Any]:
        props = {
            "default_open": self.default_open,
            "disabled": self.disabled,
            "class_name": self.class_name,
            **self._serialize_extra_props(),
        }

        if self.open is not None:
            props["open"] = self.open
        if self.on_open_change:
            props["on_open_change"] = serialize_action(self.on_open_change)

        return {
            "type": self.component_type,
            "id": self.id,
            "props": props,
            "children": self._render_children(),
        }


class CollapsibleTrigger(Component):
    """
    The toggle trigger for a :class:`Collapsible`.

    Wrap your trigger control (e.g. a ``Button``) inside this component.

    Example:
        ```python
        CollapsibleTrigger(Button("Toggle section"))
        ```

    Args:
        children: The interactive element that triggers open/close.
        as_child: When ``True`` (default) the trigger merges its props
            onto its single child element (Radix ``asChild`` pattern).
        id: Optional unique element ID for targeted updates.
        class_name: Additional Tailwind CSS classes.
    """

    component_type: str = "CollapsibleTrigger"

    def __init__(
        self,
        children: ChildrenType = None,
        as_child: bool = True,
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
        self.as_child = as_child
        self.add_children(children)

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "as_child": self.as_child,
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": self._render_children(),
        }


class CollapsibleContent(Component):
    """
    The collapsible area inside a :class:`Collapsible`.

    Content animates open and closed. Place any components you want to
    hide/show inside this wrapper.

    Example:
        ```python
        CollapsibleContent(
            children=[Paragraph("Hidden by default.")]
        )
        ```

    Args:
        children: Components to show when the collapsible is open.
        id: Optional unique element ID for targeted updates.
        class_name: Additional Tailwind CSS classes.
    """

    component_type: str = "CollapsibleContent"

    def __init__(
        self,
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
        self.add_children(children)

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": self._render_children(),
        }


class Carousel(Component):
    """
    A carousel with motion and swipe gestures.

    Example:
        ```python
        Carousel(
            children=[
                CarouselContent(
                    CarouselItem(Card(...)),
                    CarouselItem(Card(...)),
                ),
                CarouselPrevious(),
                CarouselNext(),
            ]
        )
        ```
    """

    component_type: str = "Carousel"

    def __init__(
        self,
        children: ChildrenType = None,
        orientation: Literal["horizontal", "vertical"] = "horizontal",
        loop: bool = False,
        opts: dict[str, Any] | None = None,
        id: str | None = None,
        class_name: str = "",
        style: dict[str, Any] | None = None,
        parent_style: dict[str, Any] | None = None,
        extra_props: dict[str, Any] | None = None,
    ):
        """
        Args:
            children: Typically :class:`CarouselContent`, :class:`CarouselPrevious`,
                and :class:`CarouselNext`.
            orientation: Scroll axis — ``"horizontal"`` (default) or
                ``"vertical"``.
            loop: Whether the carousel should wrap around continuously.
            opts: Embla Carousel options dict (e.g.
                ``{"loop": True, "align": "start"}``).
            id: Optional unique element ID for targeted updates.
            class_name: Additional Tailwind CSS classes.
        """
        super().__init__(
            id=id,
            class_name=class_name,
            style=style,
            parent_style=parent_style,
            extra_props=extra_props,
        )
        self.orientation = orientation
        self.loop = loop
        self.opts = opts or {}
        self.add_children(children)

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "orientation": self.orientation,
                "loop": self.loop,
                "opts": self.opts,
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": self._render_children(),
        }


class CarouselContent(Component):
    """
    The scrollable slide container inside a :class:`Carousel`.

    Wrap :class:`CarouselItem` components inside this element.

    Example:
        ```python
        CarouselContent(
            children=[CarouselItem(Card(...)) for card in cards]
        )
        ```

    Args:
        children: :class:`CarouselItem` components.
        id: Optional unique element ID for targeted updates.
        class_name: Additional Tailwind CSS classes.
    """

    component_type: str = "CarouselContent"

    def __init__(
        self,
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
        self.add_children(children)

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": self._render_children(),
        }


class CarouselItem(Component):
    """
    A single slide inside a :class:`CarouselContent`.

    Example:
        ```python
        CarouselItem(children=[Card(title="Slide 1")])
        ```

    Args:
        children: Content to display in this slide.
        id: Optional unique element ID for targeted updates.
        class_name: Additional Tailwind CSS classes.
    """

    component_type: str = "CarouselItem"

    def __init__(
        self,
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
        self.add_children(children)

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": self._render_children(),
        }


class CarouselPrevious(Component):
    """
    The "previous slide" navigation button for a :class:`Carousel`.

    Place this as a direct child of :class:`Carousel` (outside
    :class:`CarouselContent`).

    Example:
        ```python
        CarouselPrevious()
        ```

    Args:
        id: Optional unique element ID for targeted updates.
        class_name: Additional Tailwind CSS classes.
    """

    component_type: str = "CarouselPrevious"

    def __init__(
        self,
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
        self.on_click = on_click

    def render(self) -> dict[str, Any]:
        props: dict[str, Any] = {
            "class_name": self.class_name,
            **self._serialize_extra_props(),
        }
        if self.on_click:
            props["on_click"] = serialize_action(self.on_click)
        return {
            "type": self.component_type,
            "id": self.id,
            "props": props,
            "children": [],
        }


class CarouselNext(Component):
    """
    The "next slide" navigation button for a :class:`Carousel`.

    Place this as a direct child of :class:`Carousel` (outside
    :class:`CarouselContent`).

    Example:
        ```python
        CarouselNext()
        ```

    Args:
        id: Optional unique element ID for targeted updates.
        class_name: Additional Tailwind CSS classes.
    """

    component_type: str = "CarouselNext"

    def __init__(
        self,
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
        self.on_click = on_click

    def render(self) -> dict[str, Any]:
        props: dict[str, Any] = {
            "class_name": self.class_name,
            **self._serialize_extra_props(),
        }
        if self.on_click:
            props["on_click"] = serialize_action(self.on_click)
        return {
            "type": self.component_type,
            "id": self.id,
            "props": props,
            "children": [],
        }


class ResizablePanelGroup(Component):
    """
    A resizable panel group.

    Example:
        ```python
        ResizablePanelGroup(
            direction="horizontal",
            children=[
                ResizablePanel(default_size=50, children=[Paragraph("One")]),
                ResizableHandle(),
                ResizablePanel(default_size=50, children=[Paragraph("Two")]),
            ]
        )
        ```
    """

    component_type: str = "ResizablePanelGroup"

    def __init__(
        self,
        direction: Literal["horizontal", "vertical"] = "horizontal",
        children: ChildrenType = None,
        on_layout: Any = None,
        id: str | None = None,
        class_name: str = "",
        style: dict[str, Any] | None = None,
        parent_style: dict[str, Any] | None = None,
        extra_props: dict[str, Any] | None = None,
    ):
        """
        Args:
            direction: Split orientation — ``"horizontal"`` (default, panels
                side by side) or ``"vertical"`` (panels stacked).
            children: Alternating :class:`ResizablePanel` and
                :class:`ResizableHandle` components.
            on_layout: Callback fired with the new panel sizes array whenever
                a resize occurs.
            id: Optional unique element ID for targeted updates.
            class_name: Additional Tailwind CSS classes.
        """
        super().__init__(
            id=id,
            class_name=class_name,
            style=style,
            parent_style=parent_style,
            extra_props=extra_props,
        )
        self.direction = direction
        self.on_layout = on_layout
        self.add_children(children)

    def render(self) -> dict[str, Any]:
        props = {
            "direction": self.direction,
            "class_name": self.class_name,
            **self._serialize_extra_props(),
        }

        if self.on_layout:
            props["on_layout"] = serialize_action(self.on_layout)

        return {
            "type": self.component_type,
            "id": self.id,
            "props": props,
            "children": self._render_children(),
        }


class ResizablePanel(Component):
    """
    A single panel inside a :class:`ResizablePanelGroup`.

    Example:
        ```python
        ResizablePanel(
            default_size=50,
            min_size=20,
            children=[Paragraph("Panel content")],
        )
        ```

    Args:
        default_size: Initial size as a percentage of the group (0–100).
            Defaults to ``50``.
        min_size: Minimum size percentage. ``None`` means no minimum.
        max_size: Maximum size percentage. ``None`` means no maximum.
        collapsible: When ``True`` the panel can be fully collapsed by
            dragging past ``min_size``. Defaults to ``False``.
        collapsed_size: Size percentage when fully collapsed (requires
            ``collapsible=True``).
        on_collapse: Callback fired when the panel collapses.
        on_expand: Callback fired when the panel expands from collapse.
        on_resize: Callback fired with the new size on every resize.
        children: Content to render inside the panel.
        id: Optional unique element ID for targeted updates.
        class_name: Additional Tailwind CSS classes.
    """

    component_type: str = "ResizablePanel"

    def __init__(
        self,
        default_size: float = 50,
        min_size: float | None = None,
        max_size: float | None = None,
        collapsible: bool = False,
        collapsed_size: float | None = None,
        on_collapse: Any = None,
        on_expand: Any = None,
        on_resize: Any = None,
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
        self.default_size = default_size
        self.min_size = min_size
        self.max_size = max_size
        self.collapsible = collapsible
        self.collapsed_size = collapsed_size
        self.on_collapse = on_collapse
        self.on_expand = on_expand
        self.on_resize = on_resize
        self.add_children(children)

    def render(self) -> dict[str, Any]:
        props = {
            "default_size": self.default_size,
            "min_size": self.min_size,
            "max_size": self.max_size,
            "collapsible": self.collapsible,
            "collapsed_size": self.collapsed_size,
            "class_name": self.class_name,
            **self._serialize_extra_props(),
        }

        if self.on_collapse:
            props["on_collapse"] = serialize_action(self.on_collapse)
        if self.on_expand:
            props["on_expand"] = serialize_action(self.on_expand)
        if self.on_resize:
            props["on_resize"] = serialize_action(self.on_resize)

        return {
            "type": self.component_type,
            "id": self.id,
            "props": props,
            "children": self._render_children(),
        }


class ResizableHandle(Component):
    """
    A drag handle between two :class:`ResizablePanel` components.

    Place this between panels inside a :class:`ResizablePanelGroup`.

    Example:
        ```python
        ResizableHandle(with_handle=True)  # shows a grip icon
        ```

    Args:
        with_handle: When ``True`` renders a visible grip icon on the
            handle bar. Defaults to ``False``.
        id: Optional unique element ID for targeted updates.
        class_name: Additional Tailwind CSS classes.
    """

    component_type: str = "ResizableHandle"

    def __init__(
        self,
        with_handle: bool = False,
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
        self.with_handle = with_handle

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "with_handle": self.with_handle,
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": [],
        }


class Toaster(Component):
    """
    Toast notification container using Sonner.

    This component renders the Sonner Toaster which displays all toast notifications.
    Place this component once in your layout (typically at the root).

    Args:
        position: Where toasts appear - "top-left", "top-center", "top-right",
                 "bottom-left", "bottom-center", "bottom-right"
        expand: Whether toasts are expanded by default on hover
        duration: Default duration in ms for all toasts (default: 4000)
        visible_toasts: Maximum number of visible toasts at once (default: 3)
        close_button: Whether to show close button on toasts
        rich_colors: Whether to use rich colors for variants
        theme: Color theme - "light", "dark", or "system"
        offset: Offset from the edge of the screen (px or CSS value)
        gap: Gap between toasts in pixels (default: 14)
        dir: Text direction - "ltr", "rtl", or "auto"
        hotkey: Keyboard shortcut to focus toasts (default: Alt+T)
        invert: Whether to invert default colors

    Example:
        ```python
        # Basic usage in layout
        Container(
            children=[
                # Your app content
                Toaster(position="bottom-right", rich_colors=True)
            ]
        )

        # Customized toaster
        Toaster(
            position="top-center",
            expand=True,
            visible_toasts=5,
            close_button=True,
            theme="dark"
        )
        ```
    """

    component_type: str = "Toaster"

    def __init__(
        self,
        position: Literal[
            "top-left", "top-center", "top-right", "bottom-left", "bottom-center", "bottom-right"
        ] = "bottom-right",
        expand: bool = False,
        duration: int = 4000,
        visible_toasts: int = 3,
        close_button: bool = False,
        rich_colors: bool = False,
        theme: Literal["light", "dark", "system"] = "system",
        offset: str | int | None = None,
        gap: int = 14,
        dir: Literal["ltr", "rtl", "auto"] = "auto",
        hotkey: list[str] | None = None,
        invert: bool = False,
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
        self.position = position
        self.expand = expand
        self.duration = duration
        self.visible_toasts = visible_toasts
        self.close_button = close_button
        self.rich_colors = rich_colors
        self.theme = theme
        self.offset = offset
        self.gap = gap
        self.dir = dir
        self.hotkey = hotkey or ["altKey", "KeyT"]
        self.invert = invert

    def render(self) -> dict[str, Any]:
        props: dict[str, Any] = {
            "position": self.position,
            "expand": self.expand,
            "duration": self.duration,
            "visible_toasts": self.visible_toasts,
            "close_button": self.close_button,
            "rich_colors": self.rich_colors,
            "theme": self.theme,
            "gap": self.gap,
            "dir": self.dir,
            "hotkey": self.hotkey,
            "invert": self.invert,
            "class_name": self.class_name,
            **self._serialize_extra_props(),
        }

        # Only include offset if set
        if self.offset is not None:
            props["offset"] = self.offset

        return {
            "type": self.component_type,
            "id": self.id,
            "props": props,
            "children": [],
        }


class Empty(Component):
    """
    An empty state component.

    Example:
        ```python
        Empty(
            icon="Inbox",
            title="No messages",
            description="You don't have any messages yet.",
            action=Button("Send a message"),
        )
        ```
    """

    component_type: str = "Empty"

    def __init__(
        self,
        icon: str | None = None,
        title: str = "",
        description: str = "",
        action: "Component | None" = None,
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
        self.icon = icon
        self.title = title
        self.description = description
        self.action = action

    def _traversal_children(self) -> list[Component]:
        """Include ``action`` in tree traversal when present."""
        children = super()._traversal_children()
        if isinstance(self.action, Component):
            children.append(self.action)
        return children

    def render(self) -> dict[str, Any]:
        children = []
        if self.action is not None:
            children.append(
                self._render_component(self.action)
                if isinstance(self.action, Component)
                else self.action
            )
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "icon": self.icon,
                "title": self.title,
                "description": self.description,
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": children,
        }


class Kbd(Component):
    """
    Keyboard key display.

    Example:
        ```python
        Paragraph("Press ", Kbd("⌘"), " + ", Kbd("K"), " to open command menu.")
        ```
    """

    component_type: str = "Kbd"

    def __init__(
        self,
        key: str,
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
        self.key = key

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": [self.key],
        }


class LoadingOverlay(Component):
    """
    Global loading state overlay.

    Example:
        ```python
        LoadingOverlay(
            loading=ctx.state.is_loading,
            text="Loading...",
        )
        ```
    """

    component_type: str = "LoadingOverlay"

    def __init__(
        self,
        loading: bool = False,
        text: str = "Loading...",
        blur: bool = True,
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
        self.loading = loading
        self.text = text
        self.blur = blur

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "loading": self.loading,
                "text": self.text,
                "blur": self.blur,
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": [],
        }


class ThemeSwitcher(Component):
    """
    Theme switcher component for toggling between light and dark themes.

    This component provides a button to switch between light and dark themes.
    It supports system theme detection and persistence via localStorage.

    Example:
        ```python
        # Basic usage with default themes
        ThemeSwitcher()

        # With specific default theme
        ThemeSwitcher(default_theme="dark")

        # With callback for theme changes
        ThemeSwitcher(
            on_change=ctx.callback(handle_theme_change),
        )

        # With custom storage key
        ThemeSwitcher(storage_key="my-app-theme")
        ```

    Args:
        default_theme: Default theme to use if no preference is stored.
            One of "light", "dark", or "system". Defaults to "system".
        storage_key: LocalStorage key for persisting theme preference.
            Defaults to "refast-theme".
        show_system_option: Whether to show the system option in dropdown mode.
            Defaults to True.
        mode: Display mode - "toggle" for simple switch, "dropdown" for menu.
            Defaults to "toggle".
        on_change: Callback fired when theme changes. Receives the new theme value.
        variant: Visual style variant. One of "default", "secondary", "destructive", "outline",
            or "ghost". Defaults to "ghost".
        size: Button size. One of "xs", "sm", "md", "lg", or "xl".
            Defaults to "md".
    """

    component_type: str = "ThemeSwitcher"

    def __init__(
        self,
        default_theme: Literal["light", "dark", "system"] = "system",
        storage_key: str = "refast-theme",
        show_system_option: bool = True,
        mode: Literal["toggle", "dropdown"] = "toggle",
        on_change: Any = None,
        variant: Literal["default", "secondary", "destructive", "outline", "ghost"] = "ghost",
        size: ComponentSize = "md",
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
        self.default_theme = default_theme
        self.storage_key = storage_key
        self.show_system_option = show_system_option
        self.mode = mode
        self.on_change = on_change
        self.variant = variant
        self.size = size

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "default_theme": self.default_theme,
                "storage_key": self.storage_key,
                "show_system_option": self.show_system_option,
                "mode": self.mode,
                "on_change": serialize_action(self.on_change),
                "variant": self.variant,
                "size": self.size,
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": [],
        }


class Iframe(Component):
    """
    An Iframe component for embedding external web pages or HTML content.

    Example:
        ```python
        Iframe(
            src="https://example.com",
            title="Embedded Website",
            width="100%",
            height="500px",
        )
        ```

    Args:
        src: The URL of the page to embed.
        srcdoc: Inline HTML to embed (takes precedence over src).
        title: Title of the iframe (important for accessibility).
        name: Name of the iframe.
        allow: Allowed feature policy behaviors (e.g. "geolocation; microphone").
        sandbox: Sandbox restrictions (e.g. "allow-scripts allow-same-origin").
        referrer_policy: Referrer policy for loading the iframe.
        loading: Browser loading strategy: "lazy" or "eager". Defaults to "lazy".
        width: Width of the iframe (number in pixels or CSS string).
        height: Height of the iframe (number in pixels or CSS string).
    """

    component_type: str = "Iframe"

    def __init__(
        self,
        src: str | None = None,
        srcdoc: str | None = None,
        title: str | None = None,
        name: str | None = None,
        allow: str | None = None,
        sandbox: str | None = "allow-scripts",
        allow_unsafe_srcdoc: bool = False,
        referrer_policy: str | None = None,
        loading: Literal["lazy", "eager"] = "lazy",
        width: int | str | None = None,
        height: int | str | None = None,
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
        if src is not None:
            safe_src = sanitize_url(src, allow_mailto=False, allow_tel=False)
            if safe_src is None or safe_src.startswith("//"):
                raise ValueError(f"Unsafe or invalid Iframe src URL: {src!r}")
            src = safe_src
        self.src = src
        self.srcdoc = srcdoc
        self.title = title
        self.name = name
        self.allow = allow
        self.sandbox = sandbox
        self.allow_unsafe_srcdoc = allow_unsafe_srcdoc
        self.referrer_policy = referrer_policy
        self.loading = loading
        self.width = width
        self.height = height

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "src": self.src,
                "srcdoc": self.srcdoc,
                "title": self.title,
                "name": self.name,
                "allow": self.allow,
                "sandbox": self.sandbox,
                "allow_unsafe_srcdoc": self.allow_unsafe_srcdoc,
                "referrer_policy": self.referrer_policy,
                "loading": self.loading,
                "width": self.width,
                "height": self.height,
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": [],
        }
