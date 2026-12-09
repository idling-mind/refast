"""Wave 3-A unit tests for component safety, chart parity, URLs, Markdown, and traversal."""

import concurrent.futures

import pytest

from refast.components.base import Container, Text, serialize_action
from refast.components.registry import (
    ReactComponent,
    clear_registry,
    get_component,
    list_components,
    register_component,
)
from refast.components.shadcn.charts import (
    Area,
    AreaChart,
    Bar,
    BarChart,
    Brush,
    CartesianGrid,
    Cell,
    ChartConfig,
    ChartContainer,
    ChartLegend,
    ChartLegendContent,
    ChartStyle,
    ChartTooltip,
    ChartTooltipContent,
    ComposedChart,
    ErrorBar,
    Funnel,
    FunnelChart,
    Label,
    LabelList,
    Line,
    LineChart,
    Pie,
    PieChart,
    PieLabel,
    PolarAngleAxis,
    PolarGrid,
    PolarRadiusAxis,
    Radar,
    RadarChart,
    RadialBar,
    RadialBarChart,
    ReferenceArea,
    ReferenceDot,
    ReferenceLine,
    Sankey,
    Scatter,
    ScatterChart,
    Sector,
    Treemap,
    XAxis,
    YAxis,
    ZAxis,
)
from refast.components.shadcn.data_display import Badge, DataTable
from refast.components.shadcn.feedback import ConnectionStatus
from refast.components.shadcn.navigation import (
    BreadcrumbLink,
    MenubarContent,
    MenubarItem,
    MenubarMenu,
    MenubarTrigger,
    NavigationMenuLink,
    PaginationLink,
    PaginationNext,
    PaginationPrevious,
    SidebarMenuButton,
    SidebarMenuSubButton,
)
from refast.components.shadcn.overlay import (
    Dialog,
    DialogTrigger,
    DrawerClose,
    DrawerTrigger,
    HoverCard,
    HoverCardTrigger,
    Popover,
    PopoverTrigger,
    SheetClose,
)
from refast.components.shadcn.typography import (
    BlockQuote,
    Code,
    Heading,
    Link,
    Markdown,
    Paragraph,
)
from refast.components.shadcn.utility import Collapsible, Empty, Iframe
from refast.components.slot import Slot


class _FakeCallback:
    def __init__(self, cid: str = "cb-w3a"):
        self.cid = cid

    def serialize(self):
        return {"callbackId": self.cid}


class TestBaseComponentPurityAndSafety:
    """CRIT / HIGH-17 tests for base Component, ReactComponent, Slot, and registry."""

    def test_render_children_does_not_mutate_non_list_children(self):
        single = Text("only")
        c = Container()
        c._children = single  # type: ignore[assignment]
        rendered = c.render()
        assert rendered["children"][0]["children"] == ["only"]
        # Must remain the original single Component, not mutated in place to a list
        assert c._children is single

        c_str = Container()
        c_str._children = "hello"  # type: ignore[assignment]
        assert c_str.render()["children"] == ["hello"]
        assert c_str._children == "hello"

        c_none = Container()
        c_none._children = None  # type: ignore[assignment]
        assert c_none.render()["children"] == []
        assert c_none._children is None

    def test_render_detects_direct_cycle(self):
        c = Container(id="self-cycle")
        c.add_children(c)
        with pytest.raises(ValueError, match="Circular component reference"):
            c.render()

    def test_render_detects_mutual_cycle(self):
        a = Container(id="a")
        b = Container(id="b", children=[a])
        a.add_children(b)
        with pytest.raises(ValueError, match="Circular component reference"):
            a.render()

    def test_render_detects_cycle_via_auxiliary_component_attr(self):
        slot = Slot(id="s")
        slot.fallback = slot
        with pytest.raises(ValueError, match="Circular component reference"):
            slot.render()

        d = Dialog(id="d")
        d.trigger = d
        with pytest.raises(ValueError, match="Circular component reference"):
            d.render()

    def test_render_max_depth_guard(self):
        node: Container | Text = Text("leaf")
        for i in range(135):
            node = Container(id=f"c-{i}", children=[node])
        with pytest.raises(ValueError, match="Maximum component render depth"):
            node.render()

    def test_render_allows_non_cyclic_shared_dag_sibling(self):
        shared = Text("shared")
        root = Container(children=[shared, shared])
        rendered = root.render()
        assert len(rendered["children"]) == 2
        assert rendered["children"][0]["children"] == ["shared"]
        assert rendered["children"][1]["children"] == ["shared"]

    def test_serialize_action_handles_various_inputs(self):
        assert serialize_action(None) is None
        assert serialize_action(_FakeCallback("abc")) == {"callbackId": "abc"}
        assert serialize_action({"callbackId": "raw"}) == {"callbackId": "raw"}

        class _NonCallableSerialize:
            serialize = "not-callable"

        obj = _NonCallableSerialize()
        assert serialize_action(obj) is obj

    def test_react_component_forwards_style_parent_style_and_extra_props(self):
        class CustomWidget(ReactComponent):
            component_type = "CustomWidget"

        comp = CustomWidget(
            props={"title": "hi"},
            events={"onClick": _FakeCallback("evt")},
            style={"color": "red"},
            parent_style={"margin": "4px"},
            extra_props={"on_custom": _FakeCallback("extra"), "data_x": 1},
        )
        rendered = comp.render()
        assert rendered["props"]["style"] == {"color": "red"}
        assert rendered["props"]["parent_style"] == {"margin": "4px"}
        assert rendered["props"]["on_custom"] == {"callbackId": "extra"}
        assert rendered["props"]["data_x"] == 1
        assert rendered["props"]["on_click"] == {"callbackId": "evt"}

    def test_slot_forwards_style_parent_style_and_serialized_extra_props(self):
        slot = Slot(
            id="s1",
            style={"minHeight": "50px"},
            parent_style={"flex": 1},
            extra_props={"on_ready": _FakeCallback("slot-cb"), "data_slot": "main"},
        )
        rendered = slot.render()
        assert rendered["props"]["style"] == {"minHeight": "50px"}
        assert rendered["props"]["parent_style"] == {"flex": 1}
        assert rendered["props"]["on_ready"] == {"callbackId": "slot-cb"}
        assert rendered["props"]["data_slot"] == "main"

    def test_registry_thread_safety(self):
        clear_registry()
        try:

            def worker(idx: int) -> str:
                name = f"ThreadComp_{idx}"

                @register_component(name, package=f"pkg-{idx}")
                class _Comp(ReactComponent):
                    pass

                reg = get_component(name)
                assert reg is not None and reg.name == name
                return name

            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                names = list(pool.map(worker, range(40)))

            listed = set(list_components())
            assert set(names).issubset(listed)
        finally:
            clear_registry()


