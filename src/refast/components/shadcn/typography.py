import inspect
import re
from collections.abc import Callable
from typing import Any, Literal

from pydantic import validate_call

from refast.components.base import ChildrenType, Component, serialize_action
from refast.utils.url import sanitize_url

_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_FENCE_CLOSE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*\r?\n?$")
_TAG_START_RE = re.compile(r"<([A-Z][a-zA-Z0-9_]*)")
_ATTR_RE = re.compile(r'([a-zA-Z0-9_-]+)(?:\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+)))?')


def _mask_markdown_code(content: str) -> tuple[str, dict[str, str]]:
    """Replace fenced code blocks and inline code spans with unique placeholders."""
    prefix = "\x00REFAST_CODE_"
    while prefix in content:
        prefix += "_"

    masks: dict[str, str] = {}
    counter = 0

    def make_mask(raw: str) -> str:
        nonlocal counter
        token = f"{prefix}{counter}\x00"
        counter += 1
        masks[token] = raw
        return token

    # 1. Mask fenced code blocks (``` or ~~~)
    lines = content.splitlines(keepends=True)
    out_parts: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    fence_buf: list[str] = []

    for line in lines:
        if not in_fence:
            m = _FENCE_OPEN_RE.match(line.rstrip("\r\n"))
            if m:
                seq = m.group(1)
                info = m.group(2)
                if seq[0] == "`" and "`" in info:
                    out_parts.append(line)
                else:
                    in_fence = True
                    fence_char = seq[0]
                    fence_len = len(seq)
                    fence_buf = [line]
            else:
                out_parts.append(line)
        else:
            fence_buf.append(line)
            cm = _FENCE_CLOSE_RE.match(line)
            if cm and cm.group(1)[0] == fence_char and len(cm.group(1)) >= fence_len:
                out_parts.append(make_mask("".join(fence_buf)))
                in_fence = False
                fence_buf = []

    if in_fence and fence_buf:
        out_parts.append(make_mask("".join(fence_buf)))

    text = "".join(out_parts)

    # 2. Mask inline code spans (`...`, ``...``, etc.)
    result: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            result.append(text[i : i + 2])
            i += 2
            continue
        if ch == "`":
            run_end = i + 1
            while run_end < n and text[run_end] == "`":
                run_end += 1
            tick_len = run_end - i

            # Search forward for matching run of exact length `tick_len`
            j = run_end
            matched_end = -1
            while j < n:
                # Inline code spans cannot cross blank lines
                if text[j] == "\n":
                    k = j + 1
                    while k < n and text[k] in (" ", "\t", "\r"):
                        k += 1
                    if k < n and text[k] == "\n":
                        break
                if text[j] == "`":
                    c_end = j + 1
                    while c_end < n and text[c_end] == "`":
                        c_end += 1
                    if c_end - j == tick_len:
                        matched_end = c_end
                        break
                    j = c_end
                else:
                    j += 1

            if matched_end != -1:
                result.append(make_mask(text[i:matched_end]))
                i = matched_end
            else:
                result.append(text[i:run_end])
                i = run_end
            continue

        result.append(ch)
        i += 1

    return "".join(result), masks


def _unmask_markdown_code(text: str, masks: dict[str, str]) -> str:
    """Restore code placeholders produced by :func:`_mask_markdown_code`."""
    if not masks:
        return text
    for token, raw in masks.items():
        if token in text:
            text = text.replace(token, raw)
    return text


