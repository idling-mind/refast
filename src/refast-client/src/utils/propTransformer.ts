/**
 * Shared prop transformation utilities.
 *
 * Extracts the prop normalization pipeline that was previously duplicated
 * between the main ComponentRenderer path and the chart child element
 * fast-path (buildChartElement). Both paths need:
 *   - snake_case → camelCase key normalisation
 *   - Safe declarative formatter string / descriptor → function conversion (NO eval/new Function)
 *   - null removal (Recharts expects undefined for absent optional props)
 *   - Prototype pollution protection (`__proto__`, `constructor`, `prototype`)
 *   - Event-handler key scoping for action-ref resolution
 *
 * Action-ref → handler resolution and component-tree → React element
 * resolution are injected via callbacks so this module stays free of React
 * and EventManager dependencies.
 */

import type { AnyActionRef } from '../types';
import {
  isCallbackRef,
  isJsCallbackRef,
  isBoundMethodCallbackRef,
  isSavePropRef,
  isChainedActionRef,
} from './actionExecutor';
import { isSafeObjectKey } from './index';

// ---------------------------------------------------------------------------
// Primitive transforms (exported so callers that need them individually can use them)
// ---------------------------------------------------------------------------

/**
 * Convert snake_case to camelCase.
 */
export function snakeToCamel(str: string): string {
  return str.replace(/_([a-z])/g, (_, letter) => letter.toUpperCase());
}

const FORMATTER_PROP_KEYS: ReadonlySet<string> = new Set([
  'tickFormatter',
  'tick_formatter',
  'labelFormatter',
  'label_formatter',
  'formatter',
]);

/**
 * Check if a prop key/value pair is a formatter string that should be
 * converted to a function. Checks for both camelCase and snake_case names.
 */
export function isFormatterString(key: string, value: unknown): boolean {
  return FORMATTER_PROP_KEYS.has(key) && typeof value === 'string';
}

/**
 * Structured declarative formatter descriptor (`contracts.md` §4).
 */
export interface FormatterDescriptor {
  $formatter:
    | 'number'
    | 'currency'
    | 'percent'
    | 'date'
    | 'datetime'
    | 'compact'
    | 'integer'
    | 'fixed';
  options?: Intl.NumberFormatOptions | Intl.DateTimeFormatOptions;
  locale?: string;
  prefix?: string;
  suffix?: string;
}

/**
 * Check if a value is a structured formatter descriptor: `{ "$formatter": "..." }`.
 */
export function isFormatterDescriptor(value: unknown): value is FormatterDescriptor {
  return (
    typeof value === 'object' &&
    value !== null &&
    '$formatter' in value &&
    typeof (value as Record<string, unknown>).$formatter === 'string'
  );
}

/**
 * Remove null values from a props object while stripping prototype-polluting keys.
 * Recharts expects undefined (not null) for absent optional props.
 */
export function removeNullValues(
  obj: Record<string, unknown>,
): Record<string, unknown> {
  const result: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(obj)) {
    if (!isSafeObjectKey(key)) continue;
    if (value !== null) {
      result[key] = value;
    }
  }
  return result;
}

/**
 * Check if a value is a field-getter sentinel: `{ "$field_getter": "keyName" }`.
 * Python components can emit this to turn any prop into `(entry) => entry[key]`
 * without component-specific frontend logic.
 */
export function isFieldGetterRef(value: unknown): value is { $field_getter: string } {
  return (
    typeof value === 'object' &&
    value !== null &&
    '$field_getter' in value &&
    typeof (value as Record<string, unknown>).$field_getter === 'string'
  );
}

/**
 * Create a field-getter function from a sentinel.
 * Returns `(entry) => entry[key]` as a string (falls back to empty string).
 * Guards against prototype-polluting keys and inherited properties.
 */
export function createFieldGetterFunction(
  key: string,
): (entry: Record<string, unknown>) => string {
  if (!isSafeObjectKey(key)) {
    console.warn(`[Refast] Blocked unsafe $field_getter key: '${key}'`);
    return () => '';
  }
  return (entry: Record<string, unknown>): string => {
    if (!entry || typeof entry !== 'object') return '';
    if (!Object.prototype.hasOwnProperty.call(entry, key)) return '';
    const v = entry[key];
    return v !== null && v !== undefined ? String(v) : '';
  };
}

// ---------------------------------------------------------------------------
// Safe declarative formatter compiler (CRIT-06 / contracts.md §4 — NO eval / new Function)
// ---------------------------------------------------------------------------

type CompiledFormatter = (value: unknown, index?: number) => string;
type EvalNode = (value: unknown, index: number) => unknown;

const MAX_FORMATTER_LENGTH = 500;
const MAX_PARSE_DEPTH = 10;

