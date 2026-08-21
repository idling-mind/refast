# Refast Event Modifiers Example

This example demonstrates how to use the native event modifiers `stop_propagation` and `prevent_default` across different Refast action/callback types (`ctx.callback`, `ctx.js`, and `ctx.chain`).

It also showcases how parent/outer components can inspect whether default actions were prevented in nested children via `ctx.event_data` and client-side JavaScript.

## Modifiers Overview

### 1. `stop_propagation` (Event Bubbling Control)
In standard HTML, click events bubble up from child elements to their parents. 
* By adding `stop_propagation=True` (e.g., `ctx.callback(my_func, stop_propagation=True)`), the event's propagation is stopped at the source component, preventing any parent click handlers from firing.

### 2. `prevent_default` (Default Action Control)
Suppresses the browser's default action associated with the event (e.g. following a link, submitting a form on enter).
* By adding `prevent_default=True`, the default action is blocked, but your custom Python or JavaScript callback is still executed.

### 3. Inspecting Child Modifiers
During event bubbling, parent components can inspect the event modifier state:
* **Python side**: Read `ctx.event_data.get("default_prevented")` or `ctx.event_data.get("propagation_stopped")`.
* **JS side**: Access the boolean properties `event.defaultPrevented` and `event.propagationStopped`.

---

## Running the Showcase

To run the showcase locally, execute the following command from the repository root:

```bash
uv run python examples/event_modifiers/app.py
```

Then open your browser at [http://127.0.0.1:8000](http://127.0.0.1:8000).

---

## Code Breakdown

### Example 1: Bubbling and Stop Propagation
A nested clickable area inside a clickable container:
```python
# Card's click handler will trigger on any nested clicks unless propagation is stopped
Container(
    ...,
    on_click=ctx.callback(handle_outer_click),
    children=[
        # Bubbles and fires both inner and outer handlers
        Button("Normal Click (Bubbles)", on_click=ctx.callback(handle_inner_bubble)),
        
        # Stops propagation: only the inner handler fires
        Button("Stop Propagation", on_click=ctx.callback(handle_inner_stop, stop_propagation=True))
    ]
)
```

### Example 2: Preventing Navigation
Intercepting link clicks to execute server-side actions instead of navigating:
```python
# Normal navigation occurs
Link("Normal Navigation", href="https://google.com")

# Suppresses navigation and executes handle_default_link callback instead
Link(
    "Execute Server Callback Only",
    href="https://google.com",
    on_click=ctx.callback(handle_default_link, prevent_default=True)
)
```

### Example 3: Inspecting Child Modifier States
```python
# Parent gets notified of child's click and can check its defaultPrevented status
async def handle_parent_click(ctx: Context):
    default_prevented = ctx.event_data.get("default_prevented", False)
    # default_prevented is True if the child button was clicked
```

### Example 4: Keydown Interception
Preventing default text field submission behaviors:
```python
Input(
    placeholder="Press Enter...",
    on_keydown=ctx.js(
        "if (event.key === 'Enter') { refast.invoke(args.on_enter); }",
        on_enter=ctx.callback(handle_keydown_enter),
        prevent_default=True
    )
)
```
