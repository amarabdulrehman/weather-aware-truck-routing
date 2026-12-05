import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState } from "react";

import { api } from "../api/client";
import { useDebounced } from "../lib/useDebounced";
import type { Place } from "../types/api";

interface Props {
  label: string;
  placeholder: string;
  value: Place | null;
  onChange: (p: Place | null) => void;
}

const MIN_CHARS = 3;

export function PlaceAutocomplete({ label, placeholder, value, onChange }: Props) {
  const id = useId();
  const [text, setText] = useState(value?.label ?? "");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const blurTimer = useRef<number>(undefined);

  // Sync when the value is set from outside (example buttons).
  useEffect(() => {
    setText(value?.label ?? "");
  }, [value]);

  const debounced = useDebounced(text.trim(), 250);
  const enabled = open && debounced.length >= MIN_CHARS && debounced !== value?.label;
  const {
    data = [],
    isFetching,
    isError,
  } = useQuery({
    queryKey: ["geocode", debounced.toLowerCase()],
    queryFn: ({ signal }) => api.geocode(debounced, signal),
    enabled,
    staleTime: 10 * 60_000,
  });

  const pick = (p: Place) => {
    onChange(p);
    setText(p.label);
    setOpen(false);
  };

  const showList = open && enabled && (data.length > 0 || isError || !isFetching);

  return (
    <div className="relative">
      <label htmlFor={id} className="mb-1 block text-xs font-semibold tracking-wide text-slate-600">
        {label}
      </label>
      <input
        id={id}
        type="text"
        role="combobox"
        aria-expanded={showList}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        aria-activedescendant={showList && data[active] ? `${id}-opt-${active}` : undefined}
        autoComplete="off"
        spellCheck={false}
        placeholder={placeholder}
        value={text}
        className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 shadow-sm outline-none placeholder:text-slate-400 focus:border-sky-600 focus:ring-2 focus:ring-sky-600/20"
        onChange={(e) => {
          setText(e.target.value);
          setActive(0);
          setOpen(true);
          if (value && e.target.value !== value.label) onChange(null);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => {
          blurTimer.current = window.setTimeout(() => setOpen(false), 120);
        }}
        onKeyDown={(e) => {
          if (!showList) return;
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setActive((a) => Math.min(a + 1, data.length - 1));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((a) => Math.max(a - 1, 0));
          } else if (e.key === "Enter" && data[active]) {
            e.preventDefault();
            pick(data[active]);
          } else if (e.key === "Escape") {
            setOpen(false);
          }
        }}
      />
      {isFetching && enabled && (
        <span className="absolute right-3 top-[34px] h-3 w-3 animate-spin rounded-full border-2 border-slate-300 border-t-sky-600" />
      )}
      {showList && (
        <ul
          id={`${id}-list`}
          role="listbox"
          className="absolute z-30 mt-1 max-h-64 w-full overflow-auto rounded-lg border border-slate-200 bg-white py-1 text-sm shadow-lg"
          onMouseDown={() => window.clearTimeout(blurTimer.current)}
        >
          {isError && <li className="px-3 py-2 text-red-700">Search is unavailable. Try again.</li>}
          {!isError && data.length === 0 && (
            <li className="px-3 py-2 text-slate-500">No matching places</li>
          )}
          {data.map((p, i) => (
            <li
              key={`${p.lat},${p.lon},${p.label}`}
              id={`${id}-opt-${i}`}
              role="option"
              aria-selected={i === active}
              className={`cursor-pointer px-3 py-2 ${i === active ? "bg-sky-50 text-sky-900" : "text-slate-800"}`}
              onMouseEnter={() => setActive(i)}
              onClick={() => pick(p)}
            >
              {p.label}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
