import { describe, it, expect, vi } from 'vitest';
import { fireEvent, render, screen, act } from '@testing-library/react';
import { Container, Text, Fragment } from '../base';
import { Button, ButtonGroup, ButtonGroupSeparator, ButtonGroupText } from '../shadcn/button';
import { Card, CardHeader, CardContent, CardTitle } from '../shadcn/card';
import { Row, Column, Grid, Center } from '../shadcn/layout';
import { Input, Checkbox } from '../shadcn/input';
import { Slider } from '../shadcn/controls';
import { Heading, Paragraph, Link } from '../shadcn/typography';
import { Alert, Badge, Progress, Spinner } from '../shadcn/feedback';
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell, Avatar, Tabs, TabItem } from '../shadcn/data_display';
import { Collapsible, CollapsibleTrigger, CollapsibleContent, Iframe } from '../shadcn/utility';
import { Dialog, DialogTrigger, DialogContent, DialogTitle, DialogDescription } from '../shadcn/overlay';
import { Sheet, SheetTrigger, SheetContent } from '../shadcn/overlay';
import { Drawer, DrawerTrigger, DrawerContent } from '../shadcn/overlay';
import { Popover, PopoverTrigger, PopoverContent, HoverCard, HoverCardTrigger, HoverCardContent } from '../shadcn/overlay';

describe('Base Components', () => {
  it('renders Container', () => {
    render(<Container className="test-class">Content</Container>);
    expect(screen.getByText('Content')).toBeInTheDocument();
  });

  it('renders Text', () => {
    render(<Text>Hello World</Text>);
    expect(screen.getByText('Hello World')).toBeInTheDocument();
  });

  it('renders Fragment', () => {
    render(<Fragment><span>Child 1</span><span>Child 2</span></Fragment>);
    expect(screen.getByText('Child 1')).toBeInTheDocument();
    expect(screen.getByText('Child 2')).toBeInTheDocument();
  });
});

describe('Button Component', () => {
  it('renders button with text', () => {
    render(<Button>Click me</Button>);
    expect(screen.getByRole('button')).toHaveTextContent('Click me');
  });

  it('handles click events', () => {
    const onClick = vi.fn();
    render(<Button onClick={onClick}>Click</Button>);
    screen.getByRole('button').click();
    expect(onClick).toHaveBeenCalled();
  });

  it('can be disabled', () => {
    render(<Button disabled>Disabled</Button>);
    expect(screen.getByRole('button')).toBeDisabled();
  });

  it('shows loading state', () => {
    render(<Button loading>Loading</Button>);
    expect(screen.getByRole('button')).toBeDisabled();
  });
});

describe('Card Components', () => {
  it('renders card structure', () => {
    render(
      <Card>
        <CardHeader>
          <CardTitle>Title</CardTitle>
        </CardHeader>
        <CardContent>Content</CardContent>
      </Card>
    );
    expect(screen.getByText('Title')).toBeInTheDocument();
    expect(screen.getByText('Content')).toBeInTheDocument();
  });
});

describe('Layout Components', () => {
  it('renders Row', () => {
    render(<Row>Row content</Row>);
    expect(screen.getByText('Row content')).toBeInTheDocument();
  });

  it('renders Column', () => {
    render(<Column>Column content</Column>);
    expect(screen.getByText('Column content')).toBeInTheDocument();
  });

  it('renders Grid', () => {
    render(<Grid columns={2}>Grid content</Grid>);
    expect(screen.getByText('Grid content')).toBeInTheDocument();
  });

  it('renders Center', () => {
    render(<Center>Centered</Center>);
    expect(screen.getByText('Centered')).toBeInTheDocument();
  });
});

