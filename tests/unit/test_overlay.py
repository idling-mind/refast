"""Tests for overlay components (Stage 9)."""

from refast.components.shadcn.button import Button
from refast.components.shadcn.overlay import (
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
    DrawerClose,
    DrawerContent,
    DrawerDescription,
    DrawerFooter,
    DrawerHeader,
    DrawerTitle,
    DrawerTrigger,
    HoverCard,
    HoverCardContent,
    Popover,
    PopoverContent,
    Sheet,
    SheetContent,
)


class MockCallback:
    """Mock callback for testing."""

    def serialize(self):
        return {"callbackId": "cb-123"}


class TestDialog:
    """Tests for Dialog component."""

    def test_alert_dialog_renders(self):
        """Test Dialog renders correctly."""
        dialog = Dialog()
        rendered = dialog.render()
        assert rendered["type"] == "Dialog"

    def test_alert_dialog_with_children(self):
        """Test Dialog with composition-based children."""
        dialog = Dialog(
            children=[
                DialogTrigger(children=Button(label="Open")),
                DialogContent(
                    children=[
                        DialogHeader(
                            children=[
                                DialogTitle(title="Confirm Action"),
                                DialogDescription(description="Are you sure?"),
                            ]
                        ),
                        DialogFooter(
                            children=[
                                DialogCancel(label="Cancel"),
                                DialogAction(label="Continue"),
                            ]
                        ),
                    ]
                ),
            ]
        )
        rendered = dialog.render()
        assert rendered["type"] == "Dialog"
        assert len(rendered["children"]) == 2

    def test_alert_dialog_default_open(self):
        """Test Dialog default open state."""
        dialog = Dialog(default_open=True)
        rendered = dialog.render()
        assert rendered["props"]["default_open"] is True

    def test_alert_dialog_open_state(self):
        """Test Dialog open state."""
        dialog = Dialog(open=True)
        rendered = dialog.render()
        assert rendered["props"]["open"] is True

    def test_alert_dialog_with_callback(self):
        """Test Dialog with onOpenChange callback."""
        cb = MockCallback()
        dialog = Dialog(on_open_change=cb)
        rendered = dialog.render()
        assert rendered["props"]["on_open_change"] == {"callbackId": "cb-123"}

    def test_dialog_sizing_serialization(self):
        """Test Dialog width, height, max_width, and max_height serialization."""
        dialog = Dialog(width="400px", height="300px", max_width="500px", max_height="600px")
        rendered = dialog.render()
        assert rendered["props"]["width"] == "400px"
        assert rendered["props"]["height"] == "300px"
        assert rendered["props"]["max_width"] == "500px"
        assert rendered["props"]["max_height"] == "600px"

    def test_dialog_content_sizing_serialization(self):
        """Test DialogContent width, height, max_width, and max_height serialization."""
        content = DialogContent(
            width="400px", height="300px", max_width="500px", max_height="600px"
        )
        rendered = content.render()
        assert rendered["props"]["width"] == "400px"
        assert rendered["props"]["height"] == "300px"
        assert rendered["props"]["max_width"] == "500px"
        assert rendered["props"]["max_height"] == "600px"


