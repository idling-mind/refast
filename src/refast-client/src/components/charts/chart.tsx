import React from 'react';
import {
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  Legend as RechartsLegend,
} from 'recharts';
import { cn } from '../../utils';

export function ChartTooltip({
  cursor = false,
  content,
  ...props
}: React.ComponentProps<typeof RechartsTooltip>) {
  return (
    <RechartsTooltip
      content={content || <ChartTooltipContent />}
      cursor={cursor}
      {...props}
    />
  );
}
export function ChartLegend({
  content,
  ...props
}: React.ComponentProps<typeof RechartsLegend>) {
  return <RechartsLegend content={content} {...props} />;
}
ChartLegend.displayName = 'Legend';

// Chart context for theming
interface ChartConfig {
  [key: string]: {
    label: string;
    color?: string;
    icon?: React.ComponentType;
  };
}

const ChartContext = React.createContext<ChartConfig | null>(null);

export function useChart() {
  const context = React.useContext(ChartContext);
  if (!context) {
    throw new Error('useChart must be used within a ChartContainer');
  }
  return context;
}

function formatChartPrimitive(val: unknown): string {
  if (val === null || val === undefined) return '';
  if (typeof val === 'string' || typeof val === 'number' || typeof val === 'boolean') {
    return String(val);
  }
  try {
    return JSON.stringify(val) ?? String(val);
  } catch {
    return String(val);
  }
}

interface ChartContainerProps {
  config?: ChartConfig;
  children?: React.ReactNode;
  width?: React.ComponentProps<typeof ResponsiveContainer>['width'];
  height?: React.ComponentProps<typeof ResponsiveContainer>['height'];
  minHeight?: React.ComponentProps<typeof ResponsiveContainer>['minHeight'];
  maxHeight?: React.ComponentProps<typeof ResponsiveContainer>['maxHeight'];
  minWidth?: React.ComponentProps<typeof ResponsiveContainer>['minWidth'];
  aspect?: React.ComponentProps<typeof ResponsiveContainer>['aspect'];
  initialDimension?: React.ComponentProps<typeof ResponsiveContainer>['initialDimension'];
  debounce?: React.ComponentProps<typeof ResponsiveContainer>['debounce'];
  className?: string;
  style?: React.CSSProperties;
  id?: string;
  onResize?: React.ComponentProps<typeof ResponsiveContainer>['onResize'];
  'data-refast-id'?: string;
}

export function ChartContainer({
  config = {},
  children,
  width,
  height,
  minHeight,
  maxHeight,
  minWidth,
  aspect,
  initialDimension,
  debounce,
  className,
  style,
  id,
  onResize,
  'data-refast-id': dataRefastId,
}: ChartContainerProps) {
  const safeConfig = React.useMemo<ChartConfig>(() => {
    if (!config || typeof config !== 'object' || Array.isArray(config)) {
      return {};
    }
    return config;
  }, [config]);

  // Generate CSS variables for colors
  const cssVars = React.useMemo(() => {
    const vars: Record<string, string> = {};
    if (!safeConfig || typeof safeConfig !== 'object') {
      return vars;
    }
    Object.entries(safeConfig).forEach(([key, value]) => {
      if (value?.color) {
        vars[`--color-${key}`] = value.color;
      }
    });
    return vars;
  }, [safeConfig]);

  const validChildren = React.Children.toArray(children).filter(React.isValidElement);
  const primaryChild = validChildren[0] as React.ReactElement<any> | undefined;
  const extraChildren = validChildren.length > 1 ? validChildren.slice(1) : null;

  return (
    <ChartContext.Provider value={safeConfig}>
      {/* Outer div owns the className (e.g. h-72) and CSS vars so that
          ResponsiveContainer's own inline width/height styles don't override
          the Tailwind height class. */}
      <div
        className={cn('w-full', className)}
        style={{ ...cssVars, ...style }}
        id={id}
        data-refast-id={dataRefastId}
      >
        {primaryChild ? (
          <ResponsiveContainer
            width={width ?? '100%'}
            height={height ?? '100%'}
            minHeight={minHeight ?? 200}
            maxHeight={maxHeight ?? undefined}
            minWidth={minWidth ?? undefined}
            aspect={aspect ?? undefined}
            initialDimension={initialDimension ?? undefined}
            debounce={debounce ?? 50}
            onResize={onResize ?? undefined}
          >
            {primaryChild}
          </ResponsiveContainer>
        ) : null}
        {extraChildren}
      </div>
    </ChartContext.Provider>
  );
}