describe('Input Components', () => {
  it('renders Input', () => {
    render(<Input placeholder="Enter text" />);
    expect(screen.getByPlaceholderText('Enter text')).toBeInTheDocument();
  });

  it('applies Input className and style to the input element', () => {
    render(<Input placeholder="Styled input" className="input-custom" style={{ width: '321px' }} />);
    const input = screen.getByPlaceholderText('Styled input');
    expect(input).toHaveClass('input-custom');
    expect(input).toHaveStyle('width: 321px');
  });

  it('renders Checkbox with label', () => {
    render(<Checkbox label="Check me" />);
    expect(screen.getByText('Check me')).toBeInTheDocument();
  });

  it('renders Slider value in label row when label is present', () => {
    render(<Slider label="Volume" showValue value={[42]} />);
    const valueEl = screen.getByText('42');
    expect(valueEl).toHaveAttribute('data-slider-value-position', 'label');
  });

  it('renders Slider value inline when label is empty', () => {
    render(<Slider showValue value={[24]} />);
    const valueEl = screen.getByText('24');
    expect(valueEl).toHaveAttribute('data-slider-value-position', 'inline');
  });

  it('renders Slider range value for multi-thumb values', () => {
    render(<Slider showValue value={[80, 20]} />);
    expect(screen.getByText('20 - 80')).toBeInTheDocument();
  });

  it('hides Slider value when showValue is false', () => {
    render(<Slider value={[33]} />);
    expect(screen.queryByText('33')).not.toBeInTheDocument();
  });

  it('keeps onValueChange callback working with value display enabled', () => {
    const onValueChange = vi.fn();
    render(<Slider showValue defaultValue={[10]} onValueChange={onValueChange} />);

    const thumb = screen.getByRole('slider');
    fireEvent.keyDown(thumb, { key: 'ArrowRight' });

    expect(onValueChange).toHaveBeenCalled();
  });
});

describe('Typography Components', () => {
  it('renders Heading', () => {
    render(<Heading level={1}>Main Title</Heading>);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Main Title');
  });

  it('renders Paragraph', () => {
    render(<Paragraph>Some text</Paragraph>);
    expect(screen.getByText('Some text')).toBeInTheDocument();
  });

  it('renders Link', () => {
    render(<Link href="https://example.com">Click here</Link>);
    expect(screen.getByRole('link')).toHaveAttribute('href', 'https://example.com');
  });
});

describe('Feedback Components', () => {
  it('renders Alert', () => {
    render(<Alert>Alert message</Alert>);
    expect(screen.getByRole('alert')).toHaveTextContent('Alert message');
  });

  it('renders Badge', () => {
    render(<Badge>New</Badge>);
    expect(screen.getByText('New')).toBeInTheDocument();
  });

  it('renders Progress', () => {
    render(<Progress value={50} />);
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '50');
  });

  it('applies static striped style when striped="static"', () => {
    const { container } = render(<Progress value={25} striped="static" />);
    const indicator = container.querySelector('[role="progressbar"] > div');
    expect(indicator).toBeTruthy();
    // static stripes should add a background-image inline style
    expect((indicator as HTMLElement).style.backgroundImage).not.toBe('');
  });

  it('adds animate-stripes class when striped="animated"', () => {
    const { container } = render(<Progress value={25} striped="animated" />);
    const indicator = container.querySelector('[role="progressbar"] > div');
    expect(indicator).toBeTruthy();
    expect(indicator).toHaveClass('animate-stripes');
  });

  it('renders Spinner', () => {
    render(<Spinner />);
    expect(screen.getByRole('status')).toBeInTheDocument();
  });
});

describe('Data Display Components', () => {
  it('renders Table', () => {
    render(
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Header</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          <TableRow>
            <TableCell>Cell</TableCell>
          </TableRow>
        </TableBody>
      </Table>
    );
    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByText('Header')).toBeInTheDocument();
    expect(screen.getByText('Cell')).toBeInTheDocument();
  });

  it('renders Avatar with fallback', () => {
    render(<Avatar alt="John Doe" />);
    expect(screen.getByText('J')).toBeInTheDocument();
  });
});

describe('Collapsible Component', () => {
  it('renders Collapsible and exposes bound callbacks', () => {
    const { container } = render(
      <Collapsible id="test-collapsible" defaultOpen={false}>
        <CollapsibleTrigger><span>Toggle</span></CollapsibleTrigger>
        <CollapsibleContent>Secret Content</CollapsibleContent>
      </Collapsible>
    );

    const collapsibleEl = container.querySelector('#test-collapsible') as any;
    expect(collapsibleEl).toBeInTheDocument();
    
    // Assert methods are bound
    expect(typeof collapsibleEl.collapse).toBe('function');
    expect(typeof collapsibleEl.expand).toBe('function');
    expect(typeof collapsibleEl.toggle).toBe('function');

    // Test expand
    act(() => {
      collapsibleEl.expand();
    });
    expect(screen.getByText('Secret Content')).toBeInTheDocument();

    // Test collapse
    act(() => {
      collapsibleEl.collapse();
    });
    expect(screen.queryByText('Secret Content')).not.toBeInTheDocument();

    // Test toggle
    act(() => {
      collapsibleEl.toggle();
    });
    expect(screen.getByText('Secret Content')).toBeInTheDocument();
  });
});

