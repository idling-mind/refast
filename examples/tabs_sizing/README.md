# Tabs Sizing and Layout Example

This example demonstrates how to configure layout direction, sizes, and customize width constraints for the `Tabs` component and its sidebar triggers.

## Quick Start

Run the example application from the project root:

```bash
uv run uvicorn examples.tabs_sizing.app:app --port 8000
```

Open your browser to `http://localhost:8000`.

## Sizing and Layout Options

The `Tabs` component supports several attributes to control its layout and size:

*   `direction`: Either `"horizontal"` (default) or `"vertical"`. When vertical, the triggers act as a sidebar.
*   `size`: Sizing configuration for triggers. Supports `"xs"`, `"sm"`, `"md"` (default), `"lg"`, and `"xl"`.
*   `gap`: Margin/padding distance between tab items in pixels.
*   `style` / `class_name`: Controls properties on the main wrapper `div` (e.g. limiting overall width).
*   `tab_list_style` / `tab_list_class_name`: Customizes styling and width of the tab triggers container itself.

## Key Features Showcased

1.  **Vertical Stretch**: When labeled tab items are oriented vertically, they automatically stretch to fill the width of the sidebar and align text to the left (`justify-start`).
2.  **Icon-Only Centering**: When vertical items only contain icons, they remain square-sized and align to the center (`self-center`).
3.  **Width Overrides**: Restricting the sidebar to a custom width (e.g. `tab_list_style={"width": "220px"}`) while allowing buttons to fill that space correctly.