const SAFE_FORMATTER_METHODS: ReadonlySet<string> = new Set([
  'toFixed',
  'toLocaleString',
  'toUpperCase',
  'toLowerCase',
  'slice',
  'trim',
]);

function fallbackFormatter(value: unknown): string {
  if (value === null || value === undefined) return '';
  return String(value);
}

function clampDigits(raw: number, fallback: number): number {
  if (!Number.isFinite(raw)) return fallback;
  return Math.max(0, Math.min(20, Math.trunc(raw)));
}

function toFiniteNumber(value: unknown): number | null {
  if (typeof value === 'number') {
    return Number.isFinite(value) ? value : null;
  }
  if (typeof value === 'string' && value.trim() !== '') {
    const num = Number(value);
    return Number.isFinite(num) ? num : null;
  }
  return null;
}

function toValidDate(value: unknown): Date | null {
  if (value instanceof Date) {
    return Number.isNaN(value.getTime()) ? null : value;
  }
  if (typeof value === 'number' || typeof value === 'string') {
    const d = new Date(value);
    return Number.isNaN(d.getTime()) ? null : d;
  }
  return null;
}

function compileNumberIntlFormatter(
  locale: string | undefined,
  options: Intl.NumberFormatOptions | undefined,
  prefix: string = '',
  suffix: string = '',
): CompiledFormatter | null {
  try {
    const nf = new Intl.NumberFormat(locale, options);
    return (value: unknown): string => {
      if (value === null || value === undefined) return '';
      const num = toFiniteNumber(value);
      if (num === null) return `${prefix}${String(value)}${suffix}`;
      return `${prefix}${nf.format(num)}${suffix}`;
    };
  } catch {
    return null;
  }
}

function compileDateIntlFormatter(
  locale: string | undefined,
  options: Intl.DateTimeFormatOptions | undefined,
  prefix: string = '',
  suffix: string = '',
): CompiledFormatter | null {
  try {
    const df = new Intl.DateTimeFormat(locale, options);
    return (value: unknown): string => {
      if (value === null || value === undefined) return '';
      const date = toValidDate(value);
      if (date === null) return `${prefix}${String(value)}${suffix}`;
      return `${prefix}${df.format(date)}${suffix}`;
    };
  } catch {
    return null;
  }
}

/**
 * Compile a structured `FormatterDescriptor` object.
 */
function compileFormatterDescriptor(descriptor: FormatterDescriptor): CompiledFormatter {
  const { $formatter, options, locale, prefix = '', suffix = '' } = descriptor;
  const safePrefix = typeof prefix === 'string' ? prefix : '';
  const safeSuffix = typeof suffix === 'string' ? suffix : '';

  let compiled: CompiledFormatter | null = null;

  switch ($formatter) {
    case 'number':
      compiled = compileNumberIntlFormatter(
        locale,
        options as Intl.NumberFormatOptions | undefined,
        safePrefix,
        safeSuffix,
      );
      break;
    case 'currency':
      compiled = compileNumberIntlFormatter(
        locale,
        {
          style: 'currency',
          currency: 'USD',
          ...(options as Intl.NumberFormatOptions | undefined),
        },
        safePrefix,
        safeSuffix,
      );
      break;
    case 'percent':
      compiled = compileNumberIntlFormatter(
        locale,
        {
          style: 'percent',
          ...(options as Intl.NumberFormatOptions | undefined),
        },
        safePrefix,
        safeSuffix,
      );
      break;
    case 'compact':
      compiled = compileNumberIntlFormatter(
        locale,
        {
          notation: 'compact',
          ...(options as Intl.NumberFormatOptions | undefined),
        },
        safePrefix,
        safeSuffix,
      );
      break;
    case 'integer':
      compiled = compileNumberIntlFormatter(
        locale,
        {
          maximumFractionDigits: 0,
          ...(options as Intl.NumberFormatOptions | undefined),
        },
        safePrefix,
        safeSuffix,
      );
      break;
    case 'fixed':
      compiled = compileNumberIntlFormatter(
        locale,
        {
          minimumFractionDigits: 2,
          maximumFractionDigits: 2,
          ...(options as Intl.NumberFormatOptions | undefined),
        },
        safePrefix,
        safeSuffix,
      );
      break;
    case 'date':
      compiled = compileDateIntlFormatter(
        locale,
        {
          dateStyle: 'medium',
          ...(options as Intl.DateTimeFormatOptions | undefined),
        },
        safePrefix,
        safeSuffix,
      );
      break;
    case 'datetime':
      compiled = compileDateIntlFormatter(
        locale,
        {
          dateStyle: 'medium',
          timeStyle: 'short',
          ...(options as Intl.DateTimeFormatOptions | undefined),
        },
        safePrefix,
        safeSuffix,
      );
      break;
    default:
      compiled = null;
  }

  if (!compiled) {
    console.warn(`[Refast] Invalid formatter descriptor:`, descriptor);
    return fallbackFormatter;
  }
  return compiled;
}

