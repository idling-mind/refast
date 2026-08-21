# ruff: noqa: E501
from datetime import datetime

from fastapi import FastAPI

from refast import Context, RefastApp
from refast.components import (
    Button,
    Card,
    CardContent,
    CardHeader,
    Column,
    Container,
    Grid,
    Heading,
    Input,
    Link,
    Row,
    Text,
)

ui = RefastApp(title="Event Modifiers Showcase", debug=True)


def log_event(ctx: Context, message: str):
    """Add a timestamped event log message."""
    logs = ctx.state.get("logs", [])
    timestamp = datetime.now().strftime("%H:%M:%S")
    logs.append(f"[{timestamp}] {message}")
    ctx.state["logs"] = logs


def render_logs(ctx: Context) -> Column:
    """Helper to render log entries."""
    logs = ctx.state.get("logs", [])
    if not logs:
        return Column(
            [
                Text(
                    "No events received yet. Click the interactive elements to trigger logs.",
                    class_name="text-muted-foreground italic text-xs",
                )
            ],
            id="log-container",
            class_name="bg-zinc-950 p-4 rounded-md border border-zinc-800 h-64 overflow-y-auto flex items-center justify-center",
        )

    return Column(
        [
            Text(
                log,
                class_name="font-mono text-[11px] text-emerald-400 py-1 border-b border-zinc-800 last:border-0",
            )
            for log in reversed(logs)
        ],
        id="log-container",
        class_name="bg-zinc-950 p-4 rounded-md border border-zinc-800 h-64 overflow-y-auto",
    )


# --- Callback Handlers ---


async def clear_logs(ctx: Context):
    ctx.state["logs"] = []
    await ctx.replace("log-container", render_logs(ctx))


# Card 1 handlers (Stop Propagation)
async def handle_outer_click(ctx: Context):
    log_event(ctx, "💥 Outer Card Click handler fired (bubbles)")
    await ctx.replace("log-container", render_logs(ctx))


async def handle_inner_bubble(ctx: Context):
    log_event(ctx, "🔵 Inner Button Click fired (Normal - will bubble)")
    await ctx.replace("log-container", render_logs(ctx))


async def handle_inner_stop(ctx: Context):
    log_event(ctx, "🔒 Inner Button Click fired (stop_propagation=True - propagation stopped)")
    await ctx.replace("log-container", render_logs(ctx))


# Card 2 handlers (Prevent Default on Link)
async def handle_default_link(ctx: Context):
    log_event(
        ctx,
        "🔗 Link Callback fired! (prevent_default=True - browser navigation suppressed)",
    )
    await ctx.replace("log-container", render_logs(ctx))


# Card 3 handlers (Checking default_prevented)
async def handle_parent_click(ctx: Context):
    # Retrieve the modifiers from event data
    default_prevented = ctx.event_data.get("default_prevented", False)
    propagation_stopped = ctx.event_data.get("propagation_stopped", False)

    status = f"default_prevented={default_prevented}, propagation_stopped={propagation_stopped}"
    log_event(ctx, f"📦 Parent Container click handler received: [{status}]")
    await ctx.replace("log-container", render_logs(ctx))


async def handle_child_prevent_default(ctx: Context):
    log_event(ctx, "⚠️ Child Button clicked & prevented default behavior")
    await ctx.replace("log-container", render_logs(ctx))


# Card 4 handlers (Keyboard modifiers)
async def handle_keydown_enter(ctx: Context):
    log_event(ctx, "⌨️ Input KeyDown Callback: 'Enter' captured and default behavior prevented!")
    await ctx.replace("log-container", render_logs(ctx))


