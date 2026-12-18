// Which model a question goes to (story 9.3). Pure functions: the picker and the hook use them, the tests call them directly.
import type { Choice, Models, ProviderInfo } from "./api";

export const providerOf = (models: Models, name: string): ProviderInfo | undefined => models.providers.find((p) => p.name === name);

/** The choice if its provider is available and has the model, else null (a provider can go away between two questions). */
export function validChoice(models: Models, choice: Choice | null): Choice | null {
  if (!choice) return null;
  const provider = providerOf(models, choice.provider);
  return provider?.available && provider.models.includes(choice.model) ? choice : null;
}

/**
 * The model that is selected when the person has not chosen: the configured one. If its provider is available but lacks the
 * model, the provider's first model. If its provider is not available: nothing. The page never moves to another provider by
 * itself, because that could send the question online (or to a slower model) without the person deciding.
 */
export function defaultChoice(models: Models): Choice | null {
  const provider = providerOf(models, models.default_provider);
  const first = provider?.models[0];
  if (!provider?.available || first === undefined) return null;
  return { provider: provider.name, model: provider.models.includes(models.default_model) ? models.default_model : first };
}

/** What the next question goes to: the person's choice, else the default, else null. */
export const effectiveChoice = (models: Models, choice: Choice | null): Choice | null => validChoice(models, choice) ?? defaultChoice(models);

/** The providers that cannot answer now, with what to do about each. */
export const unavailableProviders = (models: Models): ProviderInfo[] => models.providers.filter((p) => !p.available);

export const anyAvailable = (models: Models): boolean => models.providers.some((p) => p.available);

/** The picker's value for a choice, and back. `|` cannot be in a provider name. */
export const choiceKey = (choice: Choice): string => `${choice.provider}|${choice.model}`;
export function choiceFromKey(key: string): Choice {
  const at = key.indexOf("|");
  return { provider: key.slice(0, at), model: key.slice(at + 1) };
}

/** The sentence under the picker for an online model: what leaves the laptop. */
export const onlineNotice = (provider: ProviderInfo): string =>
  `Online model: your question and the passages found in your library are sent to ${provider.label}. The books and Wikipedia stay on this computer.`;
