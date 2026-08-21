"""Component Showcase - Demonstrates all Stage 9 Radix UI Components.

This example demonstrates:
- Controls: Switch, Slider, Toggle, Calendar, DatePicker, Combobox
- Navigation: Breadcrumb, Tabs, Pagination, Menubar
- Overlays: Dialog, Sheet, Drawer, Popover, HoverCard
- Utility: Separator, AspectRatio, ScrollArea, Collapsible, Carousel
- New: Image, Markdown, CheckboxGroup, RadioGroup
"""

from textwrap import dedent

from fastapi import FastAPI

from refast import Context, RefastApp
from refast.components import (
    Accordion,
    AccordionContent,
    AccordionItem,
    AccordionTrigger,
    AspectRatio,
    Avatar,
    # Feedback
    Badge,
    BlockQuote,
    # Navigation
    Breadcrumb,
    BreadcrumbItem,
    BreadcrumbLink,
    BreadcrumbList,
    BreadcrumbPage,
    BreadcrumbSeparator,
    Button,
    ButtonGroup,
    ButtonGroupSeparator,
    ButtonGroupText,
    Calendar,
    Card,
    CardContent,
    CardDescription,
    CardHeader,
    CardTitle,
    Checkbox,
    CheckboxGroup,
    Code,
    Collapsible,
    CollapsibleContent,
    CollapsibleTrigger,
    Column,
    Combobox,
    Container,
    DatePicker,
    # Overlays
    Dialog,
    DialogAction,
    DialogCancel,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    DialogTrigger,
    Drawer,
    DrawerContent,
    DrawerDescription,
    DrawerHeader,
    DrawerTitle,
    DrawerTrigger,
    HoverCard,
    HoverCardContent,
    HoverCardTrigger,
    Icon,
    Image,
    Input,
    InputWrapper,
    Label,
    Markdown,
    Pagination,
    PaginationContent,
    PaginationEllipsis,
    PaginationItem,
    PaginationLink,
    PaginationNext,
    PaginationPrevious,
    Popover,
    PopoverContent,
    PopoverTrigger,
    Radio,
    RadioGroup,
    ResizableHandle,
    ResizablePanel,
    ResizablePanelGroup,
    Row,
    ScrollArea,
    # Utility
    Separator,
    Sheet,
    SheetContent,
    SheetDescription,
    SheetHeader,
    SheetTitle,
    SheetTrigger,
    Slider,
    # Controls
    Switch,
    TabItem,
    Tabs,
    Text,
    ThemeSwitcher,
    ToggleGroup,
    ToggleGroupItem,
)
from refast.components.shadcn import KeyboardShortcut
from refast.components.shadcn.input import Textarea

# Create the Refast app
ui = RefastApp(title="Component Showcase")


# Generic callback
async def generic_callback(ctx: Context, msg=""):
    await ctx.show_toast(msg, variant="info")

# Callback handlers
async def on_switch_change(ctx: Context):
    """Handle switch toggle."""
    print("Switch changed", ctx.event_data)
    await ctx.update_text("switch-status", "ON" if ctx.event_data.get("value", False) else "OFF")


async def on_calendar_select(ctx: Context):
    """Handle calendar selection."""
    print("Calendar select event:", ctx.event_data)
    date_str = ctx.event_data.get("value") if isinstance(ctx.event_data, dict) else None
    if date_str:
        try:
            from datetime import datetime
            # Remove any timezone suffixes ('Z' or '+HH:MM') to parse as a timezone-unaware datetime object
            naive_dt = datetime.fromisoformat(date_str.replace("Z", "").split("+")[0])
            display_date = naive_dt.date().isoformat()
            await ctx.show_toast(f"Date selected: {display_date}", variant="success")
        except Exception:
            await ctx.show_toast(f"Date selected: {date_str}", variant="success")
    else:
        await ctx.show_toast("No date selected", variant="info")


async def on_slider_change(ctx: Context):
    """Handle slider change."""
    print(ctx.event_data)
    value = ctx.event_data[0] if isinstance(ctx.event_data, list) else ctx.event_data
    ctx.state.set("volume", value)


async def on_toggle_change(ctx: Context):
    """Handle text formatting toggle."""
    # event_data is now {"bold": True, "italic": False, ...}
    print(ctx.event_data)
    formats = ctx.event_data
    active = [k for k, v in formats.items() if v]
    msg = f"Active formats: {', '.join(active)}" if active else "No formats active"
    await ctx.show_toast(msg, variant="info")


async def on_accordion_change(ctx: Context):
    """Handle accordion value change and update status text."""
    value = ctx.event_data.get("value", "")
    if isinstance(value, list):
        display = ", ".join(value)
    else:
        display = value or "None"
    await ctx.update_text("accordion-status", f"Open: {display}")


async def on_checkbox_group_change(ctx: Context):
    """Handle checkbox group selection change."""
    selected = ctx.event_data["value"] if isinstance(ctx.event_data, dict) else []
    ctx.state.set("selected_toppings", selected)
    if selected:
        await ctx.show_toast(f"Selected toppings: {', '.join(selected)}", variant="info")
    else:
        await ctx.show_toast("No toppings selected", variant="info")


async def on_radio_group_change(ctx: Context):
    """Handle radio group selection change."""
    print(ctx.event_data)
    selected = ctx.event_data["value"] if isinstance(ctx.event_data, dict) else ""
    ctx.state.set("selected_size", selected)
    await ctx.show_toast(f"Selected size: {selected}", variant="info")


async def on_plan_select(ctx: Context):
    """Handle card radio group plan selection."""
    selected = ctx.event_data["value"] if isinstance(ctx.event_data, dict) else ""
    ctx.state.set("selected_plan", selected)
    await ctx.show_toast(f"Plan selected: {selected.title()}", variant="success")


async def dropdown_select(ctx: Context):
    """Handle dropdown selection."""
    print(ctx.event_data)
    if "value" in ctx.event_data:
        selection = ctx.event_data.get("value", "")
    else:
        selection = ", ".join(ctx.event_data)
    await ctx.show_toast(f"Selected: {selection}", variant="info")


async def on_page_change(ctx: Context, page: int):
    """Handle pagination."""
    print(f"Page changed to {page}")
    ctx.state.set("current_page", page)
    # Re-render pagination to update active state
    await ctx.replace("pagination", render_pagination(ctx, page))


