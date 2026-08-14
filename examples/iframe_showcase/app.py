from fastapi import FastAPI

from refast import Context, RefastApp
from refast.components import (
    Button,
    Card,
    CardContent,
    CardDescription,
    CardHeader,
    CardTitle,
    Column,
    Heading,
    Iframe,
    Input,
    Paragraph,
    Row,
    Select,
    Separator,
    Text,
)

ui = RefastApp(title="Refast Iframe Showcase", debug=True)


async def update_iframe(ctx: Context):
    """Update the iframe properties dynamically based on control inputs."""
    # Resolve actual prop values from input state if saved
    saved_src = ctx.state.get("src", "https://www.wikipedia.org")
    saved_width = ctx.state.get("width", "100%")
    saved_height = ctx.state.get("height", "400")
    saved_loading = ctx.state.get("loading", "lazy")

    await ctx.show_toast("Updating iframe with new properties...", variant="info")

    # Update iframe properties dynamically
    await ctx.update_props(
        "showcase-iframe",
        {
            "src":saved_src,
            "width":saved_width,
            "height":f"{saved_height}px" if saved_height.isdigit() else saved_height,
            "loading":saved_loading,
        }
    )


async def handle_src_change(ctx: Context):
    val = ctx.event_data.get("value")
    ctx.state.set("src", val)
    await update_iframe(ctx)


async def handle_width_change(ctx: Context):
    val = ctx.event_data.get("value")
    ctx.state.set("width", val)
    await update_iframe(ctx)


async def handle_height_change(ctx: Context):
    val = ctx.event_data.get("value")
    ctx.state.set("height", val)
    await update_iframe(ctx)


async def handle_loading_change(ctx: Context):
    val = ctx.event_data.get("value")
    ctx.state.set("loading", val)
    await update_iframe(ctx)


async def load_preset_srcdoc(ctx: Context, preset_name: str):
    """Load predefined HTML content via the srcdoc property."""
    presets = {
        "welcome": (
            '<div style="font-family: system-ui, -apple-system, sans-serif; '
            "padding: 20px; background: linear-gradient(135deg, #667eea 0%, "
            '#764ba2 100%); color: white; border-radius: 8px; text-align: center;">'
            '<h1 style="margin-top: 0;">Welcome to Inline HTML!</h1>'
            "<p>This content is loaded directly via the "
            "<strong>srcdoc</strong> prop of the Refast Iframe component.</p>"
            '<p style="font-size: 0.9rem; opacity: 0.8;">'
            "No external HTTP request was made to load this document.</p>"
            "</div>"
        ),
        "interactive": (
            '<div style="font-family: system-ui, -apple-system, sans-serif; '
            "padding: 20px; background-color: #f3f4f6; color: #1f2937; "
            'border-radius: 8px; border: 2px dashed #9ca3af;">'
            '<h3 style="margin-top: 0; color: #4f46e5;">'
            "Dynamic Iframe Form Sandbox</h3>"
            "<p>You can write custom Javascript here and it runs "
            "isolated depending on the sandbox attribute.</p>"
            '<button onclick="alert(\'Hello from inside the Iframe Sandbox!\')" '
            'style="background-color: #4f46e5; color: white; border: none; '
            'padding: 8px 16px; border-radius: 4px; cursor: pointer;">'
            "Click Me to Trigger JS Alert"
            "</button>"
            "</div>"
        ),
    }

    html_content = presets.get(preset_name, "")
    await ctx.show_toast(f"Loading '{preset_name}' srcdoc preset", variant="success")

    # Update iframe to use srcdoc (clearing src)
    await ctx.update_props(
        "showcase-iframe",
        {
        "src":None,
        "srcdoc":html_content,
        }
    )


