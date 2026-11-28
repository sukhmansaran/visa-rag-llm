"use client";

import { createContext, FormEvent, FormHTMLAttributes, useContext, useState } from "react";
import { AlertCircle } from "lucide-react";

/**
 * A form that checks its fields (required, email, length) in Pendu's own style instead of the browser's bubble,
 * which pages can't restyle. On submit, every field that fails gets a message under it (<FieldError name=...>),
 * is marked aria-invalid and linked to its message, and the first one takes focus; typing in a field clears its
 * message. `onSubmit` only runs when every field passes. Fields need a `name`.
 */

type Field = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

const ErrorsContext = createContext<Record<string, string>>({});

export const fieldErrorId = (name: string) => `${name}-error`;

function messageFor(field: Field): string {
    const v = field.validity;
    if (v.valueMissing) return field instanceof HTMLSelectElement ? "Choose one of the options." : "Fill in this field.";
    if (v.typeMismatch && field.type === "email") return "Enter an email address, like name@example.com.";
    if (v.tooShort && "minLength" in field) return `Use at least ${field.minLength} characters.`;
    if (v.tooLong && "maxLength" in field) return `Use at most ${field.maxLength} characters.`;
    if (v.rangeUnderflow || v.rangeOverflow || v.stepMismatch) return "Enter a number in the allowed range.";
    return "Check this field.";
}

function mark(field: Field, invalid: boolean) {
    const id = fieldErrorId(field.name);
    const described = (field.getAttribute("aria-describedby") || "").split(" ").filter(x => x && x !== id);
    if (invalid) {
        field.setAttribute("aria-invalid", "true");
        field.setAttribute("aria-describedby", [...described, id].join(" "));
    } else {
        field.removeAttribute("aria-invalid");
        if (described.length) field.setAttribute("aria-describedby", described.join(" "));
        else field.removeAttribute("aria-describedby");
    }
}

export function Form({ onSubmit, children, ...rest }: Omit<FormHTMLAttributes<HTMLFormElement>, "onSubmit"> & {
    onSubmit: (e: FormEvent<HTMLFormElement>) => void;
}) {
    const [errors, setErrors] = useState<Record<string, string>>({});

    const submit = (e: FormEvent<HTMLFormElement>) => {
        const fields = Array.from(e.currentTarget.elements)
            .filter((el): el is Field => (el instanceof HTMLInputElement || el instanceof HTMLSelectElement
                || el instanceof HTMLTextAreaElement) && Boolean(el.name) && !el.disabled);
        const invalid = fields.filter(f => !f.validity.valid);
        fields.forEach(f => mark(f, invalid.includes(f)));
        if (invalid.length) {
            e.preventDefault();
            setErrors(Object.fromEntries(invalid.map(f => [f.name, messageFor(f)])));
            invalid[0].focus();
            return;
        }
        setErrors({});
        onSubmit(e);
    };

    // Typing in a field (or choosing an option) clears its message; the next submit checks it again
    const clear = (e: FormEvent<HTMLFormElement>) => {
        const field = e.target as Field;
        if (!field.name || !(field.name in errors)) return;
        mark(field, false);
        setErrors(({ [field.name]: _, ...others }) => others);
    };

    return (
        <ErrorsContext.Provider value={errors}>
            <form noValidate onSubmit={submit} onInput={clear} onChange={clear} {...rest}>{children}</form>
        </ErrorsContext.Provider>
    );
}

/** The message for the field called `name`, shown under it when the last submit found a problem. */
export function FieldError({ name }: { name: string }) {
    const message = useContext(ErrorsContext)[name];
    if (!message) return null;
    return (
        <p id={fieldErrorId(name)} className="mt-1.5 flex items-center gap-1.5 text-sm font-semibold text-danger">
            <AlertCircle className="h-4 w-4 shrink-0" aria-hidden />
            {message}
        </p>
    );
}