def render_pagination(ctx: Context, current_page: int):
    """Render the pagination component."""
    return Pagination(
        id="pagination",
        children=[
            PaginationContent(
                children=[
                    PaginationItem(
                        children=[
                            PaginationPrevious(
                                href="#",
                                on_click=ctx.callback(
                                    on_page_change, page=current_page - 1 if current_page > 1 else 1
                                ),
                            )
                        ]
                    ),
                    PaginationItem(
                        children=[
                            PaginationLink(
                                label="1",
                                href="#",
                                active=(current_page == 1),
                                on_click=ctx.callback(on_page_change, page=1),
                            )
                        ]
                    ),
                    PaginationItem(
                        children=[
                            PaginationLink(
                                label="2",
                                href="#",
                                active=(current_page == 2),
                                on_click=ctx.callback(on_page_change, page=2),
                            )
                        ]
                    ),
                    PaginationItem(
                        children=[
                            PaginationLink(
                                label="3",
                                href="#",
                                active=(current_page == 3),
                                on_click=ctx.callback(on_page_change, page=3),
                            )
                        ]
                    ),
                    PaginationItem(children=[PaginationEllipsis()]),
                    PaginationItem(
                        children=[
                            PaginationNext(
                                href="#",
                                on_click=ctx.callback(on_page_change, page=current_page + 1),
                            )
                        ]
                    ),
                ],
            ),
        ],
    )


async def on_confirm_delete(ctx: Context):
    """Handle delete confirmation."""
    await ctx.show_toast("Item deleted successfully", variant="success")


async def on_sheet_save(ctx: Context):
    """Handle sheet save."""
    await ctx.show_toast("Settings saved!", variant="success")


async def on_shortcut(ctx: Context, key: str = ""):
    """Handle a keyboard shortcut from the showcase demo."""
    await ctx.update_text("ks-demo-status", f'Last fired: "{key}"')
    await ctx.show_toast(f'Shortcut "{key}" triggered', variant="success")


