import { useEffect, useRef, useState } from "react";
import { ErrorBanner } from "./ui";

type PageBounds = [left: number, top: number, right: number, bottom: number];
type RenderedPage = {
  number: number;
  total: number;
  image: string;
  highlights: PageBounds[];
};

export function PdfPagePreview({
  source,
  filename,
  page,
  highlights,
  onPageChange,
}: {
  source: string;
  filename: string;
  page: number;
  highlights: string[];
  onPageChange: (page: number) => void;
}) {
  const [rendered, setRendered] = useState<RenderedPage | null>(null);
  const [failedPage, setFailedPage] = useState<number | null>(null);
  const firstHighlight = useRef<HTMLElement>(null);
  const query = highlights.length
    ? `?${new URLSearchParams({ highlights: highlights.join(",") })}`
    : "";
  const url = `${source}/pages/${page}${query}`;

  useEffect(() => {
    const controller = new AbortController();
    let imageUrl: string | undefined;
    fetch(url, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error("Page preview unavailable");
        const total = Number(response.headers.get("X-PDF-Page-Count"));
        if (!Number.isInteger(total) || total < page) {
          throw new Error("Invalid PDF preview");
        }
        const boxes = JSON.parse(
          response.headers.get("X-PDF-Highlights") ?? "[]",
        ) as PageBounds[];
        const image = await response.blob();
        if (controller.signal.aborted) return;
        imageUrl = URL.createObjectURL(image);
        setFailedPage(null);
        setRendered({
          number: page,
          total,
          image: imageUrl,
          highlights: boxes,
        });
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailedPage(page);
      });
    return () => {
      controller.abort();
      if (imageUrl) URL.revokeObjectURL(imageUrl);
    };
  }, [url, page]);

  return (
    <div className="evidence-pdf">
      {rendered && rendered.total > 1 && (
        <nav className="pdf-navigation" aria-label="PDF pages">
          <button
            className="button secondary small"
            type="button"
            disabled={page <= 1}
            onClick={() => onPageChange(page - 1)}
          >
            Previous
          </button>
          <span role="status">
            Page {page} of {rendered.total}
          </span>
          <button
            className="button secondary small"
            type="button"
            disabled={page >= rendered.total}
            onClick={() => onPageChange(page + 1)}
          >
            Next
          </button>
        </nav>
      )}
      {failedPage === page ? (
        <ErrorBanner message="This page couldn’t be displayed. Use Open original to inspect the PDF." />
      ) : rendered?.number === page ? (
        <div className="pdf-sheet">
          <img
            src={rendered.image}
            alt={`${filename}, page ${page}`}
            onLoad={() =>
              firstHighlight.current?.scrollIntoView({ block: "center" })
            }
            onError={() => setFailedPage(page)}
          />
          {rendered.highlights.map(([left, top, right, bottom], index) => (
            <mark
              key={index}
              ref={index === 0 ? firstHighlight : undefined}
              className="pdf-passage-highlight"
              aria-hidden="true"
              style={{
                left: `${left * 100}%`,
                top: `${top * 100}%`,
                width: `${(right - left) * 100}%`,
                height: `${(bottom - top) * 100}%`,
              }}
            />
          ))}
        </div>
      ) : (
        <p className="pdf-loading" role="status">
          Loading page {page}…
        </p>
      )}
    </div>
  );
}
