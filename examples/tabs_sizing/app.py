"""
Tabs Sizing and Layout Demo

Demonstrates the use of horizontal and vertical tabs, sizing options,
and how to control the width of the overall Tabs component and the
tab list sidebar triggers.

Run with:
    cd examples/tabs_sizing
    uvicorn app:app --reload
"""

from fastapi import FastAPI
from refast import Context, RefastApp
from refast.components import (
    Card,
    CardContent,
    CardHeader,
    Container,
    Heading,
    Paragraph,
    Row,
    Column,
    Tabs,
    TabItem,
    Text,
)

ui = RefastApp(title="Tabs Sizing & Layout Demo")

@ui.page("/")
async def main_page(ctx: Context):
    return Container(
        class_name="max-w-6xl py-12 px-4 mx-auto",
        children=[
            # Header
            Container(
                class_name="text-center mb-12",
                children=[
                    Heading(
                        "Tabs Sizing & Layout Control",
                        level=1,
                        class_name="text-4xl font-extrabold tracking-tight mb-3",
                    ),
                    Paragraph(
                        "Configure horizontal vs. vertical layouts, set custom size parameters, "
                        "and control width constraints for both the tabs component and the trigger lists.",
                        class_name="text-muted-foreground max-w-2xl mx-auto text-lg",
                    ),
                ],
            ),

            # Showcase Layout Grid
            Column(
                gap=8,
                children=[
                    # 1. Standard Horizontal Tabs
                    Card(
                        children=[
                            CardHeader("1. Standard Horizontal Tabs"),
                            CardContent(
                                children=[
                                    Paragraph("Horizontal tabs switch between views. You can control the size of triggers using the `size` prop ('xs', 'sm', 'md', 'lg', 'xl'):", class_name="mb-4 text-sm text-muted-foreground"),
                                    Tabs(
                                        default_value="home",
                                        size="lg",
                                        children=[
                                            TabItem(value="home", label="Home", icon="home", children=[Text("Home tab content here. Size is set to 'lg'.")]),
                                            TabItem(value="settings", label="Settings", icon="settings", children=[Text("Settings tab content. Customize preferences.")]),
                                            TabItem(value="profile", label="Profile", icon="user", children=[Text("Profile page information.")]),
                                        ]
                                    )
                                ]
                            )
                        ]
                    ),

                    # 2. Vertical Tabs (Stretched TabItems)
                    Card(
                        children=[
                            CardHeader("2. Vertical Tabs (Full Width TabItems)"),
                            CardContent(
                                children=[
                                    Paragraph("When vertical direction is active, the tab triggers are displayed as a sidebar. Labeled items automatically stretch to fill the width of the list container:", class_name="mb-4 text-sm text-muted-foreground"),
                                    Tabs(
                                        default_value="overview",
                                        direction="vertical",
                                        children=[
                                            TabItem(value="overview", label="Overview", icon="activity", children=[Text("Overview section: tab items are now full width inside the sidebar.")]),
                                            TabItem(value="analytics", label="Analytics Dashboard", icon="bar-chart", children=[Text("Analytics section: wide tab button stretches seamlessly.")]),
                                            TabItem(value="security", label="Security & Access", icon="shield", children=[Text("Security section: controls and tokens.")]),
                                        ]
                                    )
                                ]
                            )
                        ]
                    ),

                    # 3. Custom Width Control
                    Card(
                        children=[
                            CardHeader("3. Custom Width Control (Tabs & Sidebar)"),
                            CardContent(
                                children=[
                                    Paragraph(
                                        "You can control the overall Tabs component width using `style` or `class_name` on the `Tabs`. "
                                        "Additionally, use `tab_list_class_name` or `tab_list_style` to configure the width of the triggers sidebar (e.g. `w-64` or `250px`):",
                                        class_name="mb-4 text-sm text-muted-foreground"
                                    ),
                                    Tabs(
                                        default_value="doc1",
                                        direction="vertical",
                                        # Limit overall width
                                        style={"width": "100%", "maxWidth": "700px"},
                                        # Set custom width for the sidebar
                                        tab_list_style={"width": "220px"},
                                        tab_list_class_name="border border-border",
                                        children=[
                                            TabItem(value="doc1", label="Documentation", icon="file-text", children=[Text("Documentation content. Sidebar is locked to exactly 220px width.")]),
                                            TabItem(value="doc2", label="Tutorials", icon="book-open", children=[Text("Tutorial steps and guides.")]),
                                            TabItem(value="doc3", label="API Reference", icon="code", children=[Text("Interactive API explorer.")]),
                                        ]
                                    )
                                ]
                            )
                        ]
                    ),

                    # 4. Icon-Only Vertical Tabs (Centered alignment)
                    Card(
                        children=[
                            CardHeader("4. Icon-Only Vertical Tabs"),
                            CardContent(
                                children=[
                                    Paragraph("If vertical tabs contain no text labels (icon-only), they automatically align to the center (`self-center`) and remain square:", class_name="mb-4 text-sm text-muted-foreground"),
                                    Tabs(
                                        default_value="mail",
                                        direction="vertical",
                                        size="xl",
                                        children=[
                                            TabItem(value="mail", label="", icon="mail", children=[Text("Inbox folder messages.")]),
                                            TabItem(value="sent", label="", icon="send", children=[Text("Outbox sent messages.")]),
                                            TabItem(value="trash", label="", icon="trash-2", children=[Text("Recycle bin items.")]),
                                        ]
                                    )
                                ]
                            )
                        ]
                    ),

                    # 5. Full-Width Horizontal Tabs (Stretched triggers)
                    Card(
                        children=[
                            CardHeader("5. Full-Width Horizontal Tabs"),
                            CardContent(
                                children=[
                                    Paragraph("Horizontal tabs can span the full width of their container, stretching triggers to fill the space equally using the `stretch` parameter:", class_name="mb-4 text-sm text-muted-foreground"),
                                    Tabs(
                                        default_value="tab1",
                                        direction="horizontal",
                                        stretch=True,
                                        children=[
                                            TabItem(value="tab1", label="Tab 1", children=[Text("Content for Tab 1. Buttons stretch to divide the horizontal space equally.")]),
                                            TabItem(value="tab2", label="Tab 2", children=[Text("Content for Tab 2. Equal width alignment.")]),
                                            TabItem(value="tab3", label="Tab 3", children=[Text("Content for Tab 3. Equal width alignment.")]),
                                        ]
                                    )
                                ]
                            )
                        ]
                    ),
                ]
            )
        ]
    )

app = FastAPI()
app.include_router(ui.router)
