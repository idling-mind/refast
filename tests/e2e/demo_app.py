"""Live Refast + FastAPI demo application for Playwright browser E2E UI tests."""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from refast import Context, RefastApp
from refast.components import (
    Button,
    Column,
    Container,
    DataTable,
    Dialog,
    Heading,
    Iframe,
    Input,
    KeyboardShortcut,
    Markdown,
    Row,
    TabItem,
    Tabs,
    Text,
    ThemeSwitcher,
)

E2E_SECRET_KEY = "e2e-test-secret-key-for-playwright-browser-suite-32bytes!"


def create_demo_app() -> tuple[RefastApp, object]:
    """Build the RefastApp and FastAPI ASGI app used by live browser E2E tests."""
    ui = RefastApp(
        title="Refast E2E Test App",
        secret_key=E2E_SECRET_KEY,
    )

    # ------------------------------------------------------------------
    # Callbacks
    # ------------------------------------------------------------------
    async def increment(ctx: Context, step: int = 1) -> None:
        current = int(ctx.state.get("count", 0))
        ctx.state.set("count", current + step)
        await ctx.refresh()

    async def on_shortcut_k(ctx: Context) -> None:
        current = int(ctx.state.get("shortcut_count", 0))
        ctx.state.set("shortcut_count", current + 1)
        ctx.state.set("last_shortcut", "ctrl+k")
        await ctx.refresh()

    async def on_shortcut_a(ctx: Context) -> None:
        current = int(ctx.state.get("select_all_count", 0))
        ctx.state.set("select_all_count", current + 1)
        ctx.state.set("last_shortcut", "ctrl+a")
        await ctx.refresh()

    async def save_ws_note(ctx: Context) -> None:
        ctx.session.set("note", "from-ws")
        await ctx.refresh()

    # ------------------------------------------------------------------
    # Page 1: `/` — Main interactive + XSS + CSP verification page
    # ------------------------------------------------------------------
    @ui.page("/")
    def home(ctx: Context):
        count = int(ctx.state.get("count", 0))
        shortcut_count = int(ctx.state.get("shortcut_count", 0))
        select_all_count = int(ctx.state.get("select_all_count", 0))

        xss_markdown = (
            'Hello <input><svg onload="window.__refastXss=1"></svg>'
            '<Iframe srcdoc="<script>parent.__refastXss=2</script>"></Iframe>'
        )

        return Container(
            id="e2e-root",
            class_name="p-6 space-y-6 max-w-4xl mx-auto",
            children=[
                Row(
                    class_name="items-center justify-between",
                    children=[
                        Heading("Refast Live E2E Suite", level=1, id="page-heading"),
                        ThemeSwitcher(
                            id="demo-theme-switcher",
                            default_theme="light",
                            mode="toggle",
                        ),
                    ],
                ),
                # Counter + server-pinned bound_args
                Column(
                    id="counter-section",
                    class_name="space-y-2",
                    children=[
                        Text(f"Count: {count}", id="counter-value"),
                        Button(
                            "Increment (+5)",
                            id="inc-btn",
                            on_click=ctx.callback(increment, step=5),
                        ),
                    ],
                ),
                # XSS defense: Markdown (allow_html=False) + sandboxed Iframe
                Column(
                    id="xss-section",
                    class_name="space-y-2",
                    children=[
                        Markdown(
                            id="xss-markdown",
                            content=xss_markdown,
                            allow_html=False,
                        ),
                        Iframe(
                            id="test-iframe",
                            title="Sandboxed Test Frame",
                            srcdoc="<script>try{parent.__refastXss=3}catch(e){}</script>",
                            width="240px",
                            height="60px",
                        ),
                    ],
                ),
                # Tabs with keyboard navigation
                Tabs(
                    id="demo-tabs",
                    default_value="tab1",
                    children=[
                        TabItem(
                            value="tab1",
                            label="Overview",
                            children=[Text("Overview Panel Content", id="panel-tab1")],
                        ),
                        TabItem(
                            value="tab2",
                            label="Details",
                            children=[Text("Details Panel Content", id="panel-tab2")],
                        ),
                        TabItem(
                            value="tab3",
                            label="Settings",
                            children=[Text("Settings Panel Content", id="panel-tab3")],
                        ),
                    ],
                ),
                # DataTable with numeric column sorting
                DataTable(
                    id="demo-table",
                    columns=[
                        {"key": "name", "header": "Name", "sortable": True},
                        {"key": "score", "header": "Score", "sortable": True},
                    ],
                    data=[
                        {"name": "Item Ten", "score": 10},
                        {"name": "Item Two", "score": 2},
                        {"name": "Item Hundred", "score": 100},
                        {"name": "Item Twenty", "score": 20},
                    ],
                    sortable=True,
                    filterable=False,
                    paginated=False,
                ),
                # Dialog
                Dialog(
                    id="edit-dialog",
                    title="Edit Profile",
                    description="Update your profile information.",
                    trigger=Button("Open Edit Profile", id="open-dialog-btn"),
                    children=[
                        Text("Edit Profile Body Content", id="dialog-body-content"),
                    ],
                ),
                # KeyboardShortcut + Input focus protection
                Column(
                    id="shortcut-section",
                    class_name="space-y-2",
                    children=[
                        Input(
                            id="text-input",
                            placeholder="Focus here to test input shortcuts",
                            default_value="selectable text",
                        ),
                        Text(f"Shortcut K count: {shortcut_count}", id="shortcut-k-status"),
                        Text(f"Shortcut A count: {select_all_count}", id="shortcut-a-status"),
                        KeyboardShortcut(
                            id="demo-shortcuts",
                            shortcuts={
                                "ctrl+k": ctx.callback(on_shortcut_k),
                                "ctrl+a": ctx.callback(on_shortcut_a),
                            },
                        ),
                    ],
                ),
            ],
        )

    # ------------------------------------------------------------------
    # Page 2: `/session-page` — Session persistence across HTTP -> WS -> reload
    # ------------------------------------------------------------------
    @ui.page("/session-page")
    def session_page(ctx: Context):
        user = ctx.session.get("user", "anonymous")
        note = ctx.session.get("note", "none")

        return Container(
            id="session-root",
            class_name="p-6 space-y-4",
            children=[
                Heading("Session Persistence Test", level=1, id="session-heading"),
                Text(f"Signed in as: {user}", id="session-user"),
                Text(f"Note: {note}", id="session-note"),
                Button(
                    "Save WS Note",
                    id="save-ws-note-btn",
                    on_click=ctx.callback(save_ws_note),
                ),
            ],
        )

    fastapi_app = ui.create_fastapi_app(
        enable_security=True,
        enable_sessions=True,
    )

    # Register HTTP /login route ahead of Refast's catch-all `/{path:path}` route
    @fastapi_app.get("/login")
    async def login(request: Request, user: str = "alice") -> JSONResponse:
        request.state.session.set("user", user)
        return JSONResponse({"ok": True, "user": user})

    fastapi_app.router.routes.insert(0, fastapi_app.router.routes.pop())

    return ui, fastapi_app


ui, app = create_demo_app()