def _scan_tags(content: str) -> list[tuple[int, int, str, str, bool]]:
    """Scan PascalCase opening and self-closing tags with quote-aware '>' handling.

    Returns a list of ``(tag_start, tag_end, tag_name, attrs_raw, is_self_closing)``.
    """
    tags: list[tuple[int, int, str, str, bool]] = []
    pos = 0
    length = len(content)

    while pos < length:
        m = _TAG_START_RE.search(content, pos)
        if not m:
            break
        tag_start = m.start()
        tag_name = m.group(1)
        after_name = m.end()
        if after_name >= length or content[after_name] not in (" ", "\t", "\n", "\r", "/", ">"):
            pos = after_name
            continue

        i = after_name
        quote: str | None = None
        found = False
        while i < length:
            ch = content[i]
            if quote is not None:
                if ch == quote:
                    quote = None
            else:
                if ch in ('"', "'"):
                    quote = ch
                elif ch == "/" and i + 1 < length and content[i + 1] == ">":
                    tags.append((tag_start, i + 2, tag_name, content[after_name:i], True))
                    pos = i + 2
                    found = True
                    break
                elif ch == ">":
                    tags.append((tag_start, i + 1, tag_name, content[after_name:i], False))
                    pos = i + 1
                    found = True
                    break
                elif ch == "<":
                    pos = i
                    found = True
                    break
            i += 1

        if not found:
            pos = after_name

    return tags


def _validate_and_call(callable_obj: Any, kwargs: dict[str, Any]) -> Any:
    """Validate arguments and invoke function/class constructor using Pydantic."""
    if isinstance(callable_obj, type):
        validated_init = validate_call(callable_obj.__init__)
        instance = callable_obj.__new__(callable_obj)
        validated_init(instance, **kwargs)
        return instance
    else:
        validated_func = validate_call(callable_obj)
        return validated_func(**kwargs)


class Heading(Component):
    """
    Heading component for titles.

    Example:
        ```python
        Heading("Welcome", level=1)
        Heading("Section Title", level=2, class_name="text-blue-500")
        ```
    """

    component_type: str = "Heading"

    def __init__(
        self,
        text: str,
        level: Literal[1, 2, 3, 4, 5, 6] = 1,
        id: str | None = None,
        class_name: str = "",
        style: dict[str, Any] | None = None,
        parent_style: dict[str, Any] | None = None,
        extra_props: dict[str, Any] | None = None,
    ):
        super().__init__(
            id=id,
            class_name=class_name,
            style=style,
            parent_style=parent_style,
            extra_props=extra_props,
        )
        self.text = text
        self.level = level

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "level": self.level,
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": [self.text],
        }


class Paragraph(Component):
    """Paragraph text component."""

    component_type: str = "Paragraph"

    def __init__(
        self,
        text: str,
        lead: bool = False,
        muted: bool = False,
        id: str | None = None,
        class_name: str = "",
        style: dict[str, Any] | None = None,
        parent_style: dict[str, Any] | None = None,
        extra_props: dict[str, Any] | None = None,
    ):
        super().__init__(
            id=id,
            class_name=class_name,
            style=style,
            parent_style=parent_style,
            extra_props=extra_props,
        )
        self.text = text
        self.lead = lead
        self.muted = muted

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "lead": self.lead,
                "muted": self.muted,
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": [self.text],
        }


class Code(Component):
    """Code display component with optional syntax highlighting.

    Args:
        code: The code content to display.
        language: Programming language for syntax highlighting (e.g., 'python', 'javascript').
        inline: If True (default), renders as inline code. If False, renders as a code block.
        id: Optional component ID.
        class_name: Optional CSS class name.
        style: Optional inline styles as a dictionary.
    """

    component_type: str = "Code"

    def __init__(
        self,
        code: str,
        language: str | None = None,
        inline: bool = True,
        show_line_numbers: bool = False,
        id: str | None = None,
        class_name: str = "",
        style: dict[str, Any] | None = None,
        parent_style: dict[str, Any] | None = None,
        extra_props: dict[str, Any] | None = None,
    ):
        super().__init__(
            id=id,
            class_name=class_name,
            style=style,
            parent_style=parent_style,
            extra_props=extra_props,
        )
        self.show_line_numbers = show_line_numbers
        self.code = code
        self.language = language
        self.inline = inline

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "language": self.language,
                "inline": self.inline,
                "show_line_numbers": self.show_line_numbers,
                "class_name": self.class_name,
                "code": self.code,
                **self._serialize_extra_props(),
            },
            "children": [],
        }


