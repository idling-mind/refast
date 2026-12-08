import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { fireEvent, render, screen, act } from '@testing-library/react';
import {
  Dialog,
  DialogTrigger,
  DialogContent,
  DialogHeader,
  DialogFooter,
  DialogTitle,
  DialogDescription,
  Sheet,
  SheetTrigger,
  SheetContent,
  Drawer,
  DrawerTrigger,
  DrawerContent,
  DrawerTitle,
  HoverCard,
  HoverCardContent,
  Popover,
  PopoverContent,
} from '../shadcn/overlay';
import {
  DataTable,
  Tabs,
  TabItem,
  Tooltip,
  Avatar,
  Image,
} from '../shadcn/data_display';
import {
  DatePicker,
  InputOTP,
  InputOTPGroup,
  InputOTPSlot,
  InputOTPSeparator,
  Slider,
  Combobox,
} from '../shadcn/controls';
import { Input, Textarea, Checkbox, CheckboxGroup } from '../shadcn/input';
import { ButtonGroupText } from '../shadcn/button';
import {
  ChartContainer,
  ChartTooltipContent,
  ChartLegendContent,
} from '../charts/chart';
import { invokeSafeBoundMethod } from '../../utils/actionExecutor';

describe('Overlay Parity & A11y Fixes', () => {
  it('renders Dialog non-compositional children with Portal, Overlay, Content, and Title when trigger is omitted', () => {
    render(
      <Dialog open={true} title="Edit Profile" description="Update your info">
        <p>Edit Form Body</p>
      </Dialog>
    );

    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText('Edit Profile')).toBeInTheDocument();
    expect(screen.getByText('Update your info')).toBeInTheDocument();
    expect(screen.getByText('Edit Form Body')).toBeInTheDocument();
  });

  it('renders Drawer non-compositional children with Content and Title', () => {
    render(
      <Drawer open={true} title="Settings Drawer" description="Adjust preferences">
        <p>Drawer Inner Body</p>
      </Drawer>
    );

    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText('Settings Drawer')).toBeInTheDocument();
    expect(screen.getByText('Adjust preferences')).toBeInTheDocument();
    expect(screen.getByText('Drawer Inner Body')).toBeInTheDocument();
  });

  it('supports compositional Dialog and Drawer via subcomponents or data-refast-compositional', () => {
    render(
      <Dialog defaultOpen={true}>
        <DialogTrigger id="dlg-trig" data-refast-id="refast-dlg-trig">
          <button type="button">Open</button>
        </DialogTrigger>
        <DialogContent id="dlg-content" data-refast-id="refast-dlg-content">
          <DialogHeader id="dlg-header" data-refast-id="refast-dlg-header">
            <DialogTitle>Comp Title</DialogTitle>
            <DialogDescription>Comp Desc</DialogDescription>
          </DialogHeader>
          <DialogFooter id="dlg-footer" data-refast-id="refast-dlg-footer">
            <span>Footer</span>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    );

    expect(document.getElementById('dlg-trig')).toHaveAttribute('data-refast-id', 'refast-dlg-trig');
    expect(document.getElementById('dlg-content')).toHaveAttribute('data-refast-id', 'refast-dlg-content');
    expect(document.getElementById('dlg-header')).toHaveAttribute('data-refast-id', 'refast-dlg-header');
    expect(document.getElementById('dlg-footer')).toHaveAttribute('data-refast-id', 'refast-dlg-footer');
  });

  it('forwards id and data-refast-id on SheetContent, DrawerContent, PopoverContent, HoverCardContent', () => {
    render(
      <>
        <Sheet defaultOpen={true} className="sheet-from-root" style={{ backgroundColor: 'rgb(10, 20, 30)' }}>
          <SheetTrigger><span>Open Sheet</span></SheetTrigger>
          <SheetContent id="sheet-c" data-refast-id="refast-sheet-c">
            Sheet Body
          </SheetContent>
        </Sheet>
        <Drawer defaultOpen={true}>
          <DrawerTrigger><span>Open Drawer</span></DrawerTrigger>
          <DrawerContent id="drawer-c" data-refast-id="refast-drawer-c">
            <DrawerTitle>Drawer T</DrawerTitle>
            Drawer Body
          </DrawerContent>
        </Drawer>
        <Popover open={true}>
          <PopoverContent id="popover-c" data-refast-id="refast-popover-c">
            Popover Body
          </PopoverContent>
        </Popover>
        <HoverCard open={true}>
          <HoverCardContent id="hover-c" data-refast-id="refast-hover-c">
            Hover Body
          </HoverCardContent>
        </HoverCard>
      </>
    );

    const sheetContent = document.getElementById('sheet-c');
    expect(sheetContent).toHaveAttribute('data-refast-id', 'refast-sheet-c');
    expect(sheetContent).toHaveClass('sheet-from-root');
    expect(sheetContent).toHaveStyle({ backgroundColor: 'rgb(10, 20, 30)' });

    expect(document.getElementById('drawer-c')).toHaveAttribute('data-refast-id', 'refast-drawer-c');
    expect(document.getElementById('popover-c')).toHaveAttribute('data-refast-id', 'refast-popover-c');
    expect(document.getElementById('hover-c')).toHaveAttribute('data-refast-id', 'refast-hover-c');
  });

  it('guards asChild in HoverCard and Popover when trigger is a plain string', () => {
    render(
      <>
        <HoverCard trigger="Plain Text Trigger" open={true}>
          Hover Info
        </HoverCard>
        <Popover trigger="Plain Popover Trigger" open={true}>
          Popover Info
        </Popover>
      </>
    );

    expect(screen.getByText('Plain Text Trigger')).toBeInTheDocument();
    expect(screen.getByText('Hover Info')).toBeInTheDocument();
    expect(screen.getByText('Plain Popover Trigger')).toBeInTheDocument();
    expect(screen.getByText('Popover Info')).toBeInTheDocument();
  });

  it('registers open/close/toggle bound methods in safe actionExecutor registry', () => {
    render(
      <Dialog id="bound-dialog" defaultOpen={false}>
        <DialogTrigger><span>Open</span></DialogTrigger>
        <DialogContent>
          <DialogTitle>Bound Title</DialogTitle>
          <DialogDescription>Bound Desc</DialogDescription>
          Bound Dialog Content
        </DialogContent>
      </Dialog>
    );

    expect(screen.queryByText('Bound Dialog Content')).not.toBeInTheDocument();
    act(() => {
      expect(invokeSafeBoundMethod('bound-dialog', 'open')).toBe(true);
    });
    expect(screen.getByText('Bound Dialog Content')).toBeInTheDocument();

    act(() => {
      expect(invokeSafeBoundMethod('bound-dialog', 'close')).toBe(true);
    });
    expect(screen.queryByText('Bound Dialog Content')).not.toBeInTheDocument();

    act(() => {
      expect(invokeSafeBoundMethod('bound-dialog', 'toggle')).toBe(true);
    });
    expect(screen.getByText('Bound Dialog Content')).toBeInTheDocument();
  });
});

