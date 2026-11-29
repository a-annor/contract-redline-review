import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Element, Root, RootContent, Text } from "hast";
import "./markdown.css";

/** Render source Markdown without executing embedded HTML or source instructions. */
export function MarkdownPassage({
  text,
  quote,
}: {
  text: string;
  quote?: string;
}) {
  // Headings and emphasis are formatting rather than part of the rendered quote.
  const phrase = quote
    ?.replace(/^#{1,6}\s+/gm, "")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .trim();
  const expression = phrase
    ? new RegExp(
        phrase
          .split(/\s+/)
          .map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
          .join("\\s+"),
        "i",
      )
    : null;
  function highlight() {
    return (tree: Root) => {
      const passages: {
        parent: Root | Element;
        index: number;
        node: Text;
        start: number;
        end: number;
      }[] = [];
      let renderedText = "";
      const blockTags = new Set([
        "p",
        "div",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "li",
        "ul",
        "ol",
        "blockquote",
        "pre",
        "table",
        "thead",
        "tbody",
        "tfoot",
        "tr",
        "th",
        "td",
        "figure",
        "figcaption",
        "hr",
        "br",
      ]);
      function separateBlock() {
        if (renderedText && !/\s$/.test(renderedText)) renderedText += "\n";
      }
      function collect(node: Root | RootContent) {
        if (!("children" in node)) return;
        const block = node.type === "element" && blockTags.has(node.tagName);
        if (block) separateBlock();
        node.children.forEach((child, index) => {
          if (child.type !== "text") {
            collect(child);
            return;
          }
          // Inline formatting does not add spaces: `**word**.` renders as `word.`.
          // Block and cell boundaries still separate otherwise adjacent words.
          const start = renderedText.length;
          renderedText += child.value;
          passages.push({
            parent: node,
            index,
            node: child,
            start,
            end: renderedText.length,
          });
        });
        if (block) separateBlock();
      }
      collect(tree);
      const match = expression?.exec(renderedText);
      if (!match) return;
      const end = match.index + match[0].length;
      // A quote may cross bold text or a link. Highlight every intersecting text
      // node while keeping the document's structure and source wording intact.
      for (const passage of passages.reverse()) {
        if (passage.end <= match.index || passage.start >= end) continue;
        const from = Math.max(0, match.index - passage.start);
        const to = Math.min(passage.node.value.length, end - passage.start);
        const value = passage.node.value;
        const replacement: (Text | Element)[] = [
          { type: "text", value: value.slice(0, from) },
          {
            type: "element",
            tagName: "mark",
            properties: {},
            children: [{ type: "text", value: value.slice(from, to) }],
          },
          { type: "text", value: value.slice(to) },
        ];
        passage.parent.children.splice(passage.index, 1, ...replacement);
      }
    };
  }
  return (
    <div className="markdown-passage">
      <Markdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[highlight]}
        skipHtml
      >
        {text}
      </Markdown>
    </div>
  );
}