describe('ButtonGroup Components', () => {
  it('renders ButtonGroup with horizontal orientation by default', () => {
    render(
      <ButtonGroup aria-label="Action buttons">
        <Button>A</Button>
        <Button>B</Button>
      </ButtonGroup>
    );
    const groupEl = screen.getByRole('group', { name: 'Action buttons' });
    expect(groupEl).toBeInTheDocument();
    expect(groupEl).toHaveAttribute('aria-orientation', 'horizontal');
    expect(groupEl).toHaveClass('flex-row');
  });

  it('renders ButtonGroup with vertical orientation', () => {
    render(
      <ButtonGroup aria-label="Action buttons" orientation="vertical">
        <Button>A</Button>
        <Button>B</Button>
      </ButtonGroup>
    );
    const groupEl = screen.getByRole('group', { name: 'Action buttons' });
    expect(groupEl).toHaveAttribute('aria-orientation', 'vertical');
    expect(groupEl).toHaveClass('flex-col');
  });

  it('renders ButtonGroupSeparator', () => {
    const { container } = render(<ButtonGroupSeparator data-testid="sep" />);
    const sep = container.firstChild;
    expect(sep).toHaveClass('bg-border');
    expect(sep).toHaveClass('w-px');
  });

  it('renders ButtonGroupText', () => {
    render(<ButtonGroupText>Muted text</ButtonGroupText>);
    expect(screen.getByText('Muted text')).toBeInTheDocument();
  });

  it('renders ButtonGroupText asChild', () => {
    render(
      <ButtonGroupText asChild>
        <label htmlFor="test-input">Test Label</label>
      </ButtonGroupText>
    );
    const label = screen.getByText('Test Label');
    expect(label.tagName).toBe('LABEL');
    expect(label).toHaveAttribute('for', 'test-input');
    expect(label).toHaveClass('text-muted-foreground');
  });
});

describe('Dialog Component bound methods', () => {
  it('renders Dialog and exposes bound callbacks', () => {
    const { container } = render(
      <Dialog id="test-dialog" defaultOpen={false}>
        <DialogTrigger><span>Open</span></DialogTrigger>
        <DialogContent>
          <DialogTitle>Dialog Title</DialogTitle>
          <DialogDescription>Dialog Description</DialogDescription>
          Dialog Body Content
        </DialogContent>
      </Dialog>
    );

    const dialogEl = container.querySelector('#test-dialog') as any;
    expect(dialogEl).toBeInTheDocument();
    
    // Assert methods are bound
    expect(typeof dialogEl.open).toBe('function');
    expect(typeof dialogEl.close).toBe('function');
    expect(typeof dialogEl.toggle).toBe('function');

    // Test open
    act(() => {
      dialogEl.open();
    });
    expect(screen.getByText('Dialog Body Content')).toBeInTheDocument();

    // Test close
    act(() => {
      dialogEl.close();
    });
    expect(screen.queryByText('Dialog Body Content')).not.toBeInTheDocument();

    // Test toggle
    act(() => {
      dialogEl.toggle();
    });
  });

  it('propagates sizing props from Dialog wrapper to DialogContent', () => {
    render(
      <Dialog defaultOpen={true} width="90vw" maxWidth="1000px" height="80vh">
        <DialogContent>
          <DialogTitle>Dialog Title</DialogTitle>
          <DialogDescription>Dialog Description</DialogDescription>
          Dialog Body Content
        </DialogContent>
      </Dialog>
    );
    const content = screen.getByRole('dialog');
    expect(content).toBeInTheDocument();
    expect(content.style.width).toBe('90vw');
    expect(content.style.maxWidth).toBe('1000px');
    expect(content.style.height).toBe('80vh');
  });
});