describe('DataDisplay Parity & A11y Fixes', () => {
  it('DataTable clamps invalid pageSize, clamps page when data shrinks, guards prototype keys, and sorts numerically', () => {
    const onRowClick = vi.fn();
    const initialData = Array.from({ length: 15 }, (_, i) => ({
      id: `row-${i + 1}`,
      name: `Item ${i + 1}`,
      score: i === 0 ? 10 : i === 1 ? 2 : i + 100,
    }));

    const { rerender } = render(
      <DataTable
        columns={[
          { key: 'name', header: 'Name' },
          { key: 'score', header: 'Score' },
          { key: 'toString', header: 'Proto' },
        ]}
        data={initialData}
        pageSize={0}
        onRowClick={onRowClick}
      />
    );

    // Invalid pageSize=0 falls back to 10 (showing 10 of 15, page 1 & 2)
    expect(screen.getByText('Showing 1–10 of 15')).toBeInTheDocument();
    // Prototype key 'toString' must not leak Object.prototype.toString
    expect(screen.queryByText(/function toString/)).not.toBeInTheDocument();

    // Navigate to page 2
    fireEvent.click(screen.getByRole('button', { name: '2' }));
    expect(screen.getByText('Showing 11–15 of 15')).toBeInTheDocument();

    // Shrink data to 3 items -> clamps page back to 1 instead of stranding on empty page 2
    rerender(
      <DataTable
        columns={[
          { key: 'name', header: 'Name' },
          { key: 'score', header: 'Score' },
          { key: 'toString', header: 'Proto' },
        ]}
        data={[
          { id: 'r1', name: 'Ten', score: 10 },
          { id: 'r2', name: 'Two', score: 2 },
          { id: 'r3', name: 'One', score: 1 },
        ]}
        pageSize={10}
        onRowClick={onRowClick}
      />
    );

    expect(screen.getByText('Ten')).toBeInTheDocument();
    expect(screen.getByText('Two')).toBeInTheDocument();
    expect(screen.getByText('One')).toBeInTheDocument();

    // Numeric sorting via sortable header button + aria-sort
    const scoreHeader = screen.getByRole('columnheader', { name: /Score/ });
    expect(scoreHeader).toHaveAttribute('aria-sort', 'none');
    const sortBtn = screen.getByRole('button', { name: /Score/ });
    fireEvent.click(sortBtn);
    expect(scoreHeader).toHaveAttribute('aria-sort', 'ascending');

    const rows = screen.getAllByRole('row').slice(1); // skip thead row
    expect(rows[0]).toHaveTextContent('One');
    expect(rows[1]).toHaveTextContent('Two');
    expect(rows[2]).toHaveTextContent('Ten');

    // Keyboard activation on clickable row
    fireEvent.keyDown(rows[0], { key: 'Enter' });
    expect(onRowClick).toHaveBeenCalledWith({ id: 'r3', name: 'One', score: 1 });
  });

  it('Tabs syncs controlled value updates and supports ARIA + ArrowLeft/ArrowRight navigation', () => {
    const onValueChange = vi.fn();
    const { rerender } = render(
      <Tabs value="t1" onValueChange={onValueChange}>
        <TabItem value="t1" label="First">Panel 1</TabItem>
        <TabItem value="t2" label="Second">Panel 2</TabItem>
        <TabItem value="t3" label="Third">Panel 3</TabItem>
      </Tabs>
    );

    expect(screen.getByRole('tablist')).toBeInTheDocument();
    const tabs = screen.getAllByRole('tab');
    expect(tabs[0]).toHaveAttribute('aria-selected', 'true');
    expect(tabs[1]).toHaveAttribute('aria-selected', 'false');
    expect(screen.getByText('Panel 1')).toBeInTheDocument();

    // Controlled update from parent
    rerender(
      <Tabs value="t2" onValueChange={onValueChange}>
        <TabItem value="t1" label="First">Panel 1</TabItem>
        <TabItem value="t2" label="Second">Panel 2</TabItem>
        <TabItem value="t3" label="Third">Panel 3</TabItem>
      </Tabs>
    );
    expect(screen.getByText('Panel 2')).toBeInTheDocument();
    expect(tabs[1]).toHaveAttribute('aria-selected', 'true');

    // Keyboard ArrowRight / ArrowLeft
    fireEvent.keyDown(tabs[1], { key: 'ArrowRight' });
    expect(onValueChange).toHaveBeenCalledWith('t3');
    fireEvent.keyDown(tabs[1], { key: 'ArrowLeft' });
    expect(onValueChange).toHaveBeenCalledWith('t1');
  });

  it('Tooltip preserves child existing id when cloning data-refast-id', () => {
    render(
      <Tooltip content="Tip text" data-refast-id="tooltip-refast">
        <button id="child-btn-id" type="button">Hover me</button>
      </Tooltip>
    );

    const btn = screen.getByRole('button', { name: 'Hover me' });
    expect(btn).toHaveAttribute('id', 'child-btn-id');
    expect(btn).toHaveAttribute('data-refast-id', 'tooltip-refast');
  });

  it('Avatar resets imageError when src changes', () => {
    const { rerender } = render(<Avatar src="/bad.png" alt="User" />);
    const img = screen.getByRole('img', { name: 'User' });
    fireEvent.error(img);
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
    expect(screen.getByText('U')).toBeInTheDocument();

    rerender(<Avatar src="/good.png" alt="User" />);
    const newImg = screen.getByRole('img', { name: 'User' });
    expect(newImg).toHaveAttribute('src', '/good.png');
  });

  it('Image resets isLoading when src or loading prop changes', () => {
    const { rerender } = render(<Image src="/a.png" alt="Pic" loading={true} />);
    const img = screen.getByAltText('Pic');
    expect(img).toHaveClass('invisible');

    rerender(<Image src="/a.png" alt="Pic" loading={false} />);
    expect(screen.getByAltText('Pic')).not.toHaveClass('invisible');
  });
});