/**
 * Compile a preset token string (e.g. `"$currency"`, `"$currency:EUR"`,
 * `"$percent:1"`, `"$compact"`, `"$integer"`, `"$fixed:2"`, `"$number"`,
 * `"$date"`, `"$datetime"`).
 */
function compilePresetToken(expr: string): CompiledFormatter | null {
  const match = /^\$(currency|percent|compact|integer|fixed|number|date|datetime)(?::([A-Za-z0-9]+))?$/.exec(
    expr,
  );
  if (!match) return null;

  const [, kind, arg] = match;

  switch (kind) {
    case 'currency': {
      const currency = arg ? arg.toUpperCase() : 'USD';
      if (!/^[A-Z]{3}$/.test(currency)) return null;
      return compileNumberIntlFormatter(undefined, { style: 'currency', currency });
    }
    case 'percent': {
      if (arg !== undefined) {
        if (!/^\d+$/.test(arg)) return null;
        const digits = clampDigits(Number(arg), 0);
        return compileNumberIntlFormatter(undefined, {
          style: 'percent',
          minimumFractionDigits: digits,
          maximumFractionDigits: digits,
        });
      }
      return compileNumberIntlFormatter(undefined, { style: 'percent' });
    }
    case 'compact': {
      if (arg !== undefined) {
        if (!/^\d+$/.test(arg)) return null;
        const digits = clampDigits(Number(arg), 1);
        return compileNumberIntlFormatter(undefined, {
          notation: 'compact',
          maximumFractionDigits: digits,
        });
      }
      return compileNumberIntlFormatter(undefined, { notation: 'compact' });
    }
    case 'integer': {
      if (arg !== undefined) return null;
      return compileNumberIntlFormatter(undefined, { maximumFractionDigits: 0 });
    }
    case 'fixed': {
      if (arg !== undefined && !/^\d+$/.test(arg)) return null;
      const digits = arg !== undefined ? clampDigits(Number(arg), 2) : 2;
      return (value: unknown): string => {
        if (value === null || value === undefined) return '';
        const num = toFiniteNumber(value);
        if (num === null) return String(value);
        return num.toFixed(digits);
      };
    }
    case 'number': {
      if (arg !== undefined) {
        if (!/^\d+$/.test(arg)) return null;
        const digits = clampDigits(Number(arg), 0);
        return compileNumberIntlFormatter(undefined, {
          minimumFractionDigits: digits,
          maximumFractionDigits: digits,
        });
      }
      return compileNumberIntlFormatter(undefined, undefined);
    }
    case 'date': {
      if (arg !== undefined) return null;
      return compileDateIntlFormatter(undefined, { dateStyle: 'medium' });
    }
    case 'datetime': {
      if (arg !== undefined) return null;
      return compileDateIntlFormatter(undefined, {
        dateStyle: 'medium',
        timeStyle: 'short',
      });
    }
    default:
      return null;
  }
}

/**
 * Compile a safe brace-template string such as `"{value}"`, `"${value}"`,
 * `"{value}%"`, `"${value:.2f}"`, `"{value:,.0f}"`, `"Q{index}"`, `"Q{index + 1}"`.
 */