describe('Sheet Component bound methods', () => {
  it('renders Sheet and exposes bound callbacks', () => {
    const { container } = render(
      <Sheet id="test-sheet" defaultOpen={false}>
        <SheetTrigger><span>Open Sheet</span></SheetTrigger>
        <SheetContent>
          Sheet Body Content
        </SheetContent>
      </Sheet>
    );

    const sheetEl = container.querySelector('#test-sheet') as any;
    expect(sheetEl).toBeInTheDocument();
    
    // Assert methods are bound
    expect(typeof sheetEl.open).toBe('function');
    expect(typeof sheetEl.close).toBe('function');
    expect(typeof sheetEl.toggle).toBe('function');

    // Test open
    act(() => {
      sheetEl.open();
    });
    expect(screen.getByText('Sheet Body Content')).toBeInTheDocument();

    // Test close
    act(() => {
      sheetEl.close();
    });
    expect(screen.queryByText('Sheet Body Content')).not.toBeInTheDocument();

    // Test toggle
    act(() => {
      sheetEl.toggle();
    });
    expect(screen.getByText('Sheet Body Content')).toBeInTheDocument();
  });
});

describe('Drawer Component bound methods', () => {
  it('renders Drawer and exposes bound callbacks', () => {
    const { container } = render(
      <Drawer id="test-drawer">
        <DrawerTrigger><span>Open Drawer</span></DrawerTrigger>
        <DrawerContent>
          Drawer Body Content
        </DrawerContent>
      </Drawer>
    );

    const drawerEl = container.querySelector('#test-drawer') as any;
    expect(drawerEl).toBeInTheDocument();
    
    // Assert methods are bound
    expect(typeof drawerEl.open).toBe('function');
    expect(typeof drawerEl.close).toBe('function');
    expect(typeof drawerEl.toggle).toBe('function');

    // Test open
    act(() => {
      drawerEl.open();
    });
    expect(screen.getByText('Drawer Body Content')).toBeInTheDocument();

    // Test close
    act(() => {
      drawerEl.close();
    });
    expect(screen.queryByText('Drawer Body Content')).not.toBeInTheDocument();

    // Test toggle
    act(() => {
      drawerEl.toggle();
    });
  });
});

describe('Tabs Component', () => {
  it('renders Tabs and handles click events', () => {
    const onValueChange = vi.fn();
    render(
      <Tabs defaultValue="tab1" onValueChange={onValueChange}>
        <TabItem value="tab1" label="Tab 1">Content 1</TabItem>
        <TabItem value="tab2" label="Tab 2">Content 2</TabItem>
      </Tabs>
    );

    expect(screen.getByText('Content 1')).toBeInTheDocument();
    expect(screen.queryByText('Content 2')).not.toBeInTheDocument();

    const tab2Button = screen.getByText('Tab 2');
    fireEvent.click(tab2Button);

    expect(onValueChange).toHaveBeenCalledWith('tab2');
  });

  it('applies styling and sizing correctly, especially for vertical layout', () => {
    const { container } = render(
      <Tabs
        defaultValue="tab1"
        direction="vertical"
        style={{ width: '500px' }}
        tabListClassName="custom-tab-list"
        tabListStyle={{ width: '200px' }}
      >
        <TabItem value="tab1" label="Tab 1">Content 1</TabItem>
        <TabItem value="tab2" label="Tab 2">Content 2</TabItem>
      </Tabs>
    );

    // Main wrapper style and class check
    const mainWrapper = container.firstChild as HTMLElement;
    expect(mainWrapper).toHaveClass('flex-row');
    expect(mainWrapper.style.width).toBe('500px');

    // Tab list (sidebar) container style and class check
    const tabList = container.querySelector('.custom-tab-list') as HTMLElement;
    expect(tabList).toBeInTheDocument();
    expect(tabList).toHaveClass('flex-col');
    expect(tabList).toHaveClass('items-stretch');
    expect(tabList.style.width).toBe('200px');

    // Labeled tab item button stretch check
    const tab1Button = screen.getByText('Tab 1').closest('button');
    expect(tab1Button).toHaveClass('w-full');
    expect(tab1Button).toHaveClass('justify-start');
  });

  it('stretches horizontal tabs to full width when stretch is true', () => {
    const { container } = render(
      <Tabs
        defaultValue="tab1"
        direction="horizontal"
        stretch={true}
        tabListClassName="custom-tab-list"
      >
        <TabItem value="tab1" label="Tab 1">Content 1</TabItem>
        <TabItem value="tab2" label="Tab 2">Content 2</TabItem>
      </Tabs>
    );

    const tabList = container.querySelector('.custom-tab-list') as HTMLElement;
    expect(tabList).toBeInTheDocument();
    expect(tabList).toHaveClass('flex');
    expect(tabList).toHaveClass('w-full');

    const tab1Button = screen.getByText('Tab 1').closest('button');
    expect(tab1Button).toHaveClass('flex-1');
    expect(tab1Button).toHaveClass('justify-center');
  });
});