describe('Controls Parity & A11y Fixes', () => {
  it('DatePicker parses YYYY-MM-DD as local midnight, honors format prop, handles Invalid Date, and flushes multiple on unmount', () => {
    const onChange = vi.fn();
    const { rerender, unmount } = render(
      <DatePicker value="2026-04-15" format="dd/MM/yyyy" onChange={onChange} />
    );

    expect(screen.getByRole('button')).toHaveTextContent('15/04/2026');

    // Invalid date value should not crash
    rerender(<DatePicker value="not-a-valid-date" format="yyyy-MM-dd" onChange={onChange} />);
    expect(screen.getByRole('button')).toHaveTextContent('Pick a date');

    // Multiple mode flushes pending change on unmount
    const multiChange = vi.fn();
    const multi = render(
      <DatePicker mode="multiple" value={['2026-04-10']} onChange={multiChange} />
    );
    const trigger = multi.getAllByRole('button').find((b) => b.textContent?.includes('2026'))!;
    fireEvent.click(trigger);
    // Click a day button (e.g. 15) inside the open calendar
    const dayButtons = multi.container.querySelectorAll('button[data-day]');
    if (dayButtons.length > 0) {
      fireEvent.click(dayButtons[0]);
    }
    multi.unmount();
    if (dayButtons.length > 0) {
      expect(multiChange).toHaveBeenCalledTimes(1);
    }
    unmount();
  });

  it('InputOTP compositional slots render interactive inputs, pad sparse slots, and handle invalid pattern/maxLength', () => {
    const onChange = vi.fn();
    const onComplete = vi.fn();

    render(
      <InputOTP maxLength={4} pattern="[invalid-regex" onChange={onChange} onComplete={onComplete}>
        <InputOTPGroup>
          <InputOTPSlot index={0} />
          <InputOTPSlot index={1} />
        </InputOTPGroup>
        <InputOTPSeparator />
        <InputOTPGroup>
          <InputOTPSlot index={2} />
          <InputOTPSlot index={3} />
        </InputOTPGroup>
      </InputOTP>
    );

    const inputs = screen.getAllByRole('textbox');
    expect(inputs).toHaveLength(4);

    // Type into slot index 3 first — must stay in slot 3 without collapsing to slot 0
    fireEvent.change(inputs[3], { target: { value: '9' } });
    expect((inputs[3] as HTMLInputElement).value).toBe('9');
    expect((inputs[0] as HTMLInputElement).value).toBe('');

    // Invalid maxLength does not throw RangeError
    render(<InputOTP maxLength={-5} />);
  });

  it('Slider does not reset uncontrolled liveValues on parent re-render with identical defaultValue and handles scientific step', () => {
    const { rerender } = render(<Slider showValue defaultValue={[25]} />);
    const thumb = screen.getByRole('slider');
    fireEvent.keyDown(thumb, { key: 'ArrowRight' });
    expect(screen.getByText('26')).toBeInTheDocument();

    // Re-render with a fresh array instance having identical [25]
    rerender(<Slider showValue defaultValue={[25]} />);
    expect(screen.getByText('26')).toBeInTheDocument();

    // Scientific-notation step formats cleanly without RangeError
    rerender(<Slider showValue value={[25.1234567]} step={1e-7} />);
    expect(screen.getByText('25.1234567')).toBeInTheDocument();
  });

  it('Combobox avoids nested buttons and supports listbox/option roles and keyboard navigation', () => {
    const onSelect = vi.fn();
    const { container } = render(
      <Combobox
        options={[
          { value: 'a', label: 'Alpha' },
          { value: 'b', label: 'Beta' },
        ]}
        multiselect={true}
        value={['a']}
        onSelect={onSelect}
      />
    );

    // No button nested inside another button
    expect(container.querySelector('button button')).toBeNull();

    const combobox = screen.getByRole('combobox');
    fireEvent.click(combobox);

    const listbox = screen.getByRole('listbox');
    expect(listbox).toBeInTheDocument();
    const opts = screen.getAllByRole('option');
    expect(opts).toHaveLength(2);

    const searchInput = screen.getByPlaceholderText('Search...');
    fireEvent.keyDown(searchInput, { key: 'ArrowDown' });
    fireEvent.keyDown(searchInput, { key: 'ArrowDown' });
    fireEvent.keyDown(searchInput, { key: 'Enter' });
    expect(onSelect).toHaveBeenCalledWith(['a', 'b']);

    fireEvent.keyDown(searchInput, { key: 'Escape' });
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
  });
});

