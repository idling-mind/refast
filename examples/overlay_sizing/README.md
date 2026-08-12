# Overlay Sizing Example

Demonstrates how to control the size of `Dialog`, `Sheet`, and `Drawer` overlay components (and their corresponding compositional content children: `DialogContent`, `SheetContent`, `DrawerContent`) using python parameters.

## Quick Start

Run the example application from the project root:

```bash
uv run uvicorn examples.overlay_sizing.app:app --port 8000
```

Open your browser to `http://localhost:8000`.

## Sizing Attributes

Each overlay component supports four size control attributes:

*   `width`: Sets the target width (e.g., `500px`, `90vw`, `calc(100% - 20px)`).
*   `height`: Sets the target height (e.g., `450px`, `80vh`).
*   `max_width`: Sets the maximum width constraint (e.g., `1000px`).
*   `max_height`: Sets the maximum height constraint.

If you specify custom values, Refast automatically overrides the default Tailwind limits (like `max-w-lg` on Dialogs or `sm:max-w-sm` on Sheets) on the React client side. If you omit any sizing attribute, that attribute will fall back to its standard styling default.

## API Usage

You can apply sizing parameters either on the high-level overlay wrapper component or directly on the compositional `Content` component:

### High-level Dialog / Wrapper Configuration

```python
# Dialog wrapper configured with custom sizing
Dialog(
    width="90vw",
    max_width="1000px",
    height="80vh",
    children=[
        DialogContent(
            children=[
                DialogHeader(DialogTitle("Project Dashboard")),
                DialogFooter(DialogCancel("Close")),
            ]
        )
    ]
)
```

### Compositional Content Configuration

```python
# Sizing configured directly on SheetContent
Sheet(
    id="inspection-sheet",
    children=[
        SheetContent(
            side="right",
            width="600px",
            max_width="95vw",
            children=[
                SheetHeader(SheetTitle("Detailed Metadata")),
                SheetFooter(SheetClose(Button("Close"))),
            ]
        )
    ]
)
```