class Link(Component):
    """Link component for navigation."""

    component_type: str = "Link"

    def __init__(
        self,
        text: str | None = None,
        href: str = "#",
        children: ChildrenType = None,
        variant: Literal["default", "unstyled"] = "default",
        target: Literal["_self", "_blank", "_parent", "_top"] = "_self",
        on_click: Any = None,
        external: bool = False,
        id: str | None = None,
        class_name: str = "",
        style: dict[str, Any] | None = None,
        parent_style: dict[str, Any] | None = None,
        extra_props: dict[str, Any] | None = None,
    ):
        super().__init__(
            id=id,
            class_name=class_name,
            style=style,
            parent_style=parent_style,
            extra_props=extra_props,
        )
        self.text = text
        self.href = sanitize_url(href) or "#"
        self.variant = variant
        self.target = target
        self.external = external
        self.on_click = on_click
        if children is not None:
            self.add_children(children)

    def render(self) -> dict[str, Any]:
        children = (
            self._render_children()
            if self._children
            else [self.text]
            if self.text is not None
            else []
        )
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "href": self.href,
                "variant": self.variant,
                "target": self.target,
                "external": self.external,
                "on_click": serialize_action(self.on_click),
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": children,
        }


class Markdown(Component):
    """
    Markdown component with GitHub Flavored Markdown (GFM) support.

    Renders Markdown content with GFM features including tables,
    strikethrough, task lists, and syntax-highlighted code blocks.

    Example:
        ```python
        Markdown(
            content=\"\"\"
            # Hello World

            This is **bold** and *italic* text.

            ```python
            print("Hello!")
            ```
            \"\"\",
        )
        ```

    Args:
        content: The Markdown content to render.
        allow_html: Whether to allow raw HTML in markdown (default False for security).
        enable_mermaid: Enable Mermaid diagram rendering for fenced ```mermaid blocks.
            The Mermaid library is loaded on demand only when this is True.
        enable_latex: Enable LaTeX / KaTeX math rendering ($..$ and $$..$$).
            The KaTeX library is loaded on demand only when this is True.
        custom_tags: A dictionary mapping tag names (str) to callables that return a component.
        custom_components: A dictionary mapping component IDs (str) to serialized component
            trees (for internal use).
    """

    component_type: str = "Markdown"

    def __init__(
        self,
        content: str,
        allow_html: bool = False,
        enable_mermaid: bool = False,
        enable_latex: bool = False,
        custom_tags: dict[str, Callable[..., Component]] | None = None,
        custom_components: dict[str, Any] | None = None,
        allowed_components: list[str] | None = None,
        id: str | None = None,
        class_name: str = "",
        style: dict[str, Any] | None = None,
        parent_style: dict[str, Any] | None = None,
        extra_props: dict[str, Any] | None = None,
    ):
        super().__init__(
            id=id,
            class_name=class_name,
            style=style,
            parent_style=parent_style,
            extra_props=extra_props,
        )
        self.content = content
        self.allow_html = allow_html
        self.enable_mermaid = enable_mermaid
        self.enable_latex = enable_latex
        self.allowed_components = allowed_components
        self.custom_tags = custom_tags or {}
        self._initial_custom_components = dict(custom_components) if custom_components else {}
        self.custom_components = dict(self._initial_custom_components)

    def _parse_custom_tags(self) -> str:
        # Reset per-render custom_components so repeated render() calls
        # never accumulate stale entries
        self.custom_components = dict(self._initial_custom_components)
        if not self.custom_tags:
            return self.content

        content, code_masks = _mask_markdown_code(self.content)
        tag_counts: dict[str, int] = {}

        def parse_attributes(attrs_str: str) -> dict[str, Any]:
            if not attrs_str:
                return {}
            attrs: dict[str, Any] = {}
            for match in _ATTR_RE.finditer(attrs_str):
                name = match.group(1)
                val_group = match.group(0)
                if "=" in val_group:
                    if match.group(2) is not None:
                        val: Any = match.group(2)
                    elif match.group(3) is not None:
                        val = match.group(3)
                    elif match.group(4) is not None:
                        val = match.group(4)
                    else:
                        val = ""
                else:
                    val = True
                attrs[name] = val
            return attrs

        while True:
            tags = _scan_tags(content)
            # 1. Try to find the first self-closing tag
            self_closing_tag = next((t for t in tags if t[4]), None)
            if self_closing_tag:
                tag_start, tag_end, tag_name, attrs_str, _ = self_closing_tag

                if tag_name in self.custom_tags:
                    attrs = parse_attributes(attrs_str)
                    try:
                        instance = _validate_and_call(self.custom_tags[tag_name], attrs)
                        tag_counts[tag_name] = tag_counts.get(tag_name, 0) + 1
                        comp_id = f"{tag_name}_{tag_counts[tag_name]}"
                        self.custom_components[comp_id] = instance
                        replacement = f"![{tag_name}](/refast-component/{comp_id})"
                        content = content[:tag_start] + replacement + content[tag_end:]
                    except Exception:
                        failed_marker = f"<__FAILED_SELF_{content[tag_start + 1 : tag_end]}"
                        content = content[:tag_start] + failed_marker + content[tag_end:]
                else:
                    failed_marker = f"<__FAILED_SELF_{content[tag_start + 1 : tag_end]}"
                    content = content[:tag_start] + failed_marker + content[tag_end:]
                continue

            # 2. Try to find the first container tag with no nested un-processed tags.
            container_found = None
            for tag_start, open_end, tag_name, attrs_str, is_self in tags:
                if is_self:
                    continue
                close_rx = re.compile(rf"</{re.escape(tag_name)}\s*>")
                close_match = close_rx.search(content, open_end)
                if not close_match:
                    continue
                inner_text = content[open_end : close_match.start()]
                if re.search(r"<[A-Z]", inner_text):
                    continue
                container_found = (
                    tag_start,
                    open_end,
                    close_match.start(),
                    close_match.end(),
                    tag_name,
                    attrs_str,
                    inner_text,
                )
                break

            if container_found:
                (
                    tag_start,
                    open_end,
                    close_start,
                    close_end,
                    tag_name,
                    attrs_str,
                    inner_content_masked,
                ) = container_found
                inner_content = _unmask_markdown_code(inner_content_masked, code_masks)

                if tag_name in self.custom_tags:
                    attrs = parse_attributes(attrs_str)
                    callable_obj = self.custom_tags[tag_name]

                    # Check signature to see if it accepts children/content
                    if isinstance(callable_obj, type):
                        sig = inspect.signature(callable_obj.__init__)
                        params = list(sig.parameters.keys())
                        if "self" in params:
                            params.remove("self")
                    else:
                        sig = inspect.signature(callable_obj)
                        params = list(sig.parameters.keys())

                    param_name = None
                    if "children" in params:
                        param_name = "children"
                    elif "content" in params:
                        param_name = "content"

                    try:
                        if param_name:
                            child_markdown = Markdown(
                                content=inner_content,
                                allow_html=self.allow_html,
                                enable_mermaid=self.enable_mermaid,
                                enable_latex=self.enable_latex,
                                custom_tags=self.custom_tags,
                                custom_components=self.custom_components,
                                allowed_components=self.allowed_components,
                            )
                            attrs_with_child = dict(attrs)
                            attrs_with_child[param_name] = child_markdown
                            try:
                                instance = _validate_and_call(callable_obj, attrs_with_child)
                            except Exception:
                                attrs_with_child[param_name] = inner_content
                                instance = _validate_and_call(callable_obj, attrs_with_child)
                        else:
                            instance = _validate_and_call(callable_obj, attrs)

                        tag_counts[tag_name] = tag_counts.get(tag_name, 0) + 1
                        comp_id = f"{tag_name}_{tag_counts[tag_name]}"
                        self.custom_components[comp_id] = instance
                        replacement = f"![{tag_name}](/refast-component/{comp_id})"
                        content = content[:tag_start] + replacement + content[close_end:]
                    except Exception:
                        failed_marker = (
                            f"<__FAILED_CONT_{content[tag_start + 1 : close_start]}"
                            f"</__FAILED_CONT_{content[close_start + 2 : close_end]}"
                        )
                        content = content[:tag_start] + failed_marker + content[close_end:]
                else:
                    failed_marker = (
                        f"<__FAILED_CONT_{content[tag_start + 1 : close_start]}"
                        f"</__FAILED_CONT_{content[close_start + 2 : close_end]}"
                    )
                    content = content[:tag_start] + failed_marker + content[close_end:]
                continue

            # If no self-closing or container matches can be processed, we are done!
            break

        # Restore failed markers and code masks back to their original text
        content = (
            content.replace("<__FAILED_SELF_", "<")
            .replace("<__FAILED_CONT_", "<")
            .replace("</__FAILED_CONT_", "</")
        )
        return _unmask_markdown_code(content, code_masks)

    def _traversal_children(self) -> "list[Component]":
        children = super()._traversal_children()
        if hasattr(self, "custom_components") and self.custom_components:
            for comp in self.custom_components.values():
                if isinstance(comp, Component):
                    children.append(comp)
        return children

    def render(self) -> dict[str, Any]:
        processed_content = self._parse_custom_tags()
        serialized_components = {}
        for k, v in self.custom_components.items():
            if isinstance(v, Component):
                serialized_components[k] = self._render_component(v)
            elif hasattr(v, "render"):
                serialized_components[k] = v.render()
            else:
                serialized_components[k] = v

        props: dict[str, Any] = {
            "content": processed_content,
            "allow_html": self.allow_html,
            "enable_mermaid": self.enable_mermaid,
            "enable_latex": self.enable_latex,
            "class_name": self.class_name,
            "custom_components": serialized_components,
            **self._serialize_extra_props(),
        }
        if self.allowed_components is not None:
            props["allowed_components"] = self.allowed_components

        return {
            "type": self.component_type,
            "id": self.id,
            "props": props,
            "children": [],
        }