class TestChartStyleAndExtraPropsParity:
    """HIGH-17: Every chart class forwards style, parent_style, and serialized extra_props."""

    @pytest.mark.parametrize(
        "factory",
        [
            lambda kw: ChartStyle(id="cs", config={"a": ChartConfig(label="A")}, **kw),
            lambda kw: ChartContainer(config={"a": ChartConfig(label="A")}, **kw),
            lambda kw: ChartTooltip(**kw),
            lambda kw: ChartTooltipContent(**kw),
            lambda kw: ChartLegend(**kw),
            lambda kw: ChartLegendContent(**kw),
            lambda kw: AreaChart(data=[{"x": 1, "y": 2}], **kw),
            lambda kw: Area(data_key="y", **kw),
            lambda kw: BarChart(data=[{"x": 1, "y": 2}], **kw),
            lambda kw: Bar(data_key="y", **kw),
            lambda kw: LineChart(data=[{"x": 1, "y": 2}], **kw),
            lambda kw: Line(data_key="y", **kw),
            lambda kw: ComposedChart(data=[{"x": 1, "y": 2}], **kw),
            lambda kw: FunnelChart(**kw),
            lambda kw: Funnel(data=[{"name": "A", "value": 10}], data_key="value", **kw),
            lambda kw: PieChart(**kw),
            lambda kw: Pie(
                data=[{"name": "A", "value": 10}], data_key="value", name_key="name", **kw
            ),
            lambda kw: PieLabel(**kw),
            lambda kw: Sector(**kw),
            lambda kw: RadarChart(data=[{"subject": "Math", "a": 10}], **kw),
            lambda kw: Radar(data_key="a", **kw),
            lambda kw: PolarGrid(**kw),
            lambda kw: PolarAngleAxis(data_key="subject", **kw),
            lambda kw: PolarRadiusAxis(**kw),
            lambda kw: RadialBarChart(data=[{"name": "A", "uv": 10}], **kw),
            lambda kw: RadialBar(data_key="uv", **kw),
            lambda kw: Sankey(data={"nodes": [{"name": "A"}], "links": []}, **kw),
            lambda kw: ScatterChart(**kw),
            lambda kw: Scatter(data_key="y", **kw),
            lambda kw: ZAxis(data_key="z", **kw),
            lambda kw: Treemap(data=[{"name": "A", "value": 10}], **kw),
            lambda kw: XAxis(data_key="x", **kw),
            lambda kw: YAxis(data_key="y", **kw),
            lambda kw: CartesianGrid(**kw),
            lambda kw: ReferenceLine(y=10, **kw),
            lambda kw: ReferenceArea(x1="A", x2="B", **kw),
            lambda kw: ReferenceDot(x="A", y=10, **kw),
            lambda kw: Brush(**kw),
            lambda kw: Cell(fill="#fff", **kw),
            lambda kw: LabelList(data_key="y", **kw),
            lambda kw: Label(value="Total", **kw),
            lambda kw: ErrorBar(data_key="err", **kw),
        ],
    )
    def test_chart_component_forwards_style_parent_style_and_extra_props(self, factory):
        cb = _FakeCallback("chart-extra-cb")
        kwargs = {
            "style": {"opacity": 0.9},
            "parent_style": {"padding": "8px"},
            "extra_props": {"custom_flag": True, "on_custom": cb},
        }
        comp = factory(kwargs)
        rendered = comp.render()
        props = rendered["props"]
        assert props["style"] == {"opacity": 0.9}
        assert props["parent_style"] == {"padding": "8px"}
        assert props["custom_flag"] is True
        assert props["on_custom"] == {"callbackId": "chart-extra-cb"}


