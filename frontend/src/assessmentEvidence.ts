import type { Evidence } from "./types";

/** Locate a clause in the run's agreement sources, including uncited sections. */
export function relatedClausePassage(sources: Evidence[], clause: string) {
  const reference = clause.trim().replace(/^(?:clauses?|sections?)\s+/i, "");
  const range = reference.match(
    /^(\d+(?:\.\d+)*(?:\([a-z0-9]+\))?)\s*[-–—]\s*(\d+(?:\.\d+)*(?:\([a-z0-9]+\))?|\([a-z0-9]+\))$/i,
  );
  if (range) {
    const section = range[1].match(/^\d+/)?.[0];
    const endSection = range[2].startsWith("(")
      ? section
      : range[2].match(/^\d+/)?.[0];
    if (section !== endSection) return undefined;
    // A range links to its containing section; the stored locator remains the citation.
    const source =
      sources.find(
        (item) =>
          item.kind === "baseline" &&
          item.locator.match(/^(\d+)\.\s/)?.[1] === section,
      ) ??
      sources.find(
        (item) =>
          item.kind === "docx" &&
          !item.locator.endsWith(", original") &&
          item.text.match(/^\s*(\d+)\.\s/)?.[1] === section,
      );
    return source ? { source, quote: source.text } : undefined;
  }
  const word = sources.filter(
    (source) =>
      source.kind === "docx" &&
      source.locator
        .toLowerCase()
        .startsWith(`clause ${reference.toLowerCase()},`),
  );
  const proposed = word.find((source) => source.locator.endsWith(", proposed"));
  if (proposed) return { source: proposed, quote: proposed.text };

  for (const source of sources.filter((item) => item.kind === "baseline")) {
    const quote = source.text
      .split("\n")
      .find((line) => line.trimStart().startsWith(`**${reference}**`));
    if (quote) return { source, quote };
    const section = source.locator.match(/^(\d+)\.\s/)?.[1];
    const schedule = reference.match(/^schedule\s+(\d+)$/i)?.[1];
    const sourceSchedule = source.locator.match(/^schedule\s+(\d+)\b/i)?.[1];
    if (
      (section && section === reference) ||
      (schedule && schedule === sourceSchedule)
    ) {
      return { source, quote: source.text.split("\n")[0] };
    }
  }
  const source = word.find((item) => !item.locator.endsWith(", original"));
  if (source) return { source, quote: source.text };
}