@ui.page("/")
def home(ctx: Context):
    # Default state values
    ctx.state.set("src", "https://www.wikipedia.org")
    ctx.state.set("width", "100%")
    ctx.state.set("height", "400")
    ctx.state.set("loading", "lazy")

    return Column(
        [
            Heading("Refast Iframe Showcase", level=1, class_name="mb-2 text-indigo-600"),
            Paragraph(
                "Demonstrate embedding external web pages and raw HTML content directly within "
                "Refast applications using the Iframe component.",
                class_name="text-muted-foreground mb-6",
            ),
            Row(
                [
                    # Controls Card (Left side)
                    Card(
                        [
                            CardHeader(
                                children=[
                                    CardTitle("Iframe Properties"),
                                    CardDescription("Configure the Iframe parameters dynamically."),
                                ]
                            ),
                            CardContent(
                                [
                                    Column(
                                        [
                                            # External URL Src Input
                                            Text(
                                                "External Source URL (src):",
                                                class_name="font-semibold text-sm",
                                            ),
                                            Input(
                                                value="https://www.wikipedia.org",
                                                placeholder="https://example.com",
                                                on_change=ctx.callback(handle_src_change),
                                                class_name="mb-4",
                                            ),

                                            # Width Input
                                            Text(
                                                "Width (e.g. 100% or pixels):",
                                                class_name="font-semibold text-sm",
                                            ),
                                            Input(
                                                value="100%",
                                                placeholder="100% or 600px",
                                                on_change=ctx.callback(handle_width_change),
                                                class_name="mb-4",
                                            ),

                                            # Height Input
                                            Text(
                                                "Height (in pixels):",
                                                class_name="font-semibold text-sm",
                                            ),
                                            Input(
                                                value="400",
                                                placeholder="e.g. 400",
                                                on_change=ctx.callback(handle_height_change),
                                                class_name="mb-4",
                                            ),

                                            # Loading Selection
                                            Text(
                                                "Loading Mode:",
                                                class_name="font-semibold text-sm",
                                            ),
                                            Select(
                                                value="lazy",
                                                options=[
                                                    {"label":"Lazy Load (default)", "value":"lazy"},
                                                    {"label":"Eager Load", "value": "eager"},
                                                ],
                                                on_change=ctx.callback(handle_loading_change),
                                                class_name="mb-4",
                                            ),

                                            Separator(class_name="my-4"),

                                            # Srcdoc preset loaders
                                            Text(
                                                "HTML Presets (srcdoc):",
                                                class_name="font-semibold text-sm mb-2",
                                            ),
                                            Row(
                                                [
                                                    Button(
                                                        "Load Welcome card",
                                                        on_click=ctx.callback(
                                                            load_preset_srcdoc,
                                                            preset_name="welcome",
                                                        ),
                                                        variant="outline",
                                                        size="sm",
                                                    ),
                                                    Button(
                                                        "Load Sandbox button",
                                                        on_click=ctx.callback(
                                                            load_preset_srcdoc,
                                                            preset_name="interactive"
                                                        ),
                                                        variant="outline",
                                                        size="sm",
                                                    ),
                                                ],
                                                gap=2,
                                                class_name="mb-4",
                                            ),
                                        ]
                                    )
                                ]
                            ),
                        ],
                        class_name="w-full md:w-1/3 shadow-md",
                    ),
                    # Iframe Preview Card (Right side)
                    Card(
                        [
                            CardHeader(
                                children=[
                                    CardTitle("Live Preview Pane"),
                                    CardDescription(
                                        "Refast components render in the canvas below."
                                    ),
                                ]
                            ),
                            CardContent(
                                [
                                    Column(
                                        [
                                            # The Iframe Component being showcased
                                            Iframe(
                                                id="showcase-iframe",
                                                src="https://www.wikipedia.org",
                                                title="Refast Live Iframe Preview",
                                                width="100%",
                                                height="400px",
                                                sandbox="allow-scripts allow-modals allow-forms",
                                                class_name=(
                                                    "border rounded-md shadow-inner "
                                                    "bg-white w-full"
                                                ),
                                            )
                                        ]
                                    )
                                ]
                            ),
                        ],
                        class_name="w-full md:w-2/3 shadow-lg",
                    ),
                ],
                gap=6,
                class_name="items-start",
            ),
        ],
        class_name="container mx-auto p-6 max-w-7xl",
    )


app = FastAPI()
app.include_router(ui.router)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