class TestPythonSecurityDefaultsAndValidation:
    """CRIT-05, HIGH-10, MED-08 tests for Iframe, Link, Navigation, and Markdown."""

    def test_iframe_sandbox_default_and_allow_unsafe_srcdoc(self):
        iframe = Iframe(src="https://example.com")
        rendered = iframe.render()
        assert rendered["props"]["sandbox"] == "allow-scripts"
        assert rendered["props"]["allow_unsafe_srcdoc"] is False

        iframe_unsafe = Iframe(srcdoc="<p>hi</p>", sandbox="", allow_unsafe_srcdoc=True)
        assert iframe_unsafe.render()["props"]["allow_unsafe_srcdoc"] is True

    @pytest.mark.parametrize(
        "bad_src",
        [
            "javascript:alert(1)",
            "JAVASCRIPT:alert(1)",
            "java\tscript:alert(1)",
            "vbscript:msgbox(1)",
            "data:text/html,<script>alert(1)</script>",
            "mailto:user@example.com",
            "tel:+1234567890",
            "/\\evil.com",
            "//evil.com",
        ],
    )
    def test_iframe_rejects_unsafe_src(self, bad_src):
        with pytest.raises(ValueError, match="Unsafe or invalid Iframe src"):
            Iframe(src=bad_src)

    def test_iframe_allows_safe_src(self):
        assert Iframe(src="/embed/chart").render()["props"]["src"] == "/embed/chart"
        assert Iframe(src="https://example.com/app").render()["props"]["src"] == "https://example.com/app"

    @pytest.mark.parametrize(
        "bad_href",
        [
            "javascript:alert(1)",
            "  JaVaScRiPt:alert(1)  ",
            "java\nscript:alert(1)",
            "vbscript:msgbox(1)",
            "data:text/html,<script>alert(1)</script>",
        ],
    )
    def test_links_sanitize_unsafe_hrefs(self, bad_href):
        assert Link("x", href=bad_href).render()["props"]["href"] == "#"
        assert BreadcrumbLink("x", href=bad_href).render()["props"]["href"] == "#"
        assert NavigationMenuLink("x", href=bad_href).render()["props"]["href"] == "#"
        assert PaginationLink("1", href=bad_href).render()["props"]["href"] == "#"
        assert PaginationPrevious(href=bad_href).render()["props"]["href"] == "#"
        assert PaginationNext(href=bad_href).render()["props"]["href"] == "#"
        assert SidebarMenuButton("x", href=bad_href).render()["props"]["href"] is None
        assert SidebarMenuSubButton("x", href=bad_href).render()["props"]["href"] is None

    @pytest.mark.parametrize(
        "safe_href",
        [
            "#section",
            "/",
            "/docs/intro",
            "http://example.com",
            "https://example.com/path?a=1#b",
            "mailto:hello@example.com",
            "tel:+15551234567",
        ],
    )
    def test_links_allow_safe_hrefs(self, safe_href):
        assert Link("x", href=safe_href).render()["props"]["href"] == safe_href
        assert BreadcrumbLink("x", href=safe_href).render()["props"]["href"] == safe_href
        assert SidebarMenuButton("x", href=safe_href).render()["props"]["href"] == safe_href

    def test_typography_omits_style_none_when_omitted(self):
        for comp in (
            Heading("Title"),
            Paragraph("Body"),
            Code("x = 1"),
            Link("Home", href="/"),
            Markdown("# Hi"),
            BlockQuote("Quote"),
        ):
            props = comp.render()["props"]
            assert "style" not in props

        assert Heading("Title", style={"color": "red"}).render()["props"]["style"] == {
            "color": "red"
        }

    def test_markdown_allowed_components_prop(self):
        md_default = Markdown("Hello")
        assert "allowed_components" not in md_default.render()["props"]

        md_restricted = Markdown("Hello", allowed_components=["Badge", "Card"])
        assert md_restricted.render()["props"]["allowed_components"] == ["Badge", "Card"]

    def test_markdown_custom_tags_ignores_fenced_and_inline_code(self):
        custom_tags = {"MyBadge": lambda label: Badge(children=label)}
        content = (
            "Inline `<MyBadge label=\"inline\" />` and ``<MyBadge label='double' />``\n\n"
            "```tsx\n"
            '<MyBadge label="fenced_backtick" />\n'
            "```\n\n"
            "~~~\n"
            '<MyBadge label="fenced_tilde" />\n'
            "~~~\n\n"
            'Real: <MyBadge label="real" />'
        )
        md = Markdown(content=content, custom_tags=custom_tags)
        rendered = md.render()
        out = rendered["props"]["content"]
        assert '`<MyBadge label="inline" />`' in out
        assert "``<MyBadge label='double' />``" in out
        assert '<MyBadge label="fenced_backtick" />' in out
        assert '<MyBadge label="fenced_tilde" />' in out
        assert "![MyBadge](/refast-component/MyBadge_1)" in out
        assert len(rendered["props"]["custom_components"]) == 1
        assert list(rendered["props"]["custom_components"].values())[0]["children"] == ["real"]

    def test_markdown_quote_aware_tag_scanner_with_gt_in_attribute(self):
        custom_tags = {"MyBadge": lambda label: Badge(children=label)}
        md = Markdown(
            content='Compare: <MyBadge label="a > b" /> and <MyBadge label=\'x > y\' />',
            custom_tags=custom_tags,
        )
        rendered = md.render()
        comps = rendered["props"]["custom_components"]
        assert len(comps) == 2
        assert comps["MyBadge_1"]["children"] == ["a > b"]
        assert comps["MyBadge_2"]["children"] == ["x > y"]

    def test_markdown_repeated_render_does_not_accumulate_stale_components(self):
        custom_tags = {"MyBadge": lambda label: Badge(children=label)}
        md = Markdown(
            content='<MyBadge label="one" /> <MyBadge label="two" />',
            custom_tags=custom_tags,
        )
        r1 = md.render()
        assert set(r1["props"]["custom_components"].keys()) == {"MyBadge_1", "MyBadge_2"}

        md.content = '<MyBadge label="only" />'
        r2 = md.render()
        assert set(r2["props"]["custom_components"].keys()) == {"MyBadge_1"}
        assert r2["props"]["custom_components"]["MyBadge_1"]["children"] == ["only"]


