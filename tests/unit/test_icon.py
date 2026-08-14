"""Tests for Icon component."""

from refast.components.shadcn.icon import Icon


class TestIcon:
    """Tests for Icon component."""

    def test_icon_renders(self):
        """Test Icon renders correctly with default values."""
        icon = Icon(name="brain")
        rendered = icon.render()
        assert rendered["type"] == "Icon"
        assert rendered["props"]["name"] == "brain"
        assert rendered["props"]["size"] == 16
        assert rendered["props"]["stroke_width"] == 2
        assert rendered["props"]["color"] is None

    def test_icon_custom_props(self):
        """Test Icon renders correctly with custom properties."""
        icon = Icon(
            name="bot",
            size=24,
            color="red",
            stroke_width=1.5,
            class_name="custom-class",
            id="my-custom-icon",
        )
        rendered = icon.render()
        assert rendered["type"] == "Icon"
        assert rendered["id"] == "my-custom-icon"
        assert rendered["props"]["name"] == "bot"
        assert rendered["props"]["size"] == 24
        assert rendered["props"]["color"] == "red"
        assert rendered["props"]["stroke_width"] == 1.5
        assert rendered["props"]["class_name"] == "custom-class"
