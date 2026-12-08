"""Component utility functions."""

from collections.abc import Callable

from refast.components.base import Component


def walk(root: Component, visitor: Callable[[Component], None]) -> None:
    """Call *visitor* on *root* and every descendant, depth-first.

    Traversal follows :meth:`~refast.components.base.Component._traversal_children`
    so that component-type-specific children (e.g. ``Slot.fallback``) are
    included without any special-casing here. Uses an explicit stack and a
    visited set to guard against cycles and deep trees without recursion.

    Args:
        root: The root of the component subtree to walk.
        visitor: Callable invoked once for every :class:`Component` encountered.
    """
    visited: set[int] = set()
    stack: list[Component] = [root]

    while stack:
        node = stack.pop()
        node_id = id(node)
        if node_id in visited:
            continue
        visited.add(node_id)
        visitor(node)
        for child in reversed(node._traversal_children()):
            if id(child) not in visited:
                stack.append(child)


def find(root: Component, target_id: str) -> Component | None:
    """Return the first component in the tree whose ``id`` equals *target_id*.

    Uses :meth:`~refast.components.base.Component._traversal_children` for
    traversal, so component-specific children (e.g. ``Slot.fallback``) are
    searched automatically. Uses an explicit stack and a visited set to guard
    against cycles and deep trees without recursion.

    Args:
        root: The root of the component subtree to search.
        target_id: The ``id`` to look for.

    Returns:
        The matching component, or ``None`` if not found.
    """
    visited: set[int] = set()
    stack: list[Component] = [root]

    while stack:
        node = stack.pop()
        node_id = id(node)
        if node_id in visited:
            continue
        visited.add(node_id)
        if node.id == target_id:
            return node
        for child in reversed(node._traversal_children()):
            if id(child) not in visited:
                stack.append(child)
    return None


def find_component_in_tree(root: Component, target_id: str) -> Component | None:
    """Alias for :func:`find`; kept for backward compatibility."""
    return find(root, target_id)


def find_components(root: Component, target_ids: set[str]) -> dict[str, Component]:
    """Find all components in the tree whose ID is in *target_ids*.

    Uses a single iterative traversal to locate all components, stopping early
    if all targets have been found, and guarding against cycles and deep trees.

    Args:
        root: The root of the component subtree to search.
        target_ids: The set of component IDs to look for.

    Returns:
        A dictionary mapping found component IDs to their Component instances.
    """
    found: dict[str, Component] = {}
    remaining = set(target_ids)
    if not remaining:
        return found

    visited: set[int] = set()
    stack: list[Component] = [root]

    while stack and remaining:
        node = stack.pop()
        node_id = id(node)
        if node_id in visited:
            continue
        visited.add(node_id)
        if node.id in remaining:
            found[node.id] = node
            remaining.remove(node.id)
            if not remaining:
                break
        for child in reversed(node._traversal_children()):
            if id(child) not in visited:
                stack.append(child)

    return found