class TestTraversalAndContractParity:
    """MED-08: Traversal children, overlay as_child defaults, MenubarMenu, and Collapsible."""

    def test_traversal_children_includes_nested_components(self):
        btn = Text("trigger-text")
        assert btn in Dialog(trigger=btn)._traversal_children()
        assert btn in Popover(trigger=btn)._traversal_children()
        assert btn in HoverCard(trigger=btn)._traversal_children()
        assert btn in Empty(action=btn)._traversal_children()

        tooltip_content = ChartTooltipContent()
        assert tooltip_content in ChartTooltip(content=tooltip_content)._traversal_children()

        legend_content = ChartLegendContent()
        assert legend_content in ChartLegend(content=legend_content)._traversal_children()

        cell_comp = Badge(children="Active")
        table = DataTable(
            columns=[{"key": "status", "header": "Status"}],
            data=[{"status": cell_comp, "name": "Alice"}],
        )
        assert cell_comp in table._traversal_children()

        conn_badge = Badge(children="Online")
        disc_badge = Badge(children="Offline")
        status = ConnectionStatus(
            children_connected=[conn_badge],
            children_disconnected=[disc_badge],
        )
        traversed = status._traversal_children()
        assert conn_badge in traversed
        assert disc_badge in traversed

    def test_overlay_as_child_defaults_match_frontend(self):
        assert DialogTrigger().as_child is True
        assert PopoverTrigger().as_child is True
        assert HoverCardTrigger().as_child is True
        assert DrawerTrigger().as_child is True
        assert SheetClose().as_child is True
        assert DrawerClose().as_child is True

    def test_menubar_menu_preserves_children_with_trigger_and_content(self):
        t = MenubarTrigger("File")
        c = MenubarContent(children=[MenubarItem("New")])
        extra = MenubarItem("Extra")
        menu = MenubarMenu(trigger=t, content=c, children=[extra])
        rendered = menu.render()
        assert len(rendered["children"]) == 3
        assert rendered["children"][0]["type"] == "MenubarTrigger"
        assert rendered["children"][1]["type"] == "MenubarContent"
        assert rendered["children"][2]["type"] == "MenubarItem"

    def test_collapsible_safe_action_serialization(self):
        comp = Collapsible(on_open_change={"callbackId": "pre-serialized"})
        rendered = comp.render()
        assert rendered["props"]["on_open_change"] == {"callbackId": "pre-serialized"}
