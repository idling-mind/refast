"""Tests for Refast utilities (component traversal, case conversion) and action hardening."""

import pytest

from refast.components.base import Component
from refast.events.actions import (
    BoundJsCallback,
    Callback,
    ChainedAction,
    JsCallback,
    SaveProp,
)
from refast.utils.case import (
    camel_to_snake,
    convert_keys_to_camel,
    convert_keys_to_snake,
    snake_to_camel,
)
from refast.utils.component import find, find_component_in_tree, find_components, walk


class _Node(Component):
    """Minimal concrete Component for tree traversal tests."""

    component_type: str = "Node"

    def render(self):
        return {
            "id": self.id,
            "type": self.component_type,
            "props": {},
            "children": [c.render() for c in self._children],
        }


class TestComponentTreeUtils:
    """Tests for iterative walk, find, and find_components."""

    def test_walk_deep_tree_no_recursion_error(self):
        """walk handles trees deeper than Python's recursion limit iteratively."""
        depth = 2500
        root = _Node(id="node-0")
        curr = root
        for i in range(1, depth):
            nxt = _Node(id=f"node-{i}")
            curr._children.append(nxt)
            curr = nxt

        visited: list[str] = []
        walk(root, lambda c: visited.append(c.id))

        assert len(visited) == depth
        assert visited[0] == "node-0"
        assert visited[-1] == f"node-{depth - 1}"

    def test_find_and_find_components_deep_tree(self):
        """find and find_components locate deep nodes without RecursionError."""
        depth = 2500
        root = _Node(id="node-0")
        curr = root
        for i in range(1, depth):
            nxt = _Node(id=f"node-{i}")
            curr._children.append(nxt)
            curr = nxt

        target = find(root, f"node-{depth - 1}")
        assert target is curr
        assert find_component_in_tree(root, "node-1500") is not None
        assert find(root, "missing") is None

        found = find_components(root, {"node-0", "node-1234", f"node-{depth - 1}"})
        assert set(found.keys()) == {"node-0", "node-1234", f"node-{depth - 1}"}

    def test_walk_find_find_components_cyclic_tree_safe(self):
        """Cyclic component references terminate cleanly via visited guard."""
        root = _Node(id="root")
        child = _Node(id="child")
        grandchild = _Node(id="grandchild")
        root._children.append(child)
        child._children.append(grandchild)
        # Introduce cycles back to root and self
        grandchild._children.append(root)
        child._children.append(child)

        visited: list[str] = []
        walk(root, lambda c: visited.append(c.id))
        assert visited == ["root", "child", "grandchild"]

        assert find(root, "grandchild") is grandchild
        assert find(root, "nonexistent") is None
        assert set(find_components(root, {"root", "grandchild", "missing"}).keys()) == {
            "root",
            "grandchild",
        }


class TestCaseUtils:
    """Tests for snake_to_camel, camel_to_snake, and bounded/cycle-safe dict key conversion."""

    def test_snake_to_camel_digits(self):
        """Letters immediately following digits are not erroneously capitalized."""
        assert snake_to_camel("item_2d") == "item2d"
        assert snake_to_camel("item_2d_box") == "item2dBox"
        assert snake_to_camel("v2_api") == "v2Api"
        assert snake_to_camel("col_1_2") == "col12"
        assert snake_to_camel("hello_world") == "helloWorld"
        assert snake_to_camel("_private_var") == "_privateVar"

    def test_convert_keys_respects_max_depth(self):
        """Nested dicts beyond max_depth are returned unmodified without RecursionError."""
        nested: dict = {"leaf_key": 1}
        for _ in range(5):
            nested = {"inner_key": nested}

        converted = convert_keys_to_camel(nested, max_depth=3)
        # Depth 0, 1, 2 converted; depth >= 3 left untouched
        assert "innerKey" in converted
        lvl1 = converted["innerKey"]
        assert "innerKey" in lvl1
        lvl2 = lvl1["innerKey"]
        assert "innerKey" in lvl2
        lvl3 = lvl2["innerKey"]
        assert "inner_key" in lvl3

    def test_convert_keys_deep_nesting_no_recursion_error(self):
        """Deeply nested dict beyond default max_depth=100 does not raise RecursionError."""
        deep: dict = {"deep_leaf": True}
        for _ in range(150):
            deep = {"child_node": deep}

        res = convert_keys_to_camel(deep)
        assert "childNode" in res

    def test_convert_keys_cycle_protection(self):
        """Cyclic dicts and lists terminate cleanly without RecursionError."""
        cyclic_dict: dict = {"my_key": 1}
        cyclic_dict["self_ref"] = cyclic_dict

        res = convert_keys_to_camel(cyclic_dict)
        assert res["myKey"] == 1
        assert res["selfRef"] is cyclic_dict

        cyclic_list: list = [{"sub_key": 2}]
        cyclic_list.append(cyclic_list)
        res_list = convert_keys_to_camel({"my_items": cyclic_list})
        assert res_list["myItems"][0] == {"subKey": 2}
        assert res_list["myItems"][1] is cyclic_list

        # Snake conversion also handles cycles safely
        camel_cyclic: dict = {"myKey": 1}
        camel_cyclic["selfRef"] = camel_cyclic
        res_snake = convert_keys_to_snake(camel_cyclic)
        assert res_snake["my_key"] == 1
        assert res_snake["self_ref"] is camel_cyclic
        assert camel_to_snake("item2dBox") == "item2d_box"

    def test_convert_keys_allows_non_cyclic_shared_dag(self):
        """Shared non-cyclic references in a DAG still convert in both branches."""
        shared = {"inner_key": 42}
        data = {"first_branch": shared, "second_branch": shared}
        res = convert_keys_to_camel(data)
        assert res["firstBranch"] == {"innerKey": 42}
        assert res["secondBranch"] == {"innerKey": 42}