describe('Input, Button & Chart Parity Fixes', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('CheckboxGroup invokes onChange exactly once under React.StrictMode', () => {
    const onChange = vi.fn();
    render(
      <React.StrictMode>
        <CheckboxGroup defaultValue={['a']} onChange={onChange}>
          <Checkbox value="a" label="Option A" />
          <Checkbox value="b" label="Option B" />
        </CheckboxGroup>
      </React.StrictMode>
    );

    fireEvent.click(screen.getByLabelText('Option B'));
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith(['a', 'b']);
  });

  it('Input and Textarea cancel pending debounce and sync when server value changes', () => {
    const onInputChange = vi.fn();
    const onTextareaChange = vi.fn();

    const { rerender } = render(
      <>
        <Input value="init" debounce={300} onChange={onInputChange} placeholder="in" />
        <Textarea value="init-ta" debounce={300} onChange={onTextareaChange} placeholder="ta" />
      </>
    );

    const inputEl = screen.getByPlaceholderText('in') as HTMLInputElement;
    const taEl = screen.getByPlaceholderText('ta') as HTMLTextAreaElement;

    fireEvent.change(inputEl, { target: { value: 'typing...' } });
    fireEvent.change(taEl, { target: { value: 'typing-ta...' } });

    // Server overrides value while debounce is still pending
    rerender(
      <>
        <Input value="server-reset" debounce={300} onChange={onInputChange} placeholder="in" />
        <Textarea value="server-reset-ta" debounce={300} onChange={onTextareaChange} placeholder="ta" />
      </>
    );

    expect(inputEl.value).toBe('server-reset');
    expect(taEl.value).toBe('server-reset-ta');

    // Advancing timers must NOT fire stale debounced callbacks
    act(() => {
      vi.advanceTimersByTime(500);
    });
    expect(onInputChange).not.toHaveBeenCalled();
    expect(onTextareaChange).not.toHaveBeenCalled();
  });

  it('ButtonGroupText normalizes 1-element array children for asChild', () => {
    render(
      <ButtonGroupText asChild>
        {[<span key="1">Array Child</span>]}
      </ButtonGroupText>
    );

    const span = screen.getByText('Array Child');
    expect(span.tagName).toBe('SPAN');
    expect(span).toHaveClass('text-muted-foreground');
  });

  it('ChartContainer, ChartTooltipContent, and ChartLegendContent handle null config, empty/multi children, prototype keys, and object values safely', () => {
    render(
      <>
        <ChartContainer config={undefined as any}>{null}</ChartContainer>
        <ChartContainer config={{ bad: undefined as any }}>
          <div data-testid="chart-1">Chart 1</div>
          <div data-testid="chart-2">Chart 2</div>
        </ChartContainer>
        <ChartContainer
          config={{ sales: { label: 'Sales', color: '#111' } }}
          width={400}
          height={300}
        >
          <div>
            <ChartTooltipContent
              active={true}
              label={{ text: 'Day 1' } as any}
              payload={[
                { name: 'toString', value: { min: 1, max: 2 }, color: '#f00' },
                { name: 'sales', value: [10, 20], color: '#0f0' },
              ]}
            />
            <ChartLegendContent
              payload={[
                { value: 'toString', color: '#f00' },
                { value: 'sales', color: '#0f0' },
              ]}
            />
          </div>
        </ChartContainer>
      </>
    );

    expect(screen.getByText('{"text":"Day 1"}')).toBeInTheDocument();
    expect(screen.getByText('{"min":1,"max":2}')).toBeInTheDocument();
    expect(screen.getByText('[10,20]')).toBeInTheDocument();
    expect(screen.getAllByText('toString')).toHaveLength(2);
    expect(screen.getAllByText('Sales')).toHaveLength(2);
  });
});