function compileBraceTemplate(expr: string): CompiledFormatter | null {
  if (!expr.includes('{') && !expr.includes('}')) return null;

  const PLACEHOLDER_RE =
    /^\s*(value|index(?:\s*([+-])\s*(\d+))?)\s*(?::(,)?(?:\.(\d+))?([fd%])?)?\s*$/;

  const parts: ((value: unknown, index: number) => string)[] = [];
  let hasPlaceholder = false;
  let pos = 0;

  while (pos < expr.length) {
    const open = expr.indexOf('{', pos);
    const closeBeforeOpen = expr.indexOf('}', pos);

    // Unmatched '}' before next '{'
    if (closeBeforeOpen !== -1 && (open === -1 || closeBeforeOpen < open)) {
      return null;
    }

    if (open === -1) {
      const tail = expr.slice(pos);
      if (tail) parts.push(() => tail);
      break;
    }

    if (open > pos) {
      const literal = expr.slice(pos, open);
      parts.push(() => literal);
    }

    const close = expr.indexOf('}', open + 1);
    if (close === -1) return null;

    const inner = expr.slice(open + 1, close);
    // Reject nested braces inside a placeholder
    if (inner.includes('{')) return null;

    const m = PLACEHOLDER_RE.exec(inner);
    if (!m) return null;

    hasPlaceholder = true;
    const [, varExpr, idxOp, idxOffsetStr, commaFlag, precStr, fmtType] = m;
    const isIndex = varExpr.startsWith('index');
    const idxOffset = idxOffsetStr ? Number(idxOffsetStr) * (idxOp === '-' ? -1 : 1) : 0;

    const getRaw = isIndex
      ? (_v: unknown, idx: number): unknown => idx + idxOffset
      : (v: unknown): unknown => v;

    if (!commaFlag && precStr === undefined && !fmtType) {
      parts.push((v, idx) => {
        const raw = getRaw(v, idx);
        return raw === null || raw === undefined ? '' : String(raw);
      });
    } else {
      const digits = precStr !== undefined ? clampDigits(Number(precStr), 0) : undefined;
      const useGrouping = Boolean(commaFlag);

      if (fmtType === '%') {
        const nf = new Intl.NumberFormat('en-US', {
          style: 'percent',
          useGrouping,
          ...(digits !== undefined
            ? { minimumFractionDigits: digits, maximumFractionDigits: digits }
            : {}),
        });
        parts.push((v, idx) => {
          const raw = getRaw(v, idx);
          const num = toFiniteNumber(raw);
          return num === null ? String(raw ?? '') : nf.format(num);
        });
      } else if (fmtType === 'd') {
        const nf = new Intl.NumberFormat('en-US', {
          useGrouping,
          maximumFractionDigits: 0,
        });
        parts.push((v, idx) => {
          const raw = getRaw(v, idx);
          const num = toFiniteNumber(raw);
          return num === null ? String(raw ?? '') : nf.format(Math.trunc(num));
        });
      } else {
        // 'f' or numeric grouping/precision specifier
        const nf = new Intl.NumberFormat('en-US', {
          useGrouping,
          ...(digits !== undefined
            ? { minimumFractionDigits: digits, maximumFractionDigits: digits }
            : {}),
        });
        parts.push((v, idx) => {
          const raw = getRaw(v, idx);
          const num = toFiniteNumber(raw);
          return num === null ? String(raw ?? '') : nf.format(num);
        });
      }
    }

    pos = close + 1;
  }

  if (!hasPlaceholder) return null;

  return (value: unknown, index: number = 0): string => {
    if (value === null || value === undefined) return '';
    let out = '';
    for (const part of parts) {
      out += part(value, index);
    }
    return out;
  };
}

// ---------------------------------------------------------------------------
// Strict tokenizer + recursive-descent compiler for simple safe JS expressions
// ---------------------------------------------------------------------------

type Token =
  | { kind: 'ident'; value: string }
  | { kind: 'number'; value: number }
  | { kind: 'string'; value: string }
  | { kind: 'op'; value: '+' | '-' | '*' | '/' }
  | { kind: 'dot' }
  | { kind: 'lparen' }
  | { kind: 'rparen' }
  | { kind: 'comma' };

