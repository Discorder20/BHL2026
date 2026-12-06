export const UI_CHANGE_PROMPT_PARAM = "uiChangePrompt";

export function formatUiChangePrompt(instruction: string): string {
  const prompt = instruction.trim();
  if (/^zmień widok\b/i.test(prompt)) return prompt;
  return `Zmień widok: ${prompt}`;
}