class TestSheet:
    """Tests for Sheet component."""

    def test_sheet_renders(self):
        """Test Sheet renders correctly."""
        sheet = Sheet()
        rendered = sheet.render()
        assert rendered["type"] == "Sheet"

    def test_sheet_content_side_left(self):
        """Test SheetContent from left side."""
        content = SheetContent(side="left")
        rendered = content.render()
        assert rendered["props"]["side"] == "left"

    def test_sheet_content_side_right(self):
        """Test SheetContent from right side (default)."""
        content = SheetContent()
        rendered = content.render()
        assert rendered["props"]["side"] == "right"

    def test_sheet_content_side_top(self):
        """Test SheetContent from top."""
        content = SheetContent(side="top")
        rendered = content.render()
        assert rendered["props"]["side"] == "top"

    def test_sheet_content_side_bottom(self):
        """Test SheetContent from bottom."""
        content = SheetContent(side="bottom")
        rendered = content.render()
        assert rendered["props"]["side"] == "bottom"

    def test_sheet_default_open(self):
        """Test Sheet default open state."""
        sheet = Sheet(default_open=True)
        rendered = sheet.render()
        assert rendered["props"]["default_open"] is True

    def test_sheet_open_state(self):
        """Test Sheet open state."""
        sheet = Sheet(open=True)
        rendered = sheet.render()
        assert rendered["props"]["open"] is True

    def test_sheet_with_callback(self):
        """Test Sheet with onOpenChange callback."""
        cb = MockCallback()
        sheet = Sheet(on_open_change=cb)
        rendered = sheet.render()
        assert rendered["props"]["on_open_change"] == {"callbackId": "cb-123"}

    def test_sheet_sizing_serialization(self):
        """Test Sheet width, height, max_width, and max_height serialization."""
        sheet = Sheet(width="400px", height="300px", max_width="500px", max_height="600px")
        rendered = sheet.render()
        assert rendered["props"]["width"] == "400px"
        assert rendered["props"]["height"] == "300px"
        assert rendered["props"]["max_width"] == "500px"
        assert rendered["props"]["max_height"] == "600px"

    def test_sheet_content_sizing_serialization(self):
        """Test SheetContent width, height, max_width, and max_height serialization."""
        content = SheetContent(width="400px", height="300px", max_width="500px", max_height="600px")
        rendered = content.render()
        assert rendered["props"]["width"] == "400px"
        assert rendered["props"]["height"] == "300px"
        assert rendered["props"]["max_width"] == "500px"
        assert rendered["props"]["max_height"] == "600px"


class TestDrawer:
    """Tests for Drawer component."""

    def test_drawer_renders(self):
        """Test Drawer renders correctly."""
        drawer = Drawer()
        rendered = drawer.render()
        assert rendered["type"] == "Drawer"

    def test_drawer_should_scale_background(self):
        """Test Drawer should scale background option."""
        drawer = Drawer(should_scale_background=False)
        rendered = drawer.render()
        assert rendered["props"]["should_scale_background"] is False

    def test_drawer_open_state(self):
        """Test Drawer open state."""
        drawer = Drawer(open=True)
        rendered = drawer.render()
        assert rendered["props"]["open"] is True

    def test_drawer_with_callback(self):
        """Test Drawer with onOpenChange callback."""
        cb = MockCallback()
        drawer = Drawer(on_open_change=cb)
        rendered = drawer.render()
        assert rendered["props"]["on_open_change"] == {"callbackId": "cb-123"}

    def test_drawer_compositional_children(self):
        """Test Drawer with composition-based children."""
        drawer = Drawer(
            children=[
                DrawerTrigger(children=Button(label="Open")),
                DrawerContent(
                    children=[
                        DrawerHeader(
                            children=[
                                DrawerTitle(title="Title"),
                                DrawerDescription(description="Desc"),
                            ]
                        ),
                        DrawerFooter(children=[Button(label="Submit")]),
                    ]
                ),
            ]
        )
        rendered = drawer.render()
        assert rendered["type"] == "Drawer"
        assert len(rendered["children"]) == 2
        assert rendered["children"][0]["type"] == "DrawerTrigger"
        assert rendered["children"][1]["type"] == "DrawerContent"

    def test_drawer_close_renders(self):
        """Test DrawerClose renders correctly."""
        close = DrawerClose()
        rendered = close.render()
        assert rendered["type"] == "DrawerClose"

    def test_drawer_sizing_serialization(self):
        """Test Drawer width, height, max_width, and max_height serialization."""
        drawer = Drawer(width="400px", height="300px", max_width="500px", max_height="600px")
        rendered = drawer.render()
        assert rendered["props"]["width"] == "400px"
        assert rendered["props"]["height"] == "300px"
        assert rendered["props"]["max_width"] == "500px"
        assert rendered["props"]["max_height"] == "600px"

    def test_drawer_content_sizing_serialization(self):
        """Test DrawerContent width, height, max_width, and max_height serialization."""
        content = DrawerContent(
            width="400px", height="300px", max_width="500px", max_height="600px"
        )
        rendered = content.render()
        assert rendered["props"]["width"] == "400px"
        assert rendered["props"]["height"] == "300px"
        assert rendered["props"]["max_width"] == "500px"
        assert rendered["props"]["max_height"] == "600px"


