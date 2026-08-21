"""Tests for Context.refresh functionality."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from refast.components.base import Component
from refast.context import Context


class MockComponent(Component):
    """Component for testing."""

    component_type = "MockComponent"

    def render(self) -> dict:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {},
            "children": self._render_children(),
        }


@pytest.mark.asyncio
class TestContextRefresh:
    """Tests for Context.refresh() method."""

    async def test_full_refresh(self):
        """Test full page refresh behavior."""
        mock_ws = AsyncMock()
        mock_app = MagicMock()

        # Setup page function
        component = MockComponent(id="page-root")
        mock_page_func = MagicMock(return_value=component)
        mock_app._pages = {"/": mock_page_func}
        mock_app.match_route.return_value = (mock_page_func, {})

        ctx = Context(websocket=mock_ws, app=mock_app)

        await ctx.refresh()

        # Verify page accessed and rendered
        mock_page_func.assert_called_with(ctx)
        mock_ws.send_json.assert_called_with({"type": "refresh", "component": component.render()})

    async def test_partial_refresh_found(self):
        """Test partial refresh when target component is found."""
        mock_ws = AsyncMock()
        mock_app = MagicMock()

        # Setup page with nested structure
        target_id = "target-comp"
        target_comp = MockComponent(id=target_id)
        parent_comp = MockComponent(id="parent")
        parent_comp.add_children([target_comp])

        mock_page_func = MagicMock(return_value=parent_comp)
        mock_app._pages = {"/": mock_page_func}
        mock_app.match_route.return_value = (mock_page_func, {})

        ctx = Context(websocket=mock_ws, app=mock_app)

        await ctx.refresh(target_id=target_id)

        # Verify only target component sent as update/replace
        mock_page_func.assert_called_with(ctx)
        mock_ws.send_json.assert_called_with(
            {
                "type": "update",
                "targetId": target_id,
                "operation": "replace",
                "component": target_comp.render(),
            }
        )

    async def test_partial_refresh_not_found(self):
        """Test partial refresh when target component is NOT found."""
        mock_ws = AsyncMock()
        mock_app = MagicMock()

        # Setup page without target component
        page_comp = MockComponent(id="page-root")
        mock_page_func = MagicMock(return_value=page_comp)
        mock_app._pages = {"/": mock_page_func}
        mock_app.match_route.return_value = (mock_page_func, {})

        ctx = Context(websocket=mock_ws, app=mock_app)

        await ctx.refresh(target_id="missing-id")

        # Verify page rendered but no update sent
        mock_page_func.assert_called_with(ctx)
        mock_ws.send_json.assert_not_called()

    async def test_refresh_with_path(self):
        """Test refresh with specific path."""
        mock_ws = AsyncMock()
        mock_app = MagicMock()

        path = "/dashboard"
        component = MockComponent(id="dashboard-root")
        mock_page_func = MagicMock(return_value=component)
        mock_app._pages = {path: mock_page_func}
        mock_app.match_route.return_value = (mock_page_func, {})

        ctx = Context(websocket=mock_ws, app=mock_app)

        await ctx.refresh(path=path)

        # Verify correct page func called
        # Note: We can't assert calls on _pages.get because it's a real dict method
        mock_page_func.assert_called_with(ctx)

    async def test_partial_refresh_multiple_found(self):
        """Test partial refresh when multiple target components are found."""
        mock_ws = AsyncMock()
        mock_app = MagicMock()

        target_id1 = "target-1"
        target_id2 = "target-2"
        comp1 = MockComponent(id=target_id1)
        comp2 = MockComponent(id=target_id2)
        parent_comp = MockComponent(id="parent")
        parent_comp.add_children([comp1, comp2])

        mock_page_func = MagicMock(return_value=parent_comp)
        mock_app._pages = {"/": mock_page_func}
        mock_app.match_route.return_value = (mock_page_func, {})

        ctx = Context(websocket=mock_ws, app=mock_app)

        await ctx.refresh(target_id=[target_id1, target_id2])

        mock_ws.send_json.assert_called_with(
            {
                "type": "update",
                "componentUpdates": [
                    {
                        "targetId": target_id1,
                        "operation": "replace",
                        "component": comp1.render(),
                    },
                    {
                        "targetId": target_id2,
                        "operation": "replace",
                        "component": comp2.render(),
                    },
                ],
            }
        )

    async def test_partial_refresh_multiple_some_missing(self):
        """Test partial refresh when some target components are missing."""
        mock_ws = AsyncMock()
        mock_app = MagicMock()

        target_id1 = "target-1"
        comp1 = MockComponent(id=target_id1)
        parent_comp = MockComponent(id="parent")
        parent_comp.add_children([comp1])

        mock_page_func = MagicMock(return_value=parent_comp)
        mock_app._pages = {"/": mock_page_func}
        mock_app.match_route.return_value = (mock_page_func, {})

        ctx = Context(websocket=mock_ws, app=mock_app)

        await ctx.refresh(target_id=[target_id1, "missing-id"])

        mock_ws.send_json.assert_called_with(
            {
                "type": "update",
                "componentUpdates": [
                    {
                        "targetId": target_id1,
                        "operation": "replace",
                        "component": comp1.render(),
                    }
                ],
            }
        )

    async def test_partial_refresh_multiple_single_item(self):
        """Test partial refresh with a list containing a single item uses batch format."""
        mock_ws = AsyncMock()
        mock_app = MagicMock()

        target_id1 = "target-1"
        comp1 = MockComponent(id=target_id1)
        parent_comp = MockComponent(id="parent")
        parent_comp.add_children([comp1])

        mock_page_func = MagicMock(return_value=parent_comp)
        mock_app._pages = {"/": mock_page_func}
        mock_app.match_route.return_value = (mock_page_func, {})

        ctx = Context(websocket=mock_ws, app=mock_app)

        await ctx.refresh(target_id=[target_id1])

        mock_ws.send_json.assert_called_with(
            {
                "type": "update",
                "componentUpdates": [
                    {
                        "targetId": target_id1,
                        "operation": "replace",
                        "component": comp1.render(),
                    }
                ],
            }
        )

    async def test_find_components_early_termination(self):
        """Test that find_components halts traversal once all IDs are found."""
        from refast.utils.component import find_components

        called_traversals = []

        class SpyComponent(MockComponent):
            def _traversal_children(self):
                called_traversals.append(self.id)
                return super()._traversal_children()

        grand_child = SpyComponent(id="grand-child")
        child1 = SpyComponent(id="child-1")
        child1.add_children([grand_child])
        child2 = SpyComponent(id="child-2")
        parent = SpyComponent(id="parent")
        parent.add_children([child1, child2])

        # If we search for {"parent"}, child1 and child2 and grand_child should never be traversed
        found = find_components(parent, {"parent"})
        assert len(found) == 1
        assert "parent" in found
        assert called_traversals == []  # parent itself is found, no traversal children called

        called_traversals.clear()
        # If we search for {"child-1"}, parent yields children, child-1 is found,
        # and child-2/grand-child are not traversed.
        found = find_components(parent, {"child-1"})
        assert len(found) == 1
        assert "child-1" in found
        assert called_traversals == ["parent"]  # only parent yielded its children

