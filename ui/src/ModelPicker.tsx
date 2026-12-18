// The model picker (story 9.3): a drop-down with the models grouped by provider. Nothing about the providers is on the page
// until the list is open: a provider that cannot answer is greyed out there, and its (i) button shows why and what to do;
// an online model carries an "online" badge, and its tooltip says what leaves the computer.
import { useEffect, useRef, useState } from "react";
import type { Choice, Models, ProviderInfo } from "./api";
import { anyAvailable, effectiveChoice, onlineNotice, providerOf } from "./models";

type Props = { models: Models; choice: Choice | null; disabled: boolean; onChoose: (choice: Choice) => void };

export function ModelPicker({ models, choice, disabled, onChoose }: Props) {
  const [open, setOpen] = useState(false);
  const [why, setWhy] = useState<string | null>(null); // the provider whose hint is shown
  const root = useRef<HTMLDivElement>(null);
  const chosen = effectiveChoice(models, choice);
  const chosenProvider = chosen ? providerOf(models, chosen.provider) : undefined;
  const nothing = !anyAvailable(models);

  useEffect(() => {
    if (!open) return;
    const outside = (event: MouseEvent) => !root.current?.contains(event.target as Node) && setOpen(false);
    const escape = (event: KeyboardEvent) => event.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("mousedown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  const close = () => {
    setOpen(false);
    setWhy(null);
  };

  return (
    <div className="model-picker" ref={root}>
      <span className="model-picker-label" id="model-picker-label">Model</span>
      <button
        type="button"
        className="model-button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-labelledby="model-picker-label model-button-text"
        disabled={disabled}
        title={chosenProvider?.online ? onlineNotice(chosenProvider) : undefined}
        onClick={() => (open ? close() : setOpen(true))}
      >
        <span id="model-button-text">{chosen ? chosen.model : nothing ? "No model is available" : "Choose a model…"}</span>
        {chosenProvider?.online && <span className="badge-online">online</span>}
        <span aria-hidden="true">▾</span>
      </button>
      {open && (
        <div className="model-list" role="listbox" aria-labelledby="model-picker-label">
          {models.providers.map((provider) => (
            <Group key={provider.name} provider={provider} models={models} chosen={chosen} why={why} setWhy={setWhy}
              onPick={(model) => {
                onChoose({ provider: provider.name, model });
                close();
              }}
            />
          ))}
        </div>
      )}
    </div>
  );
}

type GroupProps = {
  provider: ProviderInfo;
  models: Models;
  chosen: Choice | null;
  why: string | null;
  setWhy: (name: string | null) => void;
  onPick: (model: string) => void;
};

function Group({ provider, models, chosen, why, setWhy, onPick }: GroupProps) {
  const state = provider.available ? (provider.online ? "online" : "local") : "not available";
  return (
    <div className={`model-group${provider.available ? "" : " unavailable"}`} role="group" aria-label={`${provider.label} · ${state}`}>
      <div className="model-group-head">
        <span>
          {provider.label} · {state}
        </span>
        {!provider.available && (
          <button
            type="button"
            className="why-button"
            aria-label={`Why is ${provider.label} not available?`}
            aria-expanded={why === provider.name}
            title={provider.hint}
            onClick={() => setWhy(why === provider.name ? null : provider.name)}
          >
            i
          </button>
        )}
      </div>
      {!provider.available && why === provider.name && (
        <p className="why-text" role="note">
          {provider.hint}
        </p>
      )}
      {provider.available &&
        Object.entries(provider.blocked ?? {}).map(([name, hint]) => (
          <div key={name}>
            <div role="option" aria-selected="false" aria-disabled="true" className="model-option blocked">
              <span>{name}</span>
              <button
                type="button"
                className="why-button"
                aria-label={`Why is ${name} not available?`}
                aria-expanded={why === `${provider.name}|${name}`}
                title={hint}
                onClick={() => setWhy(why === `${provider.name}|${name}` ? null : `${provider.name}|${name}`)}
              >
                i
              </button>
            </div>
            {why === `${provider.name}|${name}` && (
              <p className="why-text" role="note">
                {hint}
              </p>
            )}
          </div>
        ))}
      {provider.available &&
        provider.models.map((name) => {
          const isDefault = provider.name === models.default_provider && name === models.default_model;
          const selected = chosen?.provider === provider.name && chosen.model === name;
          return (
            <div
              key={name}
              role="option"
              aria-selected={selected}
              tabIndex={0}
              className={`model-option${selected ? " selected" : ""}`}
              title={provider.online ? onlineNotice(provider) : undefined}
              onClick={() => onPick(name)}
              onKeyDown={(event) => (event.key === "Enter" || event.key === " ") && (event.preventDefault(), onPick(name))}
            >
              {name}
              {isDefault ? " (default)" : ""}
              {provider.online && <span className="badge-online">online</span>}
            </div>
          );
        })}
    </div>
  );
}