# Main page
@ui.page("/")
def home(ctx: Context):
    """Component showcase home page."""
    volume = ctx.state.get("volume", 50)
    current_page = ctx.state.get("current_page", 1)

    return Container(
        class_name="p-6",
        style={"maxWidth": "72rem", "marginLeft": "auto", "marginRight": "auto"},
        children=[
            # Header
            Row(
                [
                    Column(
                        gap=2,
                        class_name="mb-6",
                        children=[
                            Text(
                                "Component Showcase",
                                class_name="font-bold",
                                style={"fontSize": "2.25rem", "lineHeight": "2.5rem"},
                            ),
                            Text(
                                "Explore all the Radix UI components available in Refast",
                                class_name="text-lg text-muted-foreground",
                            ),
                        ],
                    ),
                    Column([ThemeSwitcher()]),
                ],
                justify="between",
            ),
            # Accordion example inserted near top
            Card(
                class_name="mb-4",
                children=[
                    CardHeader(
                        children=[
                            CardTitle("Accordion Example"),
                            CardDescription("Simple Accordion with interactive status"),
                        ]
                    ),
                    CardContent(
                        children=[
                            Column(
                                gap=4,
                                children=[
                                    Text(
                                        "Open: None",
                                        id="accordion-status",
                                        class_name="text-sm mb-2",
                                    ),
                                    Accordion(
                                        default_value=None,
                                        type="single",
                                        collapsible=True,
                                        on_value_change=ctx.callback(on_accordion_change),
                                        children=[
                                            AccordionItem(
                                                value="item-1",
                                                children=[
                                                    AccordionTrigger(children=["Item One"]),
                                                    AccordionContent(
                                                        children=[Text("Content for item one.")]
                                                    ),
                                                ],
                                            ),
                                            AccordionItem(
                                                value="item-2",
                                                children=[
                                                    AccordionTrigger(children=["Item Two"]),
                                                    AccordionContent(
                                                        children=[Text("Content for item two.")]
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                ],
                            ),
                        ],
                    ),
                ],
            ),
            # Breadcrumb navigation
            Breadcrumb(
                class_name="mb-4",
                children=[
                    BreadcrumbList(
                        children=[
                            BreadcrumbItem(children=[BreadcrumbLink(label="Home", href="/")]),
                            BreadcrumbSeparator(),
                            BreadcrumbItem(
                                children=[BreadcrumbLink(label="Components", href="/components")]
                            ),
                            BreadcrumbSeparator(),
                            BreadcrumbItem(children=[BreadcrumbPage(label="Showcase")]),
                        ]
                    )
                ],
            ),
            # Tabs for different component categories
            Tabs(
                default_value="new",
                children=[
                    TabItem(value="controls", label="Controls"),
                    TabItem(value="navigation", label="Navigation"),
                    TabItem(value="overlays", label="Overlays"),
                    TabItem(value="utility", label="Utility"),
                ],
            ),
            Separator(class_name="my-6"),
            # Controls Section
            Card(
                class_name="mb-6",
                children=[
                    CardHeader(
                        children=[
                            CardTitle("Form Controls"),
                            CardDescription("Interactive form elements"),
                        ]
                    ),
                    CardContent(
                        children=[
                            Column(
                                gap=6,
                                children=[
                                    # Switch
                                    Row(
                                        justify="between",
                                        align="center",
                                        children=[
                                            Column(
                                                gap=1,
                                                children=[
                                                    Label("Email Notifications"),
                                                    Text(
                                                        "Receive emails about your account",
                                                        class_name="text-sm text-muted-foreground",
                                                    ),
                                                ],
                                            ),
                                            Row(
                                                gap=2,
                                                align="center",
                                                children=[
                                                    Text(
                                                        "OFF",
                                                        id="switch-status",
                                                        class_name="text-sm",
                                                    ),
                                                    Switch(
                                                        on_checked_change=ctx.callback(on_switch_change),
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                    Separator(),
                                    Column(
                                        [
                                            Label("Inputs"),
                                            Input(
                                                label="Name",
                                                description="Your full name",
                                                required=True,
                                                placeholder="Your name here...",
                                                type="text",
                                            ),
                                            Input(
                                                label="Email",
                                                description="Your email address",
                                                placeholder="Your email here...",
                                                type="email",
                                            ),
                                            Input(
                                                label="Password",
                                                description="Choose a strong password",
                                                placeholder="Your password here...",
                                                type="password",
                                            ),
                                            Input(
                                                label="Website",
                                                description="Your website URL",
                                                placeholder="Your website here...",
                                                type="url",
                                            ),
                                            Input(
                                                label="Phone",
                                                description="Your phone number",
                                                placeholder="Your phone here...",
                                                type="tel",
                                            ),
                                            Input(
                                                label="Number",
                                                description="Enter a numeric value",
                                                placeholder="Your number here...",
                                                value="-1",
                                                error="Must be a positive number",
                                                type="number",
                                            ),
                                            InputWrapper(
                                                label="Date of Birth",
                                                description="Select your birth date",
                                                required=True,
                                                children=[
                                                    DatePicker(
                                                        placeholder="Select single date",
                                                        caption_layout="dropdown",
                                                    ),
                                                ],
                                            ),
                                            DatePicker(
                                                label="Select Date Range",
                                                description="Choose a start and end date",
                                                mode="range",
                                                placeholder="Select date range",
                                                caption_layout="dropdown",
                                                # min_date="2024-01-01",
                                                # max_date="2024-12-31",
                                            ),
                                            InputWrapper(
                                                label="Calendar",
                                                description="Select a date directly on the calendar",
                                                children=[
                                                    Calendar(
                                                        mode="single",
                                                        caption_layout="dropdown",
                                                        on_select=ctx.callback(on_calendar_select),
                                                        class_name="rounded-md border",
                                                    ),
                                                ],
                                            ),
                                            Textarea(
                                                name="message",
                                                label="Message",
                                                description="Enter your message",
                                                placeholder="Your message here...",
                                                rows=4,
                                            ),
                                        ],
                                        gap=4,
                                    ),
                                    # Slider
                                    Column(
                                        gap=2,
                                        children=[
                                            Slider(
                                                label="Volume",
                                                default_value=[volume],
                                                max=100,
                                                step=1,
                                                show_value=True,
                                                on_value_change=ctx.callback(on_slider_change),
                                            ),
                                        ],
                                    ),
                                    Separator(),
                                    # Toggle Group
                                    Column(
                                        gap=2,
                                        children=[
                                            Label("Text Formatting", class_name="mb-4"),
                                            Row(
                                                [
                                                    ToggleGroup(
                                                        type="multiple",
                                                        default_value={"bold": True},
                                                        children=[
                                                            ToggleGroupItem(name="bold", label="B"),
                                                            ToggleGroupItem(
                                                                name="italic", label="I"
                                                            ),
                                                            ToggleGroupItem(
                                                                name="underline", label="U"
                                                            ),
                                                        ],
                                                        on_value_change=ctx.callback(
                                                            on_toggle_change
                                                        ),
                                                    ),
                                                    ToggleGroup(
                                                        type="multiple",
                                                        default_value={"home": True},
                                                        children=[
                                                            ToggleGroupItem(
                                                                name="back", icon="chevron-left"
                                                            ),
                                                            ToggleGroupItem(
                                                                name="home", icon="home"
                                                            ),
                                                            ToggleGroupItem(
                                                                name="forward", icon="chevron-right"
                                                            ),
                                                        ],
                                                        on_value_change=ctx.callback(
                                                            on_toggle_change
                                                        ),
                                                    ),
                                                ],
                                                justify="center",
                                                gap=4,
                                            ),
                                        ],
                                    ),
                                    Separator(),
                                    # Combobox
                                    Column(
                                        gap=2,
                                        children=[
                                            Combobox(
                                                label="Select a framework",
                                                placeholder="Choose a framework...",
                                                options=[
                                                    {
                                                        "value": "react",
                                                        "label": "React",
                                                        "description": "Component-first UI library",
                                                        "icon": "layers",
                                                        "color": "#61DAFB",
                                                        "search_text": "jsx hooks frontend",
                                                    },
                                                    {
                                                        "value": "vue",
                                                        "label": "Vue",
                                                        "description": "Progressive framework",
                                                        "icon": "code",
                                                        "color": "#42B883",
                                                        "search_text": "sfc composition api",
                                                    },
                                                    {
                                                        "value": "angular",
                                                        "label": "Angular",
                                                        "description": "Full-featured application framework",
                                                        "icon": "shield",
                                                        "color": "#DD0031",
                                                    },
                                                    {
                                                        "value": "svelte",
                                                        "label": "Svelte",
                                                        "description": "Compile-time reactive UI",
                                                        "icon": "zap",
                                                        "color": "#FF3E00",
                                                        "disabled": True,
                                                    },
                                                ],
                                                on_select=ctx.callback(dropdown_select),
                                            ),
                                            Separator(class_name="mt-4 mb-4"),
                                            Combobox(
                                                label="Select frameworks",
                                                description="Multi select combobox example",
                                                placeholder="Choose frameworks...",
                                                options=[
                                                    {
                                                        "value": "react",
                                                        "label": "React",
                                                        "description": "Component-first UI library",
                                                        "icon": "layers",
                                                        "color": "#61DAFB",
                                                    },
                                                    {
                                                        "value": "vue",
                                                        "label": "Vue",
                                                        "description": "Progressive framework",
                                                        "icon": "code",
                                                        "color": "#42B883",
                                                    },
                                                    {
                                                        "value": "angular",
                                                        "label": "Angular",
                                                        "description": "Full-featured application framework",
                                                        "icon": "shield",
                                                        "color": "#DD0031",
                                                    },
                                                    {
                                                        "value": "svelte",
                                                        "label": "Svelte",
                                                        "description": "Compile-time reactive UI",
                                                        "icon": "zap",
                                                        "color": "#FF3E00",
                                                    },
                                                ],
                                                multiselect=True,
                                                on_select=ctx.callback(dropdown_select),
                                            ),
                                            Separator(class_name="mt-4 mb-4"),
                                            Combobox(
                                                label="Select or create tags",
                                                description="Creatable combobox example (dynamic option creation)",
                                                placeholder="Choose or type a new tag...",
                                                multiselect=True,
                                                options=[
                                                    {"value": "python", "label": "Python"},
                                                    {"value": "javascript", "label": "JavaScript"},
                                                ],
                                                creatable=True,
                                                on_select=ctx.callback(dropdown_select),
                                            ),
                                        ],
                                    ),
                                ],
                            ),
                        ],
                    ),
                ],
            ),
            # Overlays Section
            Card(
                class_name="mb-6",
                children=[
                    CardHeader(
                        children=[
                            CardTitle("Overlays & Popups"),
                            CardDescription("Dialogs, sheets, popovers, and more"),
                        ]
                    ),
                    CardContent(
                        children=[
                            Row(
                                gap=4,
                                wrap=True,
                                children=[
                                    # Alert Dialog
                                    Dialog(
                                        children=[
                                            DialogTrigger(
                                                as_child=True,
                                                children=Button(
                                                    label="Delete Item", variant="destructive"
                                                ),
                                            ),
                                            DialogContent(
                                                children=[
                                                    DialogHeader(
                                                        children=[
                                                            DialogTitle(
                                                                title="Are you absolutely sure?"
                                                            ),
                                                            DialogDescription(
                                                                description="This action cannot be undone. This will permanently delete your account and remove your data from our servers."
                                                            ),
                                                        ]
                                                    ),
                                                    DialogFooter(
                                                        children=[
                                                            DialogCancel(label="Cancel"),
                                                            DialogAction(
                                                                label="Delete",
                                                                on_click=ctx.callback(
                                                                    on_confirm_delete
                                                                ),
                                                            ),
                                                        ]
                                                    ),
                                                ]
                                            ),
                                        ]
                                    ),
                                    # Sheet
                                    Sheet(
                                        children=[
                                            SheetTrigger(
                                                as_child=True,
                                                children=Button(
                                                    label="Open Settings", variant="outline"
                                                ),
                                            ),
                                            SheetContent(
                                                side="right",
                                                children=[
                                                    SheetHeader(
                                                        children=[
                                                            SheetTitle(title="Settings"),
                                                            SheetDescription(
                                                                description="Configure your preferences"
                                                            ),
                                                        ]
                                                    ),
                                                    Column(
                                                        gap=4,
                                                        class_name="py-4",
                                                        children=[
                                                            Input(placeholder="Name"),
                                                            Input(placeholder="Email"),
                                                            Button(
                                                                label="Save Changes",
                                                                on_click=ctx.callback(
                                                                    on_sheet_save
                                                                ),
                                                            ),
                                                        ],
                                                    ),
                                                ],
                                            ),
                                        ]
                                    ),
                                    # Popover
                                    Popover(
                                        align="start",
                                        children=[
                                            PopoverTrigger(
                                                as_child=True,
                                                children=Button(
                                                    label="Quick Actions", variant="secondary"
                                                ),
                                            ),
                                            PopoverContent(
                                                children=[
                                                    Column(
                                                        gap=2,
                                                        children=[
                                                            Text(
                                                                "Quick Actions",
                                                                class_name="font-semibold",
                                                            ),
                                                            Separator(),
                                                            Button(
                                                                label="Edit",
                                                                variant="ghost",
                                                                size="sm",
                                                            ),
                                                            Button(
                                                                label="Share",
                                                                variant="ghost",
                                                                size="sm",
                                                            ),
                                                            Button(
                                                                label="Archive",
                                                                variant="ghost",
                                                                size="sm",
                                                            ),
                                                        ],
                                                    ),
                                                ],
                                            ),
                                        ]
                                    ),
                                    # HoverCard
                                    HoverCard(
                                        children=[
                                            HoverCardTrigger(
                                                children=Text(
                                                    "@refast",
                                                    class_name="text-primary cursor-pointer",
                                                    style={"textDecoration": "underline"},
                                                )
                                            ),
                                            HoverCardContent(
                                                children=[
                                                    Row(
                                                        gap=4,
                                                        children=[
                                                            Avatar(
                                                                src="https://github.com/shadcn.png",
                                                                alt="@refast",
                                                            ),
                                                            Column(
                                                                gap=1,
                                                                children=[
                                                                    Text(
                                                                        "Refast Framework",
                                                                        class_name="font-semibold",
                                                                    ),
                                                                    Text(
                                                                        "Python + React UI Framework",
                                                                        class_name="text-sm text-muted-foreground",
                                                                    ),
                                                                    Badge(children="Open Source"),
                                                                ],
                                                            ),
                                                        ],
                                                    ),
                                                ],
                                            ),
                                        ]
                                    ),
                                    Drawer(
                                        children=[
                                            DrawerTrigger(Button("Open Drawer")),
                                            DrawerContent(
                                                [
                                                    DrawerHeader(
                                                        [
                                                            DrawerTitle("Move Goal"),
                                                            DrawerDescription(
                                                                "Set your Daily activity Goal"
                                                            ),
                                                        ]
                                                    ),
                                                    Container(
                                                        [Text("Here is the drawer content")],
                                                        class_name="mt-8",
                                                    ),
                                                ]
                                            ),
                                        ],
                                        on_open_change=ctx.js(
                                            "console.log('Drawer changed', event);"
                                        ),
                                    ),
                                ],
                            ),
                        ],
                    ),
                ],
            ),
            # Utility Section
            Card(
                class_name="mb-6",
                children=[
                    CardHeader(
                        children=[
                            CardTitle("Utility Components"),
                            CardDescription("Layout helpers and utility components"),
                        ]
                    ),
                    CardContent(
                        children=[
                            Column(
                                gap=6,
                                children=[
                                    # Collapsible
                                    Collapsible(
                                        children=[
                                            Row(
                                                justify="between",
                                                align="center",
                                                children=[
                                                    Text(
                                                        "Advanced Options",
                                                        class_name="font-medium",
                                                    ),
                                                    CollapsibleTrigger(
                                                        children=Button(
                                                            label="Toggle",
                                                            variant="ghost",
                                                            size="sm",
                                                        )
                                                    ),
                                                ],
                                            ),
                                            CollapsibleContent(
                                                children=[
                                                    Card(
                                                        class_name="mt-2",
                                                        children=[
                                                            CardContent(
                                                                children=[
                                                                    Text(
                                                                        "Hidden content revealed!",
                                                                        class_name="font-medium",
                                                                    ),
                                                                ],
                                                                class_name="p-8",
                                                            ),
                                                        ],
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                    Separator(),
                                    Column(
                                        gap=4,
                                        children=[
                                            Label("Scroll Area Examples"),
                                            Row(
                                                gap=4,
                                                class_name="w-full flex-wrap",
                                                children=[
                                                    # Vertical Only
                                                    Column(
                                                        gap=2,
                                                        class_name="flex-1",
                                                        style={"minWidth": "250px"},
                                                        children=[
                                                            Text("Vertical Only (forces content wrapping)", class_name="text-xs text-muted-foreground font-medium"),
                                                            ScrollArea(
                                                                scroll_direction="vertical",
                                                                class_name="rounded-md border p-4 w-full",
                                                                style={"height": "200px"},
                                                                children=[
                                                                    Column(
                                                                        gap=2,
                                                                        children=[
                                                                            Text(
                                                                                f"Item {i} - This is a long sentence that wraps instead of triggering horizontal scrolling.",
                                                                                class_name="whitespace-normal break-words"
                                                                            ) for i in range(1, 15)
                                                                        ],
                                                                    ),
                                                                ],
                                                            ),
                                                        ],
                                                    ),
                                                    # Horizontal Only
                                                    Column(
                                                        gap=2,
                                                        class_name="flex-1",
                                                        style={"minWidth":"250px"},
                                                        children=[
                                                            Text("Horizontal Only (scrolls wide list horizontally)", class_name="text-xs text-muted-foreground font-medium"),
                                                            ScrollArea(
                                                                scroll_direction="horizontal",
                                                                class_name="rounded-md border p-4 w-full",
                                                                style={"height": "200px"},
                                                                children=[
                                                                    Row(
                                                                        gap=4,
                                                                        class_name="w-max pb-2",
                                                                        children=[
                                                                            Container(
                                                                                class_name="bg-accent p-4 rounded-md border flex items-center justify-center",
                                                                                style={"width": "150px", "height": "140px"},
                                                                                children=[Text(f"Card {i}")]
                                                                            ) for i in range(1, 10)
                                                                        ],
                                                                    ),
                                                                ],
                                                            ),
                                                        ],
                                                    ),
                                                    # Both (Default)
                                                    Column(
                                                        gap=2,
                                                        class_name="flex-1",
                                                        style={"minWidth":"250px"},
                                                        children=[
                                                            Text("Both Directions (default)", class_name="text-xs text-muted-foreground font-medium"),
                                                            ScrollArea(
                                                                class_name="rounded-md border p-4 w-full",
                                                                style={"height": "200px"},
                                                                children=[
                                                                    Column(
                                                                        gap=2,
                                                                        class_name="w-max",
                                                                        children=[
                                                                            Text(f"Item {i} - long text line that goes on and on and does not wrap and overflows", class_name="whitespace-nowrap") for i in range(1, 20)
                                                                        ],
                                                                    ),
                                                                ],
                                                            ),
                                                        ],
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                    Separator(),
                                    # Aspect Ratio
                                    AspectRatio(
                                        ratio=16 / 9,
                                        class_name="bg-muted rounded-md",
                                        children=[
                                            Container(
                                                class_name="flex items-center justify-center",
                                                style={"height": "100%"},
                                                children=[Text("16:9 Content Area")],
                                            ),
                                        ],
                                        extra_props={
                                            "on_click": ctx.callback(generic_callback, msg="Clicked aspect ratio")
                                        }
                                    ),
                                    Separator(),
                                    # Theme Switcher Examples
                                    Column(
                                        gap=4,
                                        children=[
                                            Label("Theme Switcher Variants and Sizes"),
                                            Text(
                                                "ThemeSwitcher supports all standard variant and size options from IconButton",
                                                class_name="text-xs text-muted-foreground font-medium",
                                            ),
                                            Row(
                                                gap=4,
                                                align="center",
                                                children=[
                                                    Text("Toggle (Ghost):", class_name="text-xs font-semibold w-28"),
                                                    ThemeSwitcher(variant="ghost", size="xs"),
                                                    ThemeSwitcher(variant="ghost", size="sm"),
                                                    ThemeSwitcher(variant="ghost", size="md"),
                                                    ThemeSwitcher(variant="ghost", size="lg"),
                                                    ThemeSwitcher(variant="ghost", size="xl"),
                                                ],
                                            ),
                                            Row(
                                                gap=4,
                                                align="center",
                                                children=[
                                                    Text("Toggle (Outline):", class_name="text-xs font-semibold w-28"),
                                                    ThemeSwitcher(variant="outline", size="xs"),
                                                    ThemeSwitcher(variant="outline", size="sm"),
                                                    ThemeSwitcher(variant="outline", size="md"),
                                                    ThemeSwitcher(variant="outline", size="lg"),
                                                    ThemeSwitcher(variant="outline", size="xl"),
                                                ],
                                            ),
                                            Row(
                                                gap=4,
                                                align="center",
                                                children=[
                                                    Text("Toggle (Default):", class_name="text-xs font-semibold w-28"),
                                                    ThemeSwitcher(variant="default", size="xs"),
                                                    ThemeSwitcher(variant="default", size="sm"),
                                                    ThemeSwitcher(variant="default", size="md"),
                                                    ThemeSwitcher(variant="default", size="lg"),
                                                    ThemeSwitcher(variant="default", size="xl"),
                                                ],
                                            ),
                                            Row(
                                                gap=4,
                                                align="center",
                                                children=[
                                                    Text("Dropdown:", class_name="text-xs font-semibold w-28"),
                                                    ThemeSwitcher(mode="dropdown", variant="outline", size="sm"),
                                                    ThemeSwitcher(mode="dropdown", variant="secondary", size="md"),
                                                    ThemeSwitcher(mode="dropdown", variant="default", size="lg"),
                                                ],
                                            ),
                                        ],
                                    ),
                                ],
                            ),
                            Column(
                                gap=2,
                                class_name="mt-6",
                                children=[
                                    Label(
                                        "Code Component",
                                    ),
                                    Code(
                                        code=dedent("""
                                            import datetime

                                            now = datetime.datetime.now()
                                            print("Current date and time:", now)
                                        """),
                                        inline=False,
                                        language="python",
                                    ),
                                ],
                            ),
                        ],
                    ),
                ],
            ),
            # New Components Section (Image, Markdown, CheckboxGroup, RadioGroup)
            Card(
                class_name="mb-6",
                children=[
                    CardHeader(
                        children=[
                            CardTitle("More Components"),
                            CardDescription("Image, Markdown, CheckboxGroup, and RadioGroup"),
                        ]
                    ),
                    CardContent(
                        children=[
                            Column(
                                gap=6,
                                children=[
                                    # Image Component
                                    Column(
                                        gap=2,
                                        children=[
                                            Label("Image Component"),
                                            Text(
                                                "Images with loading states and fallback support",
                                                class_name="text-sm text-muted-foreground mb-2",
                                            ),
                                            Row(
                                                gap=4,
                                                wrap=True,
                                                justify="center",
                                                children=[
                                                    Column(
                                                        gap=1,
                                                        children=[
                                                            Image(
                                                                src="https://images.unsplash.com/photo-1506905925346-21bda4d32df4?w=300&h=200&fit=crop",
                                                                alt="Mountain landscape",
                                                                width=300,
                                                                height=200,
                                                                object_fit="cover",
                                                                loading=True,
                                                                class_name="rounded-md",
                                                            ),
                                                            Text(
                                                                "With loading",
                                                                class_name="text-xs text-muted-foreground",
                                                            ),
                                                        ],
                                                    ),
                                                    Column(
                                                        gap=1,
                                                        children=[
                                                            Image(
                                                                src="https://invalid-url.example/broken.jpg",
                                                                alt="Fallback demo",
                                                                width=300,
                                                                height=200,
                                                                fallback_src="https://images.unsplash.com/photo-1469474968028-56623f02e42e?w=300&h=200&fit=crop",
                                                                class_name="rounded-md",
                                                            ),
                                                            Text(
                                                                "With fallback",
                                                                class_name="text-xs text-muted-foreground",
                                                            ),
                                                        ],
                                                    ),
                                                    Column(
                                                        gap=1,
                                                        children=[
                                                            Image(
                                                                src="https://images.unsplash.com/photo-1501785888041-af3ef285b470?w=300&h=200&fit=crop",
                                                                alt="Lake view",
                                                                width=200,
                                                                height=200,
                                                                object_fit="contain",
                                                                class_name="rounded-md bg-muted",
                                                            ),
                                                            Text(
                                                                "object_fit=contain",
                                                                class_name="text-xs text-muted-foreground",
                                                            ),
                                                        ],
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                    Separator(),
                                    # Markdown Component
                                    Column(
                                        gap=2,
                                        children=[
                                            Label("Markdown Component"),
                                            Text(
                                                "Rich text with GitHub Flavored Markdown and LaTeX support",
                                                class_name="text-sm text-muted-foreground mb-2",
                                            ),
                                            Card(
                                                class_name="p-4",
                                                children=[
                                                    Markdown(
                                                        content="""## Welcome to Refast! 🚀

This is **Markdown** with *full* formatting support:

- ✅ GitHub Flavored Markdown
- ✅ Code blocks with syntax highlighting
- ✅ LaTeX math equations

### Code Example

```python
from refast import RefastApp

app = RefastApp(title="My App")
```

### Math Support

Inline math: $E = mc^2$

Display math:

$$\\int_a^b f(x) \\,dx = F(b) - F(a)$$

| Feature | Status |
|---------|--------|
| GFM | ✅ |
| LaTeX | ✅ |
| Tables | ✅ |
""",
                                                        enable_latex=True,
                                                        class_name="prose-sm",
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                    Separator(),
                                    # CheckboxGroup and RadioGroup
                                    Row(
                                        gap=8,
                                        wrap=True,
                                        children=[
                                            # CheckboxGroup
                                            Column(
                                                gap=2,
                                                children=[
                                                    Label("CheckboxGroup"),
                                                    Text(
                                                        "Select multiple options",
                                                        class_name="text-sm text-muted-foreground mb-2",
                                                    ),
                                                    CheckboxGroup(
                                                        name="toppings",
                                                        label="Pizza Toppings",
                                                        children=[
                                                            Checkbox(value="cheese", label="Extra Cheese"),
                                                            Checkbox(value="pepperoni", label="Pepperoni"),
                                                            Checkbox(value="mushrooms", label="Mushrooms"),
                                                            Checkbox(value="olives", label="Olives", disabled=True),
                                                        ],
                                                        value=["cheese"],
                                                        orientation="vertical",
                                                        on_change=ctx.callback(
                                                            on_checkbox_group_change
                                                        ),
                                                    ),
                                                ],
                                            ),
                                            # RadioGroup
                                            Column(
                                                gap=2,
                                                children=[
                                                    Label("RadioGroup"),
                                                    Text(
                                                        "Select a single option",
                                                        class_name="text-sm text-muted-foreground mb-2",
                                                    ),
                                                    RadioGroup(
                                                        name="size",
                                                        label="Pizza Size",
                                                        children=[
                                                            Radio(value="small", label='Small (10")'),
                                                            Radio(value="medium", label='Medium (12")'),
                                                            Radio(value="large", label='Large (14")'),
                                                            Radio(value="xlarge", label='X-Large (16")', disabled=True),
                                                        ],
                                                        value="medium",
                                                        orientation="vertical",
                                                        on_change=ctx.callback(
                                                            on_radio_group_change
                                                        ),
                                                    ),
                                                ],
                                            ),
                                            # Horizontal RadioGroup
                                            Column(
                                                gap=2,
                                                children=[
                                                    Label("Horizontal RadioGroup"),
                                                    Text(
                                                        "Options in a row",
                                                        class_name="text-sm text-muted-foreground mb-2",
                                                    ),
                                                    RadioGroup(
                                                        name="priority",
                                                        label="Priority Level",
                                                        children=[
                                                            Radio(value="low", label="Low"),
                                                            Radio(value="medium", label="Medium"),
                                                            Radio(value="high", label="High"),
                                                        ],
                                                        value="medium",
                                                        orientation="horizontal",
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                    # Card-style RadioGroup
                                    Column(
                                        gap=2,
                                        class_name="mt-6",
                                        children=[
                                            Label("Card RadioGroup"),
                                            Text(
                                                "Rich card options with icon, title, description and a badge",
                                                class_name="text-sm text-muted-foreground mb-2",
                                            ),
                                            RadioGroup(
                                                name="plan",
                                                label="Choose a plan",
                                                value=ctx.state.get("selected_plan", "pro"),
                                                orientation="horizontal",
                                                class_name="w-full",
                                                on_change=ctx.callback(on_plan_select),
                                                children=[
                                                    Radio(
                                                        value="free",
                                                        class_name="flex-1",
                                                        children=[
                                                            Column(
                                                                class_name="p-4 w-full",
                                                                children=[
                                                                    Row(
                                                                        justify="between",
                                                                        class_name="mb-2",
                                                                        children=[
                                                                            Text("Free", class_name="font-semibold text-sm"),
                                                                            Icon("money"),
                                                                        ],
                                                                    ),
                                                                    Text("$0 / mo", class_name="text-2xl font-bold mr-1"),
                                                                    Text("5 projects", class_name="text-xs text-muted-foreground mr-1"),
                                                                    Text("1 GB storage", class_name="text-xs text-muted-foreground"),
                                                                ],
                                                            ),
                                                        ],
                                                    ),
                                                    Radio(
                                                        value="pro",
                                                        class_name="flex-1",
                                                        children=[
                                                            Column(
                                                                class_name="p-4 w-full",
                                                                children=[
                                                                    Row(
                                                                        justify="between",
                                                                        class_name="mb-2",
                                                                        children=[
                                                                            Text("Pro", class_name="font-semibold text-sm"),
                                                                            Icon("star"),
                                                                        ],
                                                                    ),
                                                                    Text("$12 / mo", class_name="text-2xl font-bold"),
                                                                    Text("Unlimited projects", class_name="text-xs text-muted-foreground mt-1"),
                                                                    Text("50 GB storage", class_name="text-xs text-muted-foreground"),
                                                                ],
                                                            ),
                                                        ],
                                                    ),
                                                    Radio(
                                                        value="enterprise",
                                                        disabled=True,
                                                        class_name="flex-1",
                                                        children=[
                                                            Column(
                                                                class_name="p-4 w-full",
                                                                children=[
                                                                    Row(
                                                                        justify="between",
                                                                        class_name="mb-2",
                                                                        children=[
                                                                            Text("Enterprise", class_name="font-semibold text-sm"),
                                                                            Icon("building"),
                                                                        ],
                                                                    ),
                                                                    Text("Custom", class_name="text-2xl font-bold"),
                                                                    Text("Unlimited everything", class_name="text-xs text-muted-foreground mt-1"),
                                                                    Text("Contact sales", class_name="text-xs text-muted-foreground"),
                                                                ],
                                                            ),
                                                        ],
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                ],
                            ),
                        ],
                    ),
                ],
            ),
            # Button Group Section
            Card(
                class_name="mb-6",
                children=[
                    CardHeader(
                        children=[
                            CardTitle("Button Group"),
                            CardDescription("ButtonGroup, ButtonGroupSeparator, and ButtonGroupText"),
                        ]
                    ),
                    CardContent(
                        children=[
                            Column(
                                gap=6,
                                children=[
                                    # Horizontal orientation
                                    Column(
                                        gap=2,
                                        children=[
                                            Label("Horizontal Button Group"),
                                            Text(
                                                "Standard horizontal arrangement with double-border prevention",
                                                class_name="text-sm text-muted-foreground mb-2",
                                            ),
                                            ButtonGroup(
                                                children=[
                                                    Button("First Action", variant="outline"),
                                                    Button("Second Action", variant="outline"),
                                                    Button("Third Action", variant="outline"),
                                                ]
                                            ),
                                        ],
                                    ),
                                    # Horizontal orientation with text and separator
                                    Column(
                                        gap=2,
                                        children=[
                                            Label("Group with Text & Separators"),
                                            Text(
                                                "Interleaving buttons, separators, and label text inside a horizontal group",
                                                class_name="text-sm text-muted-foreground mb-2",
                                            ),
                                            ButtonGroup(
                                                children=[
                                                    ButtonGroupText("Sort:"),
                                                    Button("Name", variant="ghost"),
                                                    ButtonGroupSeparator(),
                                                    Button("Date", variant="ghost"),
                                                    ButtonGroupSeparator(),
                                                    Button("Size", variant="ghost"),
                                                ]
                                            ),
                                        ],
                                    ),
                                    # Vertical orientation
                                    Column(
                                        gap=2,
                                        children=[
                                            Label("Vertical Button Group"),
                                            Text(
                                                "Vertical arrangement resetting top/bottom corner boundaries",
                                                class_name="text-sm text-muted-foreground mb-2",
                                            ),
                                            ButtonGroup(
                                                orientation="vertical",
                                                children=[
                                                    Button("Option A", variant="outline"),
                                                    Button("Option B", variant="outline"),
                                                    Button("Option C", variant="outline"),
                                                ]
                                            ),
                                        ],
                                    ),
                                ],
                            ),
                        ],
                    ),
                ],
            ),
            # Tabs Section
            Card(
                class_name="mb-6",
                children=[
                    CardHeader(
                        children=[
                            CardTitle("Tabs"),
                            CardDescription("Tabbed interface variants"),
                        ]
                    ),
                    CardContent(
                        children=[
                            Column(
                                gap=6,
                                children=[
                                    # Tabs with text labels
                                    Column(
                                        gap=2,
                                        children=[
                                            Label("Text labels"),
                                            Tabs(
                                                default_value="overview",
                                                children=[
                                                    TabItem(
                                                        value="overview",
                                                        label="Overview",
                                                        children=[Text("Overview content.")],
                                                    ),
                                                    TabItem(
                                                        value="settings",
                                                        label="Settings",
                                                        children=[Text("Settings content.")],
                                                    ),
                                                    TabItem(
                                                        value="billing",
                                                        label="Billing",
                                                        children=[Text("Billing content.")],
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                    Separator(),
                                    # Tabs with icon + text
                                    Column(
                                        gap=2,
                                        children=[
                                            Label("Icon + text labels"),
                                            Tabs(
                                                default_value="profile",
                                                children=[
                                                    TabItem(
                                                        value="profile",
                                                        label="Profile",
                                                        icon="user",
                                                        children=[Text("Profile content.")],
                                                    ),
                                                    TabItem(
                                                        value="notifications",
                                                        label="Notifications",
                                                        icon="bell",
                                                        children=[Text("Notifications content.")],
                                                    ),
                                                    TabItem(
                                                        value="security",
                                                        label="Security",
                                                        icon="shield",
                                                        children=[Text("Security content.")],
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                    Separator(),
                                    # Icon-only tabs
                                    Column(
                                        gap=2,
                                        children=[
                                            Label("Icon-only (omit or empty label)"),
                                            Tabs(
                                                default_value="home",
                                                children=[
                                                    TabItem(
                                                        value="home",
                                                        icon="home",
                                                        children=[Text("Home content.")],
                                                    ),
                                                    TabItem(
                                                        value="search",
                                                        icon="search",
                                                        children=[Text("Search content.")],
                                                    ),
                                                    TabItem(
                                                        value="settings",
                                                        icon="settings",
                                                        children=[Text("Settings content.")],
                                                    ),
                                                    TabItem(
                                                        value="user",
                                                        icon="user",
                                                        children=[Text("User content.")],
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                    Separator(),
                                    # Sizes
                                    Column(
                                        gap=2,
                                        children=[
                                            Label("Sizes (xs → xl)"),
                                            Column(
                                                gap=3,
                                                children=[
                                                    Tabs(
                                                        default_value="a",
                                                        size="xs",
                                                        children=[
                                                            TabItem(value="a", label="Account", icon="user"),
                                                            TabItem(value="b", label="Settings", icon="settings"),
                                                            TabItem(value="c", label="Billing", icon="credit-card"),
                                                        ],
                                                    ),
                                                    Tabs(
                                                        default_value="a",
                                                        size="sm",
                                                        children=[
                                                            TabItem(value="a", label="Account", icon="user"),
                                                            TabItem(value="b", label="Settings", icon="settings"),
                                                            TabItem(value="c", label="Billing", icon="credit-card"),
                                                        ],
                                                    ),
                                                    Tabs(
                                                        default_value="a",
                                                        size="md",
                                                        children=[
                                                            TabItem(value="a", label="Account", icon="user"),
                                                            TabItem(value="b", label="Settings", icon="settings"),
                                                            TabItem(value="c", label="Billing", icon="credit-card"),
                                                        ],
                                                    ),
                                                    Tabs(
                                                        default_value="a",
                                                        size="lg",
                                                        children=[
                                                            TabItem(value="a", label="Account", icon="user"),
                                                            TabItem(value="b", label="Settings", icon="settings"),
                                                            TabItem(value="c", label="Billing", icon="credit-card"),
                                                        ],
                                                    ),
                                                    Tabs(
                                                        default_value="a",
                                                        size="xl",
                                                        children=[
                                                            TabItem(value="a", label="Account", icon="user"),
                                                            TabItem(value="b", label="Settings", icon="settings"),
                                                            TabItem(value="c", label="Billing", icon="credit-card"),
                                                        ],
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                    Separator(),
                                    # Vertical direction
                                    Column(
                                        gap=2,
                                        children=[
                                            Label("Vertical direction"),
                                            Tabs(
                                                parent_style={"width": "300px"},
                                                default_value="overview",
                                                direction="vertical",
                                                children=[
                                                    TabItem(
                                                        value="overview",
                                                        label="Overview",
                                                        icon="layout",
                                                        children=[Text("Overview panel content.")],
                                                    ),
                                                    TabItem(
                                                        value="analytics",
                                                        label="Analytics",
                                                        icon="bar-chart",
                                                        children=[Text("Analytics panel content.")],
                                                    ),
                                                    TabItem(
                                                        value="reports",
                                                        label="Reports",
                                                        icon="file",
                                                        children=[Text("Reports panel content.")],
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                    Separator(),
                                    # Vertical icon-only with custom gap
                                    Column(
                                        gap=2,
                                        children=[
                                            Label("Vertical icon-only + custom gap"),
                                            Tabs(
                                                default_value="home",
                                                direction="vertical",
                                                gap=4,
                                                children=[
                                                    TabItem(
                                                        value="home",
                                                        icon="home",
                                                        children=[Text("Home.")],
                                                    ),
                                                    TabItem(
                                                        value="search",
                                                        icon="search",
                                                        children=[Text("Search.")],
                                                    ),
                                                    TabItem(
                                                        value="bell",
                                                        icon="bell",
                                                        children=[Text("Notifications.")],
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                ],
                            ),
                        ],
                    ),
                ],
            ),
            # BlockQuote Section
            Card(
                class_name="mb-6",
                children=[
                    CardHeader(
                        children=[
                            CardTitle("BlockQuote"),
                            CardDescription(
                                "Styled quotation blocks with optional icon, color, and attribution"
                            ),
                        ]
                    ),
                    CardContent(
                        children=[
                            Column(
                                gap=4,
                                children=[
                                    # Named color variants with icons
                                    Row(
                                        gap=4,
                                        wrap=True,
                                        children=[
                                            BlockQuote(
                                                "Doth mother know you weareth her drapes?",
                                                cite="Ironman",
                                                color="default",
                                            ),
                                            BlockQuote(
                                                "With great power comes great responsibility.",
                                                cite="Uncle Ben",
                                                color="success",
                                                icon="check-circle",
                                            ),
                                            BlockQuote(
                                                "Premature optimisation is the root of all evil.",
                                                cite="Donald Knuth",
                                                color="warning",
                                                icon="alert-triangle",
                                            ),
                                        ],
                                    ),
                                    Row(
                                        gap=4,
                                        wrap=True,
                                        children=[
                                            BlockQuote(
                                                "The greatest glory in living lies not in never falling, "
                                                "but in rising every time we fall.",
                                                cite="Nelson Mandela",
                                                color="info",
                                                icon="info",
                                            ),
                                            BlockQuote(
                                                "Something went wrong and the operation could not be completed.",
                                                cite="System Error",
                                                color="destructive",
                                                icon="x-circle",
                                            ),
                                            BlockQuote(
                                                "Be the change you wish to see in the world.",
                                                cite="Mahatma Gandhi",
                                                color="secondary",
                                            ),
                                        ],
                                    ),
                                    # Generic CSS color
                                    BlockQuote(
                                        "Any sufficiently advanced technology is indistinguishable from magic.",
                                        cite="Arthur C. Clarke",
                                        color="oklch(70% 0.15 280)",
                                        icon="zap",
                                        icon_size=24,
                                    ),
                                ],
                            ),
                        ],
                    ),
                ],
            ),
            # Keyboard Shortcut Section
            Card(
                class_name="mb-6",
                children=[
                    CardHeader(
                        children=[
                            CardTitle("Keyboard Shortcut"),
                            CardDescription(
                                "Invisible component that captures global keyboard shortcuts"
                            ),
                        ]
                    ),
                    CardContent(
                        children=[
                            Column(
                                gap=4,
                                children=[
                                    Text(
                                        "Press the shortcuts below anywhere on the page:",
                                        class_name="text-sm text-muted-foreground",
                                    ),
                                    Row(
                                        gap=3,
                                        wrap=True,
                                        children=[
                                            Row(
                                                gap=2,
                                                align="center",
                                                children=[
                                                    Badge(children="Ctrl + Alt + 1"),
                                                    Text("→ fires callback 1", class_name="text-sm text-muted-foreground"),
                                                ],
                                            ),
                                            Row(
                                                gap=2,
                                                align="center",
                                                children=[
                                                    Badge(children="Ctrl + Alt + 2"),
                                                    Text("→ fires callback 2", class_name="text-sm text-muted-foreground"),
                                                ],
                                            ),
                                        ],
                                    ),
                                    Text(
                                        "Last fired: —",
                                        id="ks-demo-status",
                                        class_name="text-sm font-mono text-primary",
                                    ),
                                    # The invisible KeyboardShortcut component
                                    KeyboardShortcut(
                                        shortcuts={
                                            "ctrl+alt+1": ctx.callback(on_shortcut, key="Ctrl+Alt+1"),
                                            "ctrl+alt+2": ctx.callback(on_shortcut, key="Ctrl+Alt+2"),
                                        },
                                        priority=5,
                                        prevent_default=True,
                                    ),
                                ],
                            ),
                        ],
                    ),
                ],
            ),
            # Pagination
            Row(
                justify="center",
                class_name="mt-8",
                children=[
                    render_pagination(ctx, current_page),
                ],
            ),
            Container(
                [
                    Text("Resizable Panels Example", class_name="text-lg font-medium"),
                    ResizablePanelGroup(
                        direction="horizontal",
                        children=[
                            ResizablePanel(
                                min_size=20,
                                default_size=50,
                                children=[Text("Resizable Panel 1 (50%)")],
                                class_name="bg-card p-4",
                            ),
                            ResizableHandle(with_handle=True),
                            ResizablePanel(
                                min_size=20,
                                default_size=50,
                                children=[
                                    ResizablePanelGroup(
                                        direction="vertical",
                                        children=[
                                            ResizablePanel(
                                                min_size=20,
                                                default_size=70,
                                                children=[Text("Resizable Panel 2 (70%)")],
                                                class_name="bg-card p-4",
                                            ),
                                            ResizableHandle(with_handle=True),
                                            ResizablePanel(
                                                min_size=20,
                                                default_size=30,
                                                children=[Text("Resizable Panel 3 (30%)")],
                                                class_name="bg-card p-4",
                                            ),
                                        ],
                                        style={"height": "400px", "width": "100%"},
                                    )
                                ],
                                class_name="bg-card",
                            ),
                        ],
                        class_name="border rounded-lg",
                        style={"width": "100%"},
                    ),
                ],
                class_name="mt-8 w-full",
            ),
            Row(
                justify="center",
                class_name="my-8",
                children=[
                    Text(
                        "© 2024 Refast Framework. All rights reserved.",
                        class_name="text-sm text-muted-foreground",
                        extra_props={
                            "contenteditable": "true",
                            "on_key_down": ctx.callback(generic_callback, msg="Please, dont edit that!")
                        },
                    )
                ],
            ),
        ],
    )


# Create FastAPI app and include Refast
app = FastAPI()
app.include_router(ui.router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