@ui.page("/")
def show_modifiers(ctx: Context):
    return Container(
        [
            # Header
            Column(
                [
                    Heading(
                        "Event Modifiers Showcase",
                        level=1,
                        class_name="text-3xl font-extrabold tracking-tight",
                    ),
                    Text(
                        "Demonstrating native `stop_propagation` and `prevent_default` event modifiers in Refast.",
                        class_name="text-muted-foreground text-sm max-w-2xl mt-1",
                    ),
                ],
                class_name="py-6 border-b mb-8",
            ),
            Grid(
                [
                    # Left side: Interactive Examples
                    Column(
                        [
                            # Card 1: Propagation Controls
                            Card(
                                [
                                    CardHeader(
                                        title="1. Event Bubbling & stop_propagation",
                                        description="Demonstrates stopping click propagation to outer components.",
                                    ),
                                    # Clickable card wrapper (handles bubbles)
                                    CardContent(
                                        [
                                            Container(
                                                [
                                                    Text(
                                                        "Clicking inside this card triggers the Card's click handler unless propagation is stopped.",
                                                        class_name="text-xs text-muted-foreground mb-4 block",
                                                    ),
                                                    Row(
                                                        [
                                                            Button(
                                                                "Normal Click (Bubbles)",
                                                                on_click=ctx.callback(
                                                                    handle_inner_bubble
                                                                ),
                                                                variant="outline",
                                                                size="sm",
                                                            ),
                                                            Button(
                                                                "Stop Propagation",
                                                                on_click=ctx.callback(
                                                                    handle_inner_stop,
                                                                    stop_propagation=True,
                                                                ),
                                                                variant="default",
                                                                size="sm",
                                                            ),
                                                        ],
                                                        gap=3,
                                                    ),
                                                ],
                                                on_click=ctx.callback(handle_outer_click),
                                                class_name="p-4 rounded-md border border-dashed hover:bg-muted/30 transition-colors cursor-pointer",
                                            )
                                        ]
                                    ),
                                ],
                                class_name="shadow-sm",
                            ),
                            # Card 2: Prevent Default Navigation
                            Card(
                                [
                                    CardHeader(
                                        title="2. prevent_default Navigation Control",
                                        description="Preventing default anchor/link action to execute a server callback instead.",
                                    ),
                                    CardContent(
                                        [
                                            Column(
                                                [
                                                    Row(
                                                        [
                                                            Text("Standard Link:"),
                                                            Link(
                                                                text="Go to Google (Normal Navigation)",
                                                                href="https://google.com",
                                                                target="_blank",
                                                                class_name="text-xs text-blue-500 hover:underline",
                                                            ),
                                                        ],
                                                        justify="between",
                                                    ),
                                                    Row(
                                                        [
                                                            Text("Modified Link:"),
                                                            Link(
                                                                text="Execute Server Callback Only",
                                                                href="https://google.com",
                                                                on_click=ctx.callback(
                                                                    handle_default_link,
                                                                    prevent_default=True,
                                                                ),
                                                                class_name="text-xs text-indigo-500 hover:underline cursor-pointer",
                                                            ),
                                                        ],
                                                        justify="between",
                                                        class_name="mt-3",
                                                    ),
                                                ]
                                            )
                                        ]
                                    ),
                                ],
                                class_name="shadow-sm",
                            ),
                            # Card 3: Inspecting Modifier State
                            Card(
                                [
                                    CardHeader(
                                        title="3. Inspecting Modifier State",
                                        description="Accessing default_prevented and propagation_stopped on outer container event data.",
                                    ),
                                    CardContent(
                                        [
                                            Container(
                                                [
                                                    Text(
                                                        "Clicking the child button below triggers its handler and bubbles. The parent handler inspects if the event default was prevented.",
                                                        class_name="text-xs text-muted-foreground mb-4 block",
                                                    ),
                                                    Button(
                                                        "Click & Prevent Default",
                                                        on_click=ctx.callback(
                                                            handle_child_prevent_default,
                                                            prevent_default=True,
                                                        ),
                                                        variant="secondary",
                                                        size="sm",
                                                    ),
                                                ],
                                                on_click=ctx.callback(handle_parent_click),
                                                class_name="p-4 rounded-md border border-dashed hover:bg-muted/30 transition-colors cursor-pointer",
                                            )
                                        ]
                                    ),
                                ],
                                class_name="shadow-sm",
                            ),
                            # Card 4: Keyboard Event Modifiers
                            Card(
                                [
                                    CardHeader(
                                        title="4. KeyDown Modifiers",
                                        description="Capturing keyboard combinations and suppressing default actions.",
                                    ),
                                    CardContent(
                                        [
                                            Column(
                                                [
                                                    Text(
                                                        "Type in the input below and press 'Enter'. It captures the event and prevents default input submission.",
                                                        class_name="text-xs text-muted-foreground mb-3 block",
                                                    ),
                                                    Input(
                                                        placeholder="Press Enter here...",
                                                        on_keydown=ctx.js(
                                                            "if (event.key === 'Enter') { refast.invoke(args.on_enter); }",
                                                            on_enter=ctx.callback(
                                                                handle_keydown_enter
                                                            ),
                                                            prevent_default=True,
                                                        ),
                                                    ),
                                                ]
                                            )
                                        ]
                                    ),
                                ],
                                class_name="shadow-sm",
                            ),
                        ],
                        gap=6,
                        class_name="md:col-span-2",
                    ),
                    # Right side: Event Log console
                    Column(
                        [
                            Card(
                                [
                                    CardHeader(
                                        title="Event Log Console",
                                        description="Real-time log of events triggered on the page.",
                                    ),
                                    CardContent(
                                        [
                                            render_logs(ctx),
                                            Row(
                                                [
                                                    Button(
                                                        "Clear Logs",
                                                        on_click=ctx.callback(clear_logs),
                                                        variant="ghost",
                                                        size="xs",
                                                    )
                                                ],
                                                justify="end",
                                                class_name="mt-3",
                                            ),
                                        ]
                                    ),
                                ],
                                class_name="shadow-md sticky top-6 h-fit border-zinc-800",
                            )
                        ],
                        class_name="md:col-span-1",
                    ),
                ],
                columns="1 md:grid-cols-3",
                gap=6,
            ),
        ],
        class_name="container mx-auto px-4 max-w-6xl pb-16",
    )


app = FastAPI()
app.include_router(ui.router)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