class BlockQuote(Component):
    """
    Blockquote component for styled quoted text with optional icon and citation.

    Example:
        ```python
        BlockQuote(
            "To be or not to be, that is the question.",
            cite="Hamlet, Shakespeare",
            color="default",
            icon="quote",
            icon_size=20,
        )
        BlockQuote(
            "Premature optimisation is the root of all evil.", cite="Donald Knuth", color="info"
        )
        BlockQuote(
            "With great power comes great responsibility.", color="destructive", icon="zap"
        )
        ```

    Args:
        children: The quoted text or child components to display as the quote body.
        cite: Optional attribution text displayed below the quote (e.g., author name).
        color: Color variant for the background and left border. Named options:
               "default", "secondary", "destructive", "info", "success", "warning".
               Also accepts any CSS color value (e.g., "blue", "#ff0000", "oklch(…)").
        icon: Optional Lucide icon name to display at the top of the quote
              (e.g., "quote", "flame", "info", "zap"). Uses the same icon names
              as the ``Icon`` component.
        icon_size: Size of the icon in pixels (default: 20).
        id: Optional component ID.
        class_name: Optional CSS class name.
        style: Optional inline styles as a dictionary.
    """

    component_type: str = "BlockQuote"

    def __init__(
        self,
        children: "ChildrenType" = None,
        cite: str | None = None,
        color: str = "default",
        icon: str | None = None,
        icon_size: int = 20,
        id: str | None = None,
        class_name: str = "",
        style: dict[str, Any] | None = None,
        parent_style: dict[str, Any] | None = None,
        extra_props: dict[str, Any] | None = None,
    ):
        super().__init__(
            id=id,
            class_name=class_name,
            style=style,
            parent_style=parent_style,
            extra_props=extra_props,
        )
        self.add_children(children)
        self.cite = cite
        self.color = color
        self.icon = icon
        self.icon_size = icon_size

    def render(self) -> dict[str, Any]:
        return {
            "type": self.component_type,
            "id": self.id,
            "props": {
                "cite": self.cite,
                "color": self.color,
                "icon": self.icon,
                "iconSize": self.icon_size,
                "class_name": self.class_name,
                **self._serialize_extra_props(),
            },
            "children": self._render_children(),
        }