describe('Iframe Component', () => {
  it('renders iframe with basic src', () => {
    render(<Iframe src="https://example.com" title="Test Frame" />);
    const iframe = screen.getByTitle('Test Frame');
    expect(iframe).toBeInTheDocument();
    expect(iframe).toHaveAttribute('src', 'https://example.com');
  });

  it('renders iframe with srcdoc', () => {
    render(<Iframe srcdoc="<h1>Hello</h1>" title="Doc Frame" />);
    const iframe = screen.getByTitle('Doc Frame');
    expect(iframe).toBeInTheDocument();
    expect(iframe).toHaveAttribute('srcdoc', '<h1>Hello</h1>');
  });

  it('applies iframe specific properties', () => {
    render(
      <Iframe
        src="https://example.com"
        title="Settings Frame"
        name="test-name"
        allow="geolocation"
        sandbox="allow-scripts"
        referrerPolicy="no-referrer"
        loading="eager"
        width={400}
        height="500px"
      />
    );
    const iframe = screen.getByTitle('Settings Frame');
    expect(iframe).toBeInTheDocument();
    expect(iframe).toHaveAttribute('name', 'test-name');
    expect(iframe).toHaveAttribute('allow', 'geolocation');
    expect(iframe).toHaveAttribute('sandbox', 'allow-scripts');
    expect(iframe).toHaveAttribute('referrerPolicy', 'no-referrer');
    expect(iframe).toHaveAttribute('loading', 'eager');
    expect(iframe.style.width).toBe('400px');
    expect(iframe.style.height).toBe('500px');
  });
});

describe('Popover Component', () => {
  it('propagates align and side props from Popover wrapper to PopoverContent in compositional API', async () => {
    render(
      <Popover defaultOpen={true} align="start" side="top">
        <PopoverTrigger><span>Open</span></PopoverTrigger>
        <PopoverContent>
          Popover Body Content
        </PopoverContent>
      </Popover>
    );

    const content = screen.getByText('Popover Body Content');
    expect(content).toBeInTheDocument();
    expect(content).toHaveAttribute('data-align', 'start');
    expect(content).toHaveAttribute('data-side', 'top');
  });

  it('renders Popover and exposes bound callbacks', () => {
    const { container } = render(
      <Popover id="test-popover" defaultOpen={false}>
        <PopoverTrigger><span>Open</span></PopoverTrigger>
        <PopoverContent>
          Popover Body Content
        </PopoverContent>
      </Popover>
    );

    const popoverEl = container.querySelector('#test-popover') as any;
    expect(popoverEl).toBeInTheDocument();
    
    // Assert methods are bound
    expect(typeof popoverEl.open).toBe('function');
    expect(typeof popoverEl.close).toBe('function');
    expect(typeof popoverEl.toggle).toBe('function');

    // Test open
    act(() => {
      popoverEl.open();
    });
    expect(screen.getByText('Popover Body Content')).toBeInTheDocument();

    // Test close
    act(() => {
      popoverEl.close();
    });
    expect(screen.queryByText('Popover Body Content')).not.toBeInTheDocument();
  });
});

describe('HoverCard Component', () => {
  it('propagates align and side props from HoverCard wrapper to HoverCardContent in compositional API', () => {
    render(
      <HoverCard open={true} align="end" side="left">
        <HoverCardTrigger><span>Hover me</span></HoverCardTrigger>
        <HoverCardContent>
          HoverCard Body Content
        </HoverCardContent>
      </HoverCard>
    );

    const content = screen.getByText('HoverCard Body Content');
    expect(content).toBeInTheDocument();
    expect(content).toHaveAttribute('data-align', 'end');
    expect(content).toHaveAttribute('data-side', 'left');
  });
});



