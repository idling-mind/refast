import React from 'react';
import { cn } from '../../utils';

// ============================================================================
// Form - intercepts the native submit event and routes data to a server callback
// ============================================================================

export interface FormFileMetadata {
  name: string;
  size: number;
  type: string;
}

export type FormFieldValue = string | FormFileMetadata;

interface FormProps {
  id?: string;
  className?: string;
  /** Callback fired when the form is submitted. Receives all named field values. */
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  onSubmit?: (data: Record<string, any>) => void;
  children?: React.ReactNode;
  'data-refast-id'?: string;
  /** Whether to include disabled form input values in the payload. Defaults to true. */
  includeDisabled?: boolean;
}

/**
 * Form component - wraps a native <form> element, prevents the default browser
 * submit and calls `onSubmit` with a plain key→value map of all named fields.
 *
 * The Refast ComponentRenderer converts the Python `on_submit` callback into
 * a handler that expects a plain object as its first argument.  By constructing
 * `data` from `FormData`, the server callback receives all field values as
 * keyword arguments.
 */
export function Form({
  id,
  className,
  onSubmit,
  children,
  includeDisabled = true,
  'data-refast-id': dataRefastId,
  ...props
}: FormProps): React.ReactElement<any> {
  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (onSubmit) {
      const formData = new FormData(event.currentTarget);

      if (includeDisabled) {
        // Include disabled input fields' values in the form payload
        const disabledElements = event.currentTarget.querySelectorAll<
          HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement
        >('input[name]:disabled, select[name]:disabled, textarea[name]:disabled');

        disabledElements.forEach((el) => {
          const name = el.name;
          if (!name) return;

          if (el instanceof HTMLInputElement) {
            if (el.type === 'checkbox' || el.type === 'radio') {
              if (el.checked) {
                formData.append(name, el.value);
              }
            } else if (el.type === 'file') {
              if (el.files) {
                for (let i = 0; i < el.files.length; i++) {
                  formData.append(name, el.files[i]);
                }
              }
            } else {
              formData.append(name, el.value);
            }
          } else if (el instanceof HTMLSelectElement) {
            if (el.multiple) {
              for (let i = 0; i < el.options.length; i++) {
                if (el.options[i].selected) {
                  formData.append(name, el.options[i].value);
                }
              }
            } else {
              formData.append(name, el.value);
            }
          } else if (el instanceof HTMLTextAreaElement) {
            formData.append(name, el.value);
          }
        });
      }

      const data: Record<string, FormFieldValue | FormFieldValue[]> = {};
      formData.forEach((value, key) => {
        const serialized: FormFieldValue =
          typeof File !== 'undefined' && value instanceof File
            ? { name: value.name, size: value.size, type: value.type }
            : String(value);
        if (Object.prototype.hasOwnProperty.call(data, key)) {
          const existing = data[key];
          if (Array.isArray(existing)) {
            existing.push(serialized);
          } else {
            data[key] = [existing, serialized];
          }
        } else {
          data[key] = serialized;
        }
      });
      onSubmit(data);
    }
  };

  return (
    <form
      id={id}
      className={cn('space-y-4', className)}
      onSubmit={handleSubmit}
      data-refast-id={dataRefastId}
      {...props}
    >
      {children}
    </form>
  );
}

// ============================================================================
// FormField - pairs an input with a label, hint text, and validation error
// ============================================================================

interface FormFieldProps {
  id?: string;
  htmlFor?: string;
  className?: string;
  /** Label text displayed above the field. */
  label?: string;
  /** Hint text displayed between the label and the input. */
  hint?: string;
  /** Validation error message displayed below the input. */
  error?: string;
  /** Shows a required asterisk next to the label. */
  required?: boolean;
  children?: React.ReactNode;
  'data-refast-id'?: string;
}

/**
 * FormField component - wraps form controls with a consistent label / hint /
 * error layout.
 */
export function FormField({
  id,
  htmlFor,
  className,
  label,
  hint,
  error,
  required = false,
  children,
  'data-refast-id': dataRefastId,
}: FormFieldProps): React.ReactElement<any> {
  const generatedId = React.useId();

  const childrenArray = React.Children.toArray(children);
  const singleChild = childrenArray.length === 1 && React.isValidElement(childrenArray[0])
    ? (childrenArray[0] as React.ReactElement<Record<string, unknown>>)
    : null;

  const childTreeId =
    singleChild?.props &&
    'tree' in singleChild.props &&
    typeof singleChild.props.tree === 'object' &&
    singleChild.props.tree !== null
      ? ((singleChild.props.tree as { id?: string }).id)
      : undefined;
  const directChildId = typeof singleChild?.props?.id === 'string' ? singleChild.props.id : undefined;

  const isDirectDomInput =
    singleChild !== null &&
    typeof singleChild.type === 'string' &&
    ['input', 'select', 'textarea'].includes(singleChild.type);

  const labelTargetId = htmlFor || directChildId || childTreeId || (isDirectDomInput ? generatedId : (id || generatedId));

  const renderedChildren =
    isDirectDomInput && !directChildId
      ? React.cloneElement(singleChild, { id: labelTargetId })
      : children;

  return (
    <div id={id} className={cn('space-y-1', className)} data-refast-id={dataRefastId}>
      {label && (
        <label
          htmlFor={labelTargetId}
          className="text-sm font-medium leading-none peer-disabled:cursor-not-allowed peer-disabled:opacity-70"
        >
          {label}
          {required && <span className="ml-1 text-destructive">*</span>}
        </label>
      )}
      {hint && (
        <p className="text-xs text-muted-foreground">{hint}</p>
      )}
      {renderedChildren}
      {error && (
        <p className="text-xs text-destructive">{error}</p>
      )}
    </div>
  );
}
