import { describe, it, expect, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { Form, FormField } from '../shadcn/form';

describe('Form Component', () => {
  it('submits values of disabled input fields', () => {
    const onSubmit = vi.fn();
    render(
      <Form onSubmit={onSubmit}>
        <input type="text" name="enabled_input" defaultValue="enabled_val" />
        <input type="text" name="disabled_input" defaultValue="disabled_val" disabled />
        <textarea name="disabled_textarea" defaultValue="disabled_area_val" disabled />
        <select name="disabled_select" defaultValue="opt2" disabled>
          <option value="opt1">Option 1</option>
          <option value="opt2">Option 2</option>
        </select>
        <input type="checkbox" name="disabled_checked_checkbox" value="checkbox_val" defaultChecked disabled />
        <input type="checkbox" name="disabled_unchecked_checkbox" value="checkbox_val" disabled />
        <button type="submit" data-testid="submit-btn">Submit</button>
      </Form>
    );

    const submitBtn = screen.getByTestId('submit-btn');
    fireEvent.click(submitBtn);

    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit).toHaveBeenCalledWith({
      enabled_input: 'enabled_val',
      disabled_input: 'disabled_val',
      disabled_textarea: 'disabled_area_val',
      disabled_select: 'opt2',
      disabled_checked_checkbox: 'checkbox_val',
    });
  });

  it('excludes values of disabled input fields when includeDisabled is false', () => {
    const onSubmit = vi.fn();
    render(
      <Form onSubmit={onSubmit} includeDisabled={false}>
        <input type="text" name="enabled_input" defaultValue="enabled_val" />
        <input type="text" name="disabled_input" defaultValue="disabled_val" disabled />
        <textarea name="disabled_textarea" defaultValue="disabled_area_val" disabled />
        <button type="submit" data-testid="submit-btn">Submit</button>
      </Form>
    );

    const submitBtn = screen.getByTestId('submit-btn');
    fireEvent.click(submitBtn);

    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit).toHaveBeenCalledWith({
      enabled_input: 'enabled_val',
    });
  });

  it('serializes File values in FormData as file metadata objects rather than [object File]', () => {
    const onSubmit = vi.fn();
    const { container } = render(
      <Form onSubmit={onSubmit}>
        <input type="file" name="empty_file" />
        <input type="file" name="avatar" data-testid="disabled-file-input" disabled />
        <button type="submit" data-testid="submit-btn">Submit</button>
      </Form>
    );

    const disabledFileInput = screen.getByTestId('disabled-file-input') as HTMLInputElement;
    const file = new File(['hello'], 'photo.png', { type: 'image/png' });
    Object.defineProperty(disabledFileInput, 'files', {
      value: [file],
      configurable: true,
    });

    const formEl = container.querySelector('form')!;
    fireEvent.submit(formEl);

    expect(onSubmit).toHaveBeenCalledTimes(1);
    const submitted = onSubmit.mock.calls[0][0];
    expect(submitted.empty_file).toEqual({
      name: '',
      size: 0,
      type: 'application/octet-stream',
    });
    expect(submitted.avatar).toEqual({
      name: 'photo.png',
      size: 5,
      type: 'image/png',
    });
    expect(submitted.avatar).not.toBe('[object File]');
  });
});

describe('FormField Component', () => {
  it('wires htmlFor on label using useId fallback when id is omitted', () => {
    render(
      <FormField label="Username">
        <input type="text" />
      </FormField>
    );

    const input = screen.getByLabelText('Username');
    expect(input).toBeInTheDocument();
    expect(input.tagName).toBe('INPUT');
    expect(input.id).toBeTruthy();
  });

  it('uses child id for label htmlFor when child specifies id', () => {
    render(
      <FormField id="field-wrapper" label="Email Address">
        <input id="email-input" type="email" />
      </FormField>
    );

    const input = screen.getByLabelText('Email Address');
    expect(input).toHaveAttribute('id', 'email-input');
  });
});