function tokenizeSafeExpression(input: string): Token[] | null {
  const tokens: Token[] = [];
  let i = 0;

  while (i < input.length) {
    const ch = input[i];

    // Skip whitespace
    if (ch === ' ' || ch === '\t' || ch === '\n' || ch === '\r') {
      i++;
      continue;
    }

    // Numbers
    if (ch >= '0' && ch <= '9') {
      let end = i + 1;
      let hasDot = false;
      while (end < input.length) {
        const c = input[end];
        if (c >= '0' && c <= '9') {
          end++;
        } else if (c === '.' && !hasDot && end + 1 < input.length && input[end + 1] >= '0' && input[end + 1] <= '9') {
          hasDot = true;
          end++;
        } else {
          break;
        }
      }
      const num = Number(input.slice(i, end));
      if (!Number.isFinite(num)) return null;
      tokens.push({ kind: 'number', value: num });
      i = end;
      continue;
    }

    // String literals ('...' or "...")
    if (ch === "'" || ch === '"') {
      const quote = ch;
      i++;
      let str = '';
      let closed = false;
      while (i < input.length) {
        const c = input[i];
        if (c === '\\') {
          if (i + 1 >= input.length) return null;
          const next = input[i + 1];
          if (next === 'n') str += '\n';
          else if (next === 't') str += '\t';
          else str += next;
          i += 2;
        } else if (c === quote) {
          closed = true;
          i++;
          break;
        } else {
          str += c;
          i++;
        }
      }
      if (!closed) return null;
      tokens.push({ kind: 'string', value: str });
      continue;
    }

    // Identifiers (strict ASCII letters/digits/underscore)
    if ((ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') || ch === '_') {
      let end = i + 1;
      while (end < input.length) {
        const c = input[end];
        if (
          (c >= 'a' && c <= 'z') ||
          (c >= 'A' && c <= 'Z') ||
          (c >= '0' && c <= '9') ||
          c === '_'
        ) {
          end++;
        } else {
          break;
        }
      }
      tokens.push({ kind: 'ident', value: input.slice(i, end) });
      i = end;
      continue;
    }

    if (ch === '+' || ch === '-' || ch === '*' || ch === '/') {
      tokens.push({ kind: 'op', value: ch });
      i++;
      continue;
    }
    if (ch === '.') {
      tokens.push({ kind: 'dot' });
      i++;
      continue;
    }
    if (ch === '(') {
      tokens.push({ kind: 'lparen' });
      i++;
      continue;
    }
    if (ch === ')') {
      tokens.push({ kind: 'rparen' });
      i++;
      continue;
    }
    if (ch === ',') {
      tokens.push({ kind: 'comma' });
      i++;
      continue;
    }

    // Any other character (semicolon, brackets, braces, =, ?, :, !, &, |, $, etc.) is rejected.
    return null;
  }

  return tokens.length > 0 ? tokens : null;
}

function invokeSafeFormatterMethod(
  receiver: unknown,
  methodName: string,
  args: (string | number)[],
): unknown {
  switch (methodName) {
    case 'toFixed': {
      const num = toFiniteNumber(receiver);
      if (num === null) return String(receiver ?? '');
      const digits =
        args.length > 0 && typeof args[0] === 'number'
          ? clampDigits(args[0], 0)
          : 0;
      return num.toFixed(digits);
    }
    case 'toLocaleString': {
      const num = toFiniteNumber(receiver);
      if (num === null) return String(receiver ?? '');
      const locale = args.length > 0 && typeof args[0] === 'string' ? args[0] : undefined;
      try {
        return locale ? num.toLocaleString(locale) : num.toLocaleString();
      } catch {
        return num.toLocaleString();
      }
    }
    case 'toUpperCase':
      return String(receiver ?? '').toUpperCase();
    case 'toLowerCase':
      return String(receiver ?? '').toLowerCase();
    case 'trim':
      return String(receiver ?? '').trim();
    case 'slice': {
      const str = String(receiver ?? '');
      const start = args.length > 0 && typeof args[0] === 'number' ? Math.trunc(args[0]) : 0;
      const end =
        args.length > 1 && typeof args[1] === 'number' ? Math.trunc(args[1]) : undefined;
      return str.slice(start, end);
    }
    default:
      return String(receiver ?? '');
  }
}

function compileSafeSimpleExprNode(input: string): EvalNode | null {
  const tokens = tokenizeSafeExpression(input);
  if (!tokens) return null;

  let pos = 0;
  const peek = (): Token | undefined => tokens[pos];
  const consume = (): Token => tokens[pos++];

  function parseAdd(depth: number): EvalNode | null {
    if (depth > MAX_PARSE_DEPTH) return null;
    let left: EvalNode | null = parseMul(depth + 1);
    if (!left) return null;

    while (peek()?.kind === 'op' && (peek() as { kind: 'op'; value: string }).value.match(/^[+-]$/)) {
      const op = (consume() as { kind: 'op'; value: '+' | '-' }).value;
      const right: EvalNode | null = parseMul(depth + 1);
      if (!right) return null;
      const prevLeft: EvalNode = left;
      if (op === '+') {
        left = (v: unknown, idx: number): unknown => {
          const l = prevLeft(v, idx);
          const r = right(v, idx);
          if (typeof l === 'string' || typeof r === 'string') {
            return `${String(l ?? '')}${String(r ?? '')}`;
          }
          return Number(l) + Number(r);
        };
      } else {
        left = (v: unknown, idx: number): unknown =>
          Number(prevLeft(v, idx)) - Number(right(v, idx));
      }
    }
    return left;
  }

  function parseMul(depth: number): EvalNode | null {
    if (depth > MAX_PARSE_DEPTH) return null;
    let left: EvalNode | null = parseUnary(depth + 1);
    if (!left) return null;

    while (peek()?.kind === 'op' && (peek() as { kind: 'op'; value: string }).value.match(/^[*/]$/)) {
      const op = (consume() as { kind: 'op'; value: '*' | '/' }).value;
      const right: EvalNode | null = parseUnary(depth + 1);
      if (!right) return null;
      const prevLeft: EvalNode = left;
      if (op === '*') {
        left = (v: unknown, idx: number): unknown =>
          Number(prevLeft(v, idx)) * Number(right(v, idx));
      } else {
        left = (v: unknown, idx: number): unknown =>
          Number(prevLeft(v, idx)) / Number(right(v, idx));
      }
    }
    return left;
  }

  function parseUnary(depth: number): EvalNode | null {
    if (depth > MAX_PARSE_DEPTH) return null;
    const tok = peek();
    if (tok?.kind === 'op' && (tok.value === '-' || tok.value === '+')) {
      consume();
      const operand = parseUnary(depth + 1);
      if (!operand) return null;
      return tok.value === '-'
        ? (v, idx) => -Number(operand(v, idx))
        : (v, idx) => +Number(operand(v, idx));
    }
    return parsePostfix(depth + 1);
  }

  function parseConstantArg(): string | number | null {
    const tok = peek();
    if (!tok) return null;
    if (tok.kind === 'string') {
      consume();
      return tok.value;
    }
    if (tok.kind === 'number') {
      consume();
      return tok.value;
    }
    if (tok.kind === 'op' && (tok.value === '-' || tok.value === '+')) {
      consume();
      const numTok = peek();
      if (numTok?.kind === 'number') {
        consume();
        return tok.value === '-' ? -numTok.value : numTok.value;
      }
    }
    return null;
  }

  function parsePostfix(depth: number): EvalNode | null {
    if (depth > MAX_PARSE_DEPTH) return null;
    let node: EvalNode | null = parsePrimary(depth + 1);
    if (!node) return null;

    while (peek()?.kind === 'dot') {
      consume(); // '.'
      const methodTok = peek();
      if (!methodTok || methodTok.kind !== 'ident') return null;
      if (!SAFE_FORMATTER_METHODS.has(methodTok.value)) return null;
      const methodName = methodTok.value;
      consume();

      if (peek()?.kind !== 'lparen') return null;
      consume(); // '('

      const args: (string | number)[] = [];
      if (peek()?.kind !== 'rparen') {
        const firstArg = parseConstantArg();
        if (firstArg === null) return null;
        args.push(firstArg);

        while (peek()?.kind === 'comma') {
          consume();
          if (args.length >= 2) return null;
          const nextArg = parseConstantArg();
          if (nextArg === null) return null;
          args.push(nextArg);
        }
      }

      if (peek()?.kind !== 'rparen') return null;
      consume(); // ')'

      const receiverNode: EvalNode = node;
      node = (v: unknown, idx: number): unknown =>
        invokeSafeFormatterMethod(receiverNode(v, idx), methodName, args);
    }

    return node;
  }

  function parsePrimary(depth: number): EvalNode | null {
    if (depth > MAX_PARSE_DEPTH) return null;
    const tok = peek();
    if (!tok) return null;

    if (tok.kind === 'ident') {
      if (tok.value === 'value') {
        consume();
        return (v) => v;
      }
      if (tok.value === 'index') {
        consume();
        return (_v, idx) => idx;
      }
      // Reject all other identifiers (window, document, globalThis, alert, etc.)
      return null;
    }

    if (tok.kind === 'number') {
      consume();
      const num = tok.value;
      return () => num;
    }

    if (tok.kind === 'string') {
      consume();
      const str = tok.value;
      return () => str;
    }

    if (tok.kind === 'lparen') {
      consume();
      const inner = parseAdd(depth + 1);
      if (!inner) return null;
      if (peek()?.kind !== 'rparen') return null;
      consume();
      return inner;
    }

    return null;
  }

  const root = parseAdd(0);
  if (!root || pos !== tokens.length) return null;
  return root;
}

/**
 * Compile a backtick template literal expression such as `` `$${value}` ``,
 * `` `${value}%` ``, `` `${value.toFixed(2)}` ``, `` `$${value.toLocaleString()}` ``,
 * `` `Q${index + 1}` ``.
 */
function compileBacktickTemplate(expr: string): CompiledFormatter | null {
  if (expr.length < 2 || !expr.startsWith('`') || !expr.endsWith('`')) {
    return null;
  }

  const body = expr.slice(1, -1);
  const parts: ((value: unknown, index: number) => string)[] = [];
  let literalBuf = '';
  let i = 0;

  const flushLiteral = () => {
    if (literalBuf.length > 0) {
      const lit = literalBuf;
      parts.push(() => lit);
      literalBuf = '';
    }
  };

  while (i < body.length) {
    const ch = body[i];

    // Reject unescaped nested backticks
    if (ch === '`') return null;

    if (ch === '\\') {
      if (i + 1 >= body.length) return null;
      const next = body[i + 1];
      if (next === 'n') literalBuf += '\n';
      else if (next === 't') literalBuf += '\t';
      else literalBuf += next;
      i += 2;
      continue;
    }

    if (ch === '$' && body[i + 1] === '{') {
      flushLiteral();
      i += 2;
      const exprStart = i;
      let inQuote: "'" | '"' | null = null;
      let foundClose = false;

      while (i < body.length) {
        const c = body[i];
        if (inQuote) {
          if (c === '\\') {
            i += 2;
            continue;
          }
          if (c === inQuote) inQuote = null;
          i++;
          continue;
        }
        if (c === "'" || c === '"') {
          inQuote = c;
          i++;
          continue;
        }
        if (c === '`') return null;
        if (c === '{') return null; // Reject nested braces inside interpolation
        if (c === '}') {
          foundClose = true;
          break;
        }
        i++;
      }

      if (!foundClose) return null;
      const innerExpr = body.slice(exprStart, i).trim();
      if (!innerExpr) return null;

      const compiledNode = compileSafeSimpleExprNode(innerExpr);
      if (!compiledNode) return null;

      parts.push((v, idx) => {
        const res = compiledNode(v, idx);
        return res === null || res === undefined ? '' : String(res);
      });
      i++; // skip '}'
      continue;
    }

    literalBuf += ch;
    i++;
  }

  flushLiteral();

  return (value: unknown, index: number = 0): string => {
    if (value === null || value === undefined) return '';
    let out = '';
    for (const part of parts) {
      out += part(value, index);
    }
    return out;
  };
}

/**
 * Create a formatter function from a safe declarative string or structured
 * `FormatterDescriptor` object.
 *
 * Compiled ONCE at transform time — NEVER calls `new Function` or `eval`.
 *
 * Supported formats (`contracts.md` §4):
 *  1. Preset tokens: `"$currency"`, `"$currency:USD"`, `"$percent"`, `"$percent:1"`,
 *     `"$compact"`, `"$integer"`, `"$fixed:2"`, `"$number"`, `"$date"`, `"$datetime"`.
 *  2. Safe brace template strings: `"{value}"`, `"${value}"`, `"{value}%"`,
 *     `"${value:.2f}"`, `"{value:,.0f}"`, `"Q{index}"`.
 *  3. Backward-compatible safe simple expressions (strict AST parser):
 *     `` `$${value}` ``, `` `${value}%` ``, `` `${value.toFixed(2)}` ``,
 *     `` `$${value.toLocaleString()}` ``, `` `Q${index + 1}` ``,
 *     `value.toFixed(1)`, `value.toLocaleString()`, `value + '%'`, `'$' + value`,
 *     `value.slice(0, 3)`, `value.toUpperCase()`, `value.toLowerCase()`, `value.trim()`.
 *  4. Structured descriptor objects: `{ $formatter: "currency" | "number" | ... }`.
 *
 * Any unrecognized or unsafe JS expression is rejected safely with a console
 * warning and falls back to `String(value)`.
 */
export function createFormatterFunction(
  expression: string | FormatterDescriptor,
): CompiledFormatter {
  if (isFormatterDescriptor(expression)) {
    return compileFormatterDescriptor(expression);
  }

  if (typeof expression !== 'string') {
    console.warn('[Refast] Invalid formatter expression (expected string or descriptor).');
    return fallbackFormatter;
  }

  const trimmed = expression.trim();
  if (!trimmed || trimmed.length > MAX_FORMATTER_LENGTH || trimmed.includes(';')) {
    console.warn(`[Refast] Rejected unsafe or invalid formatter expression: '${expression}'`);
    return fallbackFormatter;
  }

  // 1. Preset tokens ($currency, $currency:EUR, $percent:1, $compact, $integer, $fixed:2, $number, $date, $datetime)
  if (trimmed.startsWith('$') && !trimmed.includes('{') && !trimmed.includes('}')) {
    const preset = compilePresetToken(trimmed);
    if (preset) return preset;
  }

  // 2. Backtick template literal expressions (`$${value}`, `Q${index + 1}`, etc.)
  if (trimmed.startsWith('`') && trimmed.endsWith('`')) {
    const bt = compileBacktickTemplate(trimmed);
    if (bt) return bt;
    console.warn(`[Refast] Rejected unsafe template formatter expression: '${expression}'`);
    return fallbackFormatter;
  }

  // 3. Safe brace template strings ("{value}", "${value}", "${value:.2f}", "{value:,.0f}", "Q{index}")
  if (trimmed.includes('{') || trimmed.includes('}')) {
    const brace = compileBraceTemplate(trimmed);
    if (brace) return brace;
    console.warn(`[Refast] Rejected unsafe brace formatter expression: '${expression}'`);
    return fallbackFormatter;
  }

  // 4. Safe simple expressions (value.toFixed(1), '$' + value, value.slice(0, 3), etc.)
  const node = compileSafeSimpleExprNode(trimmed);
  if (node) {
    return (value: unknown, index: number = 0): string => {
      if (value === null || value === undefined) return '';
      try {
        const result = node(value, index);
        return result === null || result === undefined ? '' : String(result);
      } catch {
        return String(value);
      }
    };
  }

  console.warn(`[Refast] Rejected unsafe formatter expression: '${expression}'`);
  return fallbackFormatter;
}

// ---------------------------------------------------------------------------
// Detection helpers
// ---------------------------------------------------------------------------

/**
 * Event handler prop keys eligible for action-ref resolution:
 *  - camelCase or snake_case event handlers starting with `on` followed by
 *    an uppercase letter or underscore (`onClick`, `on_click`, `onChange`,
 *    `onValueChange`, `onTick`, `onComplete`, `onOpenChange`, etc.), OR
 *  - explicit `action` / `cancel` props (e.g. toast/alert dialog action refs).
 *
 * Restricting action-ref resolution to event handler keys prevents untrusted
 * data props from accidentally or maliciously compiling `{ jsFunction: ... }`.
 */
const EVENT_HANDLER_PROP_RE = /^on(?:_[a-zA-Z]|[A-Z])/;
const EXPLICIT_ACTION_PROP_KEYS: ReadonlySet<string> = new Set(['action', 'cancel']);

export function isEventHandlerPropKey(key: string): boolean {
  return EVENT_HANDLER_PROP_RE.test(key) || EXPLICIT_ACTION_PROP_KEYS.has(key);
}

function isAnyActionRef(value: unknown): value is AnyActionRef {
  return (
    isCallbackRef(value) ||
    isJsCallbackRef(value) ||
    isBoundMethodCallbackRef(value) ||
    isSavePropRef(value) ||
    isChainedActionRef(value)
  );
}

function isComponentTree(value: unknown): boolean {
  if (typeof value !== 'object' || value === null) return false;
  const obj = value as Record<string, unknown>;
  return (
    typeof obj.type === 'string' &&
    (('props' in obj && typeof obj.props === 'object') ||
      ('children' in obj && Array.isArray(obj.children)))
  );
}

// ---------------------------------------------------------------------------
// Main transform
// ---------------------------------------------------------------------------

export interface PropTransformOptions {
  /**
   * Component id to inject as the `id` prop. Passed through as-is (no
   * snake_case conversion). When omitted no `id` prop is injected.
   */
  id?: string;
  /**
   * Called for every event-handler prop value that is an action ref
   * (CallbackRef, JsCallbackRef, SavePropRef, BoundMethodCallbackRef,
   * ChainedActionRef). Return the value the prop should have — typically a
   * React event-handler function. When omitted, action refs are passed through
   * unchanged.
   */
  resolveAction?: (value: AnyActionRef, camelKey: string) => unknown;
  /**
   * Called for every value that looks like a nested ComponentTree (an object
   * with a `type: string` field). Return the replacement value — typically a
   * React element.
   * When omitted, component-tree values are passed through unchanged.
   */
  resolveComponentTree?: (value: unknown, camelKey: string) => unknown;
}

/**
 * Normalize a raw props object received from the Python backend.
 *
 * Applies, in order:
 *  1. Prototype-pollution key guard (`__proto__`, `constructor`, `prototype`)
 *  2. snake_case → camelCase key conversion
 *  3. Action ref → handler (via `resolveAction`, ONLY on event-handler prop keys)
 *  4. Field-getter sentinel → function
 *  5. Formatter string / descriptor → safe compiled function
 *  6. Nested component tree → React element (via `resolveComponentTree`)
 *  7. null removal
 */
export function transformProps(
  rawProps: Record<string, unknown>,
  options: PropTransformOptions = {},
): Record<string, unknown> {
  const { id, resolveAction, resolveComponentTree } = options;
  const result: Record<string, unknown> = {};

  if (id !== undefined) result['id'] = id;
  if (!rawProps || typeof rawProps !== 'object') {
    return result;
  }

  for (const [key, value] of Object.entries(rawProps)) {
    if (!isSafeObjectKey(key)) continue;
    const camelKey = snakeToCamel(key);
    if (!isSafeObjectKey(camelKey)) continue;

    if (resolveAction && isEventHandlerPropKey(key) && isAnyActionRef(value)) {
      result[camelKey] = resolveAction(value, camelKey);
    } else if (isFieldGetterRef(value)) {
      result[camelKey] = createFieldGetterFunction(value.$field_getter);
    } else if (isFormatterString(key, value)) {
      result[camelKey] = createFormatterFunction(value as string);
    } else if (FORMATTER_PROP_KEYS.has(key) && isFormatterDescriptor(value)) {
      result[camelKey] = createFormatterFunction(value);
    } else if (resolveComponentTree && isComponentTree(value)) {
      result[camelKey] = resolveComponentTree(value, camelKey);
    } else {
      result[camelKey] = value;
    }
  }

  return removeNullValues(result);
}