class TestHoverCard:
    """Tests for HoverCard component."""

    def test_hover_card_renders(self):
        """Test HoverCard renders correctly."""
        card = HoverCard()
        rendered = card.render()
        assert rendered["type"] == "HoverCard"

    def test_hover_card_delays(self):
        """Test HoverCard with custom delays."""
        card = HoverCard(open_delay=500, close_delay=200)
        rendered = card.render()
        assert rendered["props"]["open_delay"] == 500
        assert rendered["props"]["close_delay"] == 200

    def test_hover_card_default_delays(self):
        """Test HoverCard default delay values."""
        card = HoverCard()
        rendered = card.render()
        assert rendered["props"]["open_delay"] == 700
        assert rendered["props"]["close_delay"] == 300

    def test_hover_card_open_state(self):
        """Test HoverCard open state."""
        card = HoverCard(open=True)
        rendered = card.render()
        assert rendered["props"]["open"] is True

    def test_hover_card_alignment_default_none(self):
        """Test HoverCard and HoverCardContent defaults are omitted from props."""
        card = HoverCard()
        rendered_card = card.render()
        assert "align" not in rendered_card["props"]
        assert "side" not in rendered_card["props"]

        content = HoverCardContent()
        rendered_content = content.render()
        assert "align" not in rendered_content["props"]
        assert "side" not in rendered_content["props"]
        assert "side_offset" not in rendered_content["props"]

    def test_hover_card_alignment_specified(self):
        """Test HoverCard and HoverCardContent serialize align and side when specified."""
        card = HoverCard(align="start", side="top")
        rendered_card = card.render()
        assert rendered_card["props"]["align"] == "start"
        assert rendered_card["props"]["side"] == "top"

        content = HoverCardContent(align="end", side="left", side_offset=10)
        rendered_content = content.render()
        assert rendered_content["props"]["align"] == "end"
        assert rendered_content["props"]["side"] == "left"
        assert rendered_content["props"]["side_offset"] == 10


class TestPopover:
    """Tests for Popover component."""

    def test_popover_renders(self):
        """Test Popover renders correctly."""
        popover = Popover()
        rendered = popover.render()
        assert rendered["type"] == "Popover"

    def test_popover_open_state(self):
        """Test Popover open state."""
        popover = Popover(open=True)
        rendered = popover.render()
        assert rendered["props"]["open"] is True

    def test_popover_default_open(self):
        """Test Popover default open state."""
        popover = Popover(default_open=True)
        rendered = popover.render()
        assert rendered["props"]["default_open"] is True

    def test_popover_with_callback(self):
        """Test Popover with onOpenChange callback."""
        cb = MockCallback()
        popover = Popover(on_open_change=cb)
        rendered = popover.render()
        assert rendered["props"]["on_open_change"] == {"callbackId": "cb-123"}

    def test_popover_alignment_default_none(self):
        """Test Popover and PopoverContent defaults are omitted from props."""
        popover = Popover()
        rendered_popover = popover.render()
        assert "align" not in rendered_popover["props"]
        assert "side" not in rendered_popover["props"]

        content = PopoverContent()
        rendered_content = content.render()
        assert "align" not in rendered_content["props"]
        assert "side" not in rendered_content["props"]
        assert "side_offset" not in rendered_content["props"]

    def test_popover_alignment_specified(self):
        """Test Popover and PopoverContent serialize align and side when specified."""
        popover = Popover(align="start", side="top")
        rendered_popover = popover.render()
        assert rendered_popover["props"]["align"] == "start"
        assert rendered_popover["props"]["side"] == "top"

        content = PopoverContent(align="end", side="left", side_offset=10)
        rendered_content = content.render()
        assert rendered_content["props"]["align"] == "end"
        assert rendered_content["props"]["side"] == "left"
        assert rendered_content["props"]["side_offset"] == 10
