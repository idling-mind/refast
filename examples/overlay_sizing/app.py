"""
Overlay Sizing Demo

Demonstrates the use of `width`, `height`, `max_width`, and `max_height`
attributes to control the size of Dialog, Sheet, and Drawer components.

Run with:
    cd examples/overlay_sizing
    uvicorn app:app --reload
"""

from fastapi import FastAPI

from refast import Context, RefastApp
from refast.components import (
    Button,
    Card,
    CardContent,
    CardHeader,
    Container,
    Dialog,
    DialogAction,
    DialogCancel,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Drawer,
    DrawerClose,
    DrawerContent,
    DrawerDescription,
    DrawerFooter,
    DrawerHeader,
    DrawerTitle,
    Grid,
    Heading,
    Paragraph,
    Sheet,
    SheetClose,
    SheetContent,
    SheetDescription,
    SheetFooter,
    SheetHeader,
    SheetTitle,
)

ui = RefastApp(title="Overlay Sizing Demo")

# Unique IDs for overlays
DIALOG_SMALL = "dialog-small"
DIALOG_LARGE = "dialog-large"
DIALOG_CUSTOM = "dialog-custom"

SHEET_WIDE_RIGHT = "sheet-wide-right"
SHEET_NARROW_LEFT = "sheet-narrow-left"
SHEET_TALL_BOTTOM = "sheet-tall-bottom"

DRAWER_SLIM = "drawer-slim"
DRAWER_TALL = "drawer-tall"