// Tooltip components
interface ChartTooltipContentProps {
  active?: boolean;
  payload?: any[];
  label?: unknown;
  indicator?: 'line' | 'dot' | 'dashed';
  hideLabel?: boolean;
  hideIndicator?: boolean;
  nameKey?: string;
  labelKey?: string;
}

export function ChartTooltipContent({
  active,
  payload,
  label,
  indicator = 'dot',
  hideLabel = false,
  hideIndicator = false,
  nameKey,
  labelKey,
}: ChartTooltipContentProps) {
  const config = React.useContext(ChartContext);

  if (!active || !payload?.length) {
    return null;
  }

  const rawLabel = labelKey ? payload[0]?.payload?.[labelKey] : label;
  const displayLabel =
    rawLabel !== undefined && rawLabel !== null && rawLabel !== ''
      ? formatChartPrimitive(rawLabel)
      : '';

  return (
    <div className="grid items-start gap-2 rounded-lg border border-border bg-background p-2 text-xs shadow-xl" style={{ minWidth: '8rem' }}>
      {!hideLabel && displayLabel && (
        <div className="font-medium text-foreground">{displayLabel}</div>
      )}
      <div className="grid gap-2">
        {payload.map((item, index) => {
          // For Pie charts item.name holds the per-slice nameKey value;
          // item.dataKey is the Pie's dataKey (same for every slice).
          // For RadialBar, item.payload.name holds the per-sector name (from data);
          // item.name is the RadialBar-level name prop (same for every sector).
          // For Line/Bar, item.name equals the series dataKey or label.
          const rawKey = nameKey
            ? item?.payload?.[nameKey]
            : (item?.payload?.name ?? item?.name ?? item?.dataKey);
          const key = formatChartPrimitive(rawKey);
          const configItem =
            config &&
            typeof config === 'object' &&
            key &&
            Object.prototype.hasOwnProperty.call(config, key)
              ? config[key]
              : undefined;
          const displayName = configItem?.label != null ? formatChartPrimitive(configItem.label) : key;
          const displayValue = formatChartPrimitive(item?.value);

          return (
            <div key={index} className="flex w-full flex-wrap items-stretch gap-2">
              {!hideIndicator && (
                <div
                  className={cn(
                    'h-2 w-2 shrink-0 rounded-sm',
                    indicator === 'dot' && 'rounded-full',
                    indicator === 'line' && 'w-1',
                    indicator === 'dashed' && 'w-0 border-2 border-dashed bg-transparent'
                  )}
                  style={{
                    // Prefer per-item fill (Pie, RadialBar, Funnel inject fill into data items)
                    // over the series-level color (which may be a static component fill).
                    // For Scatter, item.color and item.payload.fill are both undefined
                    // (Recharts v3 explicitly erases them for dimension entries); the
                    // Scatter Python component injects its series fill into each data
                    // point so item.payload.fill resolves correctly here.
                    backgroundColor: indicator === 'dashed' ? undefined : (item?.payload?.fill ?? item?.color),
                    borderColor: indicator === 'dashed' ? (item?.payload?.fill ?? item?.color) : undefined
                  }}
                />
              )}
              <div className="flex flex-1 justify-between leading-none">
                <span className="text-muted-foreground">
                  {displayName}
                </span>
                <span className="font-medium text-foreground">
                  {displayValue}
                </span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// Legend components
interface ChartLegendContentProps {
  payload?: any[];
  nameKey?: string;
  hideIcon?: boolean;
}

export function ChartLegendContent({
  payload,
  nameKey,
  hideIcon = false,
}: ChartLegendContentProps) {
  const config = React.useContext(ChartContext);

  if (!payload?.length) {
    return null;
  }

  return (
    <div className="flex flex-wrap items-center justify-center gap-4">
      {payload.map((item, index) => {
        // For Pie legend, item.value is the per-slice nameKey value;
        // item.dataKey is undefined on pie legend entries.
        // For Line/Bar legend, item.value equals the series name/dataKey.
        const rawKey = nameKey ? item?.payload?.[nameKey] : (item?.value ?? item?.dataKey);
        const key = formatChartPrimitive(rawKey);
        const configItem =
          config &&
          typeof config === 'object' &&
          key &&
          Object.prototype.hasOwnProperty.call(config, key)
            ? config[key]
            : undefined;
        const displayLabel = configItem?.label != null ? formatChartPrimitive(configItem.label) : key;

        return (
          <div key={index} className="flex items-center gap-1.5 text-sm">
            {!hideIcon && (
              <div
                className="h-2 w-2 rounded-full"
                style={{ backgroundColor: item?.color }}
              />
            )}
            <span className="text-muted-foreground">
              {displayLabel}
            </span>
          </div>
        );
      })}
    </div>
  );
}


ChartTooltip.displayName = 'Tooltip';
