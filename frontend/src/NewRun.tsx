import { MerchantSearch } from "./MerchantSearch";
import { dealDetails } from "./dealDetails";
import { useCallback, useState } from "react";
import type { DocumentInput, MatterInput } from "./types";
import { ErrorBanner, Icon, field } from "./ui";

export function NewRun({
  matters,
  actorId,
  close,
  create,
}: {
  matters: MatterInput[];
  actorId: string;
  close: () => void;
  create: (title: string, matter: MatterInput) => Promise<void>;
}) {
  const [matterId, setMatterId] = useState("");
  const [title, setTitle] = useState("");
  const [titleEdited, setTitleEdited] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const matter = matters.find((item) => item.matter_id === matterId);
  const onClose = useCallback(() => {
    if (!busy) close();
  }, [busy, close]);
  const submit = async () => {
    if (!matter || !title.trim()) return;
    setBusy(true);
    setError("");
    try {
      await create(title.trim(), matter);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <div className="new-run-page">
      <button className="back-link" onClick={onClose} disabled={busy}>
        <Icon name="back" size={13} />
        All matters
      </button>
      <div className="page-heading">
        <h1>New run</h1>
      </div>
      <div className="new-run-form">
        {error && <ErrorBanner message={error} />}
        {actorId !== "counsel-demo" && (
          <div className="inline-alert">
            Switch to Commercial Counsel to start and prepare a review.
          </div>
        )}
        <div className="form-field">
          <label htmlFor="run-title">Run title</label>
          <input
            id="run-title"
            value={title}
            maxLength={160}
            disabled={busy}
            placeholder="e.g. Merchant negotiation: initial review"
            onChange={(event) => {
              setTitleEdited(true);
              setTitle(event.target.value);
            }}
          />
        </div>
        <MerchantSearch
          matters={matters}
          value={matterId}
          disabled={busy}
          onChange={(value) => {
            const selected = matters.find((item) => item.matter_id === value);
            setMatterId(value);
            if (!titleEdited)
              setTitle(
                selected
                  ? `${field(selected.merchant.legal_name)}: review`
                  : "",
              );
          }}
        />
        {matter && (
          <div className="input-sections">
            <section className="input-section">
              <h3>Redlines</h3>
              <InputFiles
                source={`matters.json: ${matter.matter_id} redlines`}
                documents={matter.documents.filter(
                  (document) => document.bucket === "redlines",
                )}
              />
            </section>
            <section className="input-section">
              <h3>Deal details</h3>
              <p className="source-note">From deal registry</p>
              <dl className="registry-details">
                {dealDetails(matter).map((detail) => (
                  <div key={detail.label}>
                    <dt>{detail.label}</dt>
                    <dd>{detail.value}</dd>
                  </div>
                ))}
              </dl>
            </section>
            <section className="input-section">
              <h3>Cover note</h3>
              <InputFiles
                source={`matters.json: ${matter.matter_id} cover note`}
                documents={matter.documents.filter(
                  (document) => document.bucket === "cover_note",
                )}
              />
            </section>
            <section className="input-section">
              <h3>Supporting documents</h3>
              <InputFiles
                documents={matter.documents.filter(
                  (document) => document.bucket === "supporting",
                )}
              />
            </section>
            <section className="input-section">
              <h3>Other</h3>
              <InputFiles
                documents={matter.documents.filter(
                  (document) => document.bucket === "other",
                )}
              />
            </section>
          </div>
        )}
        <div className="new-run-actions">
          <button
            className="button secondary"
            onClick={onClose}
            disabled={busy}
          >
            Cancel
          </button>
          <button
            className="button primary"
            onClick={() => void submit()}
            disabled={
              busy || !matter || !title.trim() || actorId !== "counsel-demo"
            }
          >
            {busy ? (
              <span className="spinner" />
            ) : (
              <Icon name="arrow" size={14} />
            )}
            Start review
          </button>
        </div>
      </div>
    </div>
  );
}

function InputFiles({
  documents,
  source,
}: {
  documents: DocumentInput[];
  source?: string;
}) {
  if (!documents.length && !source)
    return <p className="input-empty">No files</p>;
  return (
    <ul className="input-files">
      {source && (
        <li>
          <Icon name="file" size={14} />
          <strong>{source}</strong>
        </li>
      )}
      {documents.map((document) => (
        <li key={document.document_id}>
          <Icon name="file" size={14} />
          <div>
            <strong>{document.filename.split(/[\\/]/).pop()}</strong>
          </div>
        </li>
      ))}
    </ul>
  );
}