@ui.page("/")
async def main_page(ctx: Context):
    return Container(
        class_name="max-w-5xl py-12 px-4 mx-auto",
        children=[
            # Header section
            Container(
                class_name="text-center mb-12",
                children=[
                    Heading(
                        "Overlay Sizing Control",
                        level=1,
                        class_name="text-4xl font-extrabold tracking-tight mb-3",
                    ),
                    Paragraph(
                        "Easily configure precise width, height, max_width, "
                        "and max_height parameters on Dialogs, Sheets, and Drawers.",
                        class_name="text-muted-foreground max-w-2xl mx-auto text-lg",
                    ),
                ],
            ),
            # =========================================================================
            # Overlay Definitions
            # =========================================================================
            # 1. Dialogs
            # Small Dialog (e.g. for quick confirmation)
            Dialog(
                id=DIALOG_SMALL,
                width="350px",
                children=[
                    DialogContent(
                        children=[
                            DialogHeader(
                                [
                                    DialogTitle("Confirm Action"),
                                    DialogDescription("Are you sure you want to delete this item?"),
                                ]
                            ),
                            DialogFooter(
                                [
                                    DialogCancel("Cancel"),
                                    DialogAction(
                                        "Delete",
                                        class_name=(
                                            "bg-destructive text-destructive-foreground "
                                            "hover:bg-destructive/90"
                                        ),
                                    ),
                                ]
                            ),
                        ]
                    )
                ],
            ),
            # Large Wide Dialog (e.g. for media player, dashboards, or data tables)
            Dialog(
                id=DIALOG_LARGE,
                width="90vw",
                max_width="1000px",
                height="80vh",
                children=[
                    DialogContent(
                        children=[
                            DialogHeader(
                                [
                                    DialogTitle("Project Dashboard Preview"),
                                    DialogDescription(
                                        "A wide and tall dialog (90vw / 1000px max-width, "
                                        "80vh height)."
                                    ),
                                ]
                            ),
                            Container(
                                class_name=(
                                    "flex-1 min-h-[300px] border rounded-lg "
                                    "bg-muted/20 p-6 flex items-center "
                                    "justify-center text-center"
                                ),
                                children=[
                                    Paragraph(
                                        "Insert rich dashboard charts, tables, or embeds here.",
                                        class_name="text-muted-foreground",
                                    )
                                ],
                            ),
                            DialogFooter(
                                [
                                    DialogCancel("Close Workspace"),
                                ]
                            ),
                        ]
                    )
                ],
            ),
            # Custom Sized Dialog
            Dialog(
                id=DIALOG_CUSTOM,
                children=[
                    DialogContent(
                        width="500px",
                        height="450px",
                        children=[
                            DialogHeader(
                                [
                                    DialogTitle("Custom Sizing on Content"),
                                    DialogDescription(
                                        "Sized directly on the DialogContent child "
                                        "component (500px x 450px)."
                                    ),
                                ]
                            ),
                            Paragraph(
                                "Setting sizing props on DialogContent is "
                                "ideal when using compositional APIs.",
                                class_name="text-sm text-muted-foreground mt-4",
                            ),
                            DialogFooter(
                                [
                                    DialogCancel("OK"),
                                ]
                            ),
                        ],
                    )
                ],
            ),
            # 2. Sheets
            # Wide Sidebar Sheet on the right side
            Sheet(
                id=SHEET_WIDE_RIGHT,
                children=[
                    SheetContent(
                        side="right",
                        width="600px",
                        max_width="95vw",
                        children=[
                            SheetHeader(
                                [
                                    SheetTitle("Detailed Inspection"),
                                    SheetDescription("A wide sidebar sheet (600px width)."),
                                ]
                            ),
                            Paragraph(
                                "Great for viewing multi-tab settings, "
                                "file metadata, or detailed properties.",
                                class_name="text-muted-foreground my-4",
                            ),
                            SheetFooter(
                                [SheetClose(Button("Close Inspection", class_name="w-full"))]
                            ),
                        ],
                    )
                ],
            ),
            # Narrow Left Sheet
            Sheet(
                id=SHEET_NARROW_LEFT,
                children=[
                    SheetContent(
                        side="left",
                        width="240px",
                        children=[
                            SheetHeader(
                                [
                                    SheetTitle("Short Menu"),
                                    SheetDescription("Narrow left sheet (240px)."),
                                ]
                            ),
                            Paragraph(
                                "Ideal for compact mobile navigation drawers.",
                                class_name="text-xs text-muted-foreground my-4",
                            ),
                            SheetFooter(
                                [SheetClose(Button("Done", variant="outline", class_name="w-full"))]
                            ),
                        ],
                    )
                ],
            ),
            # Tall Bottom Sheet
            Sheet(
                id=SHEET_TALL_BOTTOM,
                children=[
                    SheetContent(
                        side="bottom",
                        height="70vh",
                        children=[
                            SheetHeader(
                                [
                                    SheetTitle("Log Inspector"),
                                    SheetDescription("A tall bottom sheet (70vh height)."),
                                ]
                            ),
                            Paragraph(
                                "Useful for terminal windows, build outputs, or console logs.",
                                class_name="text-sm text-muted-foreground my-4",
                            ),
                            SheetFooter([SheetClose(Button("Close Console", variant="secondary"))]),
                        ],
                    )
                ],
            ),
            # 3. Drawers
            # Slim bottom drawer (restricts height)
            Drawer(
                id=DRAWER_SLIM,
                height="200px",
                children=[
                    DrawerContent(
                        children=[
                            DrawerHeader(
                                [
                                    DrawerTitle("Action Confirmation"),
                                    DrawerDescription("A short drawer (200px height)."),
                                ]
                            ),
                            DrawerFooter(
                                [
                                    DrawerClose(
                                        Button(
                                            "Acknowledge",
                                            variant="outline",
                                            class_name="w-full max-w-xs mx-auto",
                                        )
                                    )
                                ]
                            ),
                        ]
                    )
                ],
            ),
            # Tall bottom drawer
            Drawer(
                id=DRAWER_TALL,
                height="90vh",
                children=[
                    DrawerContent(
                        children=[
                            DrawerHeader(
                                [
                                    DrawerTitle("Full Sheet Drawer"),
                                    DrawerDescription("A tall drawer (90vh height)."),
                                ]
                            ),
                            Container(
                                class_name="p-12 text-center",
                                children=[
                                    Paragraph(
                                        "This drawer covers almost the entire "
                                        "screen, typical for mobile menu structures."
                                    )
                                ],
                            ),
                            DrawerFooter(
                                [
                                    DrawerClose(
                                        Button("Close Drawer", class_name="w-full max-w-xs mx-auto")
                                    )
                                ]
                            ),
                        ]
                    )
                ],
            ),
            # =========================================================================
            # Control Cards Grid
            # =========================================================================
            Grid(
                columns=3,
                gap=8,
                children=[
                    # Dialog sizing controls card
                    Card(
                        class_name="border shadow-md",
                        children=[
                            CardHeader(
                                title="Dialog Sizing",
                                description="Control modal widths and heights",
                            ),
                            CardContent(
                                class_name="flex flex-col gap-3 pt-2",
                                children=[
                                    Button(
                                        "Small Confirmation (350px)",
                                        on_click=ctx.bound_js(DIALOG_SMALL, "open"),
                                    ),
                                    Button(
                                        "Large Dashboard (90vw x 80vh)",
                                        on_click=ctx.bound_js(DIALOG_LARGE, "open"),
                                        variant="outline",
                                    ),
                                    Button(
                                        "Content-configured (500px x 450px)",
                                        on_click=ctx.bound_js(DIALOG_CUSTOM, "open"),
                                        variant="secondary",
                                    ),
                                ],
                            ),
                        ],
                    ),
                    # Sheet sizing controls card
                    Card(
                        class_name="border shadow-md",
                        children=[
                            CardHeader(
                                title="Sheet Sizing",
                                description="Control side slide-out sizing",
                            ),
                            CardContent(
                                class_name="flex flex-col gap-3 pt-2",
                                children=[
                                    Button(
                                        "Wide Sidebar Right (600px)",
                                        on_click=ctx.bound_js(SHEET_WIDE_RIGHT, "open"),
                                    ),
                                    Button(
                                        "Narrow Sidebar Left (240px)",
                                        on_click=ctx.bound_js(SHEET_NARROW_LEFT, "open"),
                                        variant="outline",
                                    ),
                                    Button(
                                        "Tall Bottom Sheet (70vh)",
                                        on_click=ctx.bound_js(SHEET_TALL_BOTTOM, "open"),
                                        variant="secondary",
                                    ),
                                ],
                            ),
                        ],
                    ),
                    # Drawer sizing controls card
                    Card(
                        class_name="border shadow-md",
                        children=[
                            CardHeader(
                                title="Drawer Sizing",
                                description="Control bottom drawer height",
                            ),
                            CardContent(
                                class_name="flex flex-col gap-3 pt-2",
                                children=[
                                    Button(
                                        "Slim Drawer (200px)",
                                        on_click=ctx.bound_js(DRAWER_SLIM, "open"),
                                    ),
                                    Button(
                                        "Tall Drawer (90vh)",
                                        on_click=ctx.bound_js(DRAWER_TALL, "open"),
                                        variant="outline",
                                    ),
                                ],
                            ),
                        ],
                    ),
                ],
            ),
        ],
    )


app = FastAPI()
app.include_router(ui.router)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app)