class TestActionHardening:
    """Tests for ChainedAction cycle/depth guards and JsCallback nested bound_args."""

    def test_chained_action_max_depth_enforced(self):
        """ChainedAction allows up to max_depth=32 and raises ValueError above 32."""
        chain: ChainedAction | SaveProp = SaveProp(name="x")
        for _ in range(32):
            chain = ChainedAction(actions=[chain])
        assert isinstance(chain, ChainedAction)
        serialized = chain.serialize()
        assert "chain" in serialized

        # Adding a 33rd level exceeds MAX_CHAIN_DEPTH=32
        with pytest.raises(ValueError, match="depth"):
            ChainedAction(actions=[chain])

    def test_chained_action_cycle_detection(self):
        """Cyclic ChainedAction graphs raise ValueError on serialize()."""
        a = ChainedAction(actions=[SaveProp(name="a")])
        b = ChainedAction(actions=[a])
        a.actions.append(b)

        with pytest.raises(ValueError, match="Cyclic"):
            a.serialize()

    def test_chained_action_shared_dag_allowed(self):
        """A shared non-cyclic sub-chain appearing twice is valid (not a cycle)."""
        sub = ChainedAction(actions=[SaveProp(name="x")])
        outer = ChainedAction(actions=[sub, sub])
        serialized = outer.serialize()
        assert len(serialized["chain"]) == 2

    def test_js_callback_recursively_serializes_nested_actions(self):
        """_serialize_bound_args converts nested actions inside dicts, lists, and tuples."""

        def dummy(ctx):
            pass

        cb = Callback(id="cb-1", func=dummy, bound_args={"item_id": 7})
        save = SaveProp(name="email")
        bound = BoundJsCallback(target_id="canvas", method_name="clear")
        inner_js = JsCallback(code="console.log(args.inner_key)", bound_args={"inner_key": cb})

        outer = JsCallback(
            code="run(args)",
            bound_args={
                "snake_key": 123,
                "in_list": [cb, {"nested": save}],
                "in_tuple": (bound, inner_js),
                "in_dict": {"deep": [cb]},
            },
        )
        serialized = outer.serialize()
        bound_args = serialized["boundArgs"]

        # Keys preserve Python casing
        assert bound_args["snake_key"] == 123
        assert bound_args["in_list"][0]["callbackId"] == "cb-1"
        assert bound_args["in_list"][1]["nested"] == {"saveProp": "email"}
        assert bound_args["in_tuple"][0]["boundMethod"]["targetId"] == "canvas"
        assert bound_args["in_tuple"][1]["boundArgs"]["inner_key"]["callbackId"] == "cb-1"
        assert bound_args["in_dict"]["deep"][0]["callbackId"] == "cb-1"

    def test_js_callback_bound_args_cycle_raises_value_error(self):
        """Cyclic containers in bound_args raise ValueError instead of RecursionError."""
        cyclic: dict = {}
        cyclic["self"] = cyclic
        cb = JsCallback(code="noop()", bound_args={"bad": cyclic})
        with pytest.raises(ValueError, match="Circular"):
            cb.serialize()
