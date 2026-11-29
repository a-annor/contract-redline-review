import { useEffect, useId, useRef, useState } from "react";
import { MerchantSearch } from "./MerchantSearch";
import type { MatterInput } from "./types";
import { Dialog, ErrorBanner, Icon, field } from "./ui";

export interface NewRunDraft {
  matter: MatterInput;
  title: string;
  titleEdited: boolean;
}

export type CurrentMarkup = File | "demo" | null;

const maxFiles = 5;
const maxFileBytes = 10 * 1024 * 1024;
const maxUploadBytes = 30 * 1024 * 1024;
const acceptedFiles = ".pdf,.docx,.png,.jpg,.jpeg";

export function NewRunDialog({
  matters,
  draft,
  close,
  next,
}: {
  matters: MatterInput[];
  draft: NewRunDraft | null;
  close: () => void;
  next: (draft: NewRunDraft, useDemo: boolean) => void;
}) {
  const formId = useId();
  const [matterId, setMatterId] = useState(draft?.matter.matter_id ?? "");
  const [title, setTitle] = useState(draft?.title ?? "");
  const [titleEdited, setTitleEdited] = useState(draft?.titleEdited ?? false);
  const matter = matters.find((item) => item.matter_id === matterId);
  const trimmedTitle = title.trim();
  const selected = matter && trimmedTitle
    ? { matter, title: trimmedTitle, titleEdited }
    : null;

  return (
    <Dialog
      title="New run"
      close={close}
      footer={
        <>
          <button
            className="button secondary"
            type="button"
            onClick={() => selected && next(selected, true)}
            disabled={!selected}
          >
            Use demo documents
          </button>
          <button className="button secondary" onClick={close}>
            Cancel
          </button>
          <button
            className="button primary"
            type="submit"
            form={formId}
            disabled={!selected}
          >
            Continue
          </button>
        </>
      }
    >
      <form
        id={formId}
        onSubmit={(event) => {
          event.preventDefault();
          if (selected) next(selected, false);
        }}
      >
        <div className="form-field">
          <label htmlFor="run-title">Run title</label>
          <input
            id="run-title"
            value={title}
            maxLength={160}
            onChange={(event) => {
              setTitleEdited(true);
              setTitle(event.target.value);
            }}
          />
        </div>
        <MerchantSearch
          matters={matters}
          value={matterId}
          onChange={(value) => {
            setMatterId(value);
            if (!titleEdited) {
              const selected = matters.find((item) => item.matter_id === value);
              setTitle(
                selected
                  ? `${field(selected.merchant.legal_name)}: review`
                  : "",
              );
            }
          }}
        />
      </form>
    </Dialog>
  );
}

function DocumentDropzone({
  label,
  buttonLabel,
  description,
  accept,
  multiple = false,
  busy,
  onFiles,
}: {
  label: string;
  buttonLabel: string;
  description: string;
  accept: string;
  multiple?: boolean;
  busy: boolean;
  onFiles: (files: File[]) => void;
}) {
  const picker = useRef<HTMLInputElement>(null);
  const dragDepth = useRef(0);
  const [dragging, setDragging] = useState(false);

  return (
    <div
      className={`document-dropzone${dragging && !busy ? " is-dragging" : ""}`}
      onDragEnter={(event) => {
        if (!event.dataTransfer.types.includes("Files")) return;
        event.preventDefault();
        dragDepth.current += 1;
        setDragging(true);
      }}
      onDragOver={(event) => {
        if (!event.dataTransfer.types.includes("Files")) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = busy ? "none" : "copy";
      }}
      onDragLeave={(event) => {
        if (!event.dataTransfer.types.includes("Files")) return;
        dragDepth.current = Math.max(0, dragDepth.current - 1);
        if (dragDepth.current === 0) setDragging(false);
      }}
      onDrop={(event) => {
        if (!event.dataTransfer.types.includes("Files")) return;
        event.preventDefault();
        dragDepth.current = 0;
        setDragging(false);
        if (!busy) onFiles(Array.from(event.dataTransfer.files));
      }}
    >
      <p>{multiple ? "Drag and drop files here" : "Drag and drop a file here"}</p>
      <button
        className="button secondary"
        onClick={() => picker.current?.click()}
        disabled={busy}
      >
        {buttonLabel}
      </button>
      <input
        ref={picker}
        type="file"
        accept={accept}
        multiple={multiple}
        hidden
        disabled={busy}
        aria-label={label}
        onChange={(event) => {
          onFiles(Array.from(event.currentTarget.files ?? []));
          event.currentTarget.value = "";
        }}
      />
      <p className="source-note">{description}</p>
    </div>
  );
}

export function UploadDocumentsPage({
  matter,
  markup,
  setMarkup,
  files,
  setFiles,
  busy,
  back,
  start,
}: {
  matter: MatterInput;
  markup: CurrentMarkup;
  setMarkup: (markup: File | null) => void;
  files: File[];
  setFiles: (files: File[]) => void;
  busy: boolean;
  back: () => void;
  start: () => Promise<void>;
}) {
  const [error, setError] = useState("");
  useEffect(() => {
    const preventFileNavigation = (event: DragEvent) => {
      if (event.dataTransfer?.types.includes("Files")) event.preventDefault();
    };
    window.addEventListener("dragover", preventFileNavigation);
    window.addEventListener("drop", preventFileNavigation);
    return () => {
      window.removeEventListener("dragover", preventFileNavigation);
      window.removeEventListener("drop", preventFileNavigation);
    };
  }, []);
  const useDemo = markup === "demo";
  const markupFile = markup instanceof File ? markup : null;
  const supportingBytes = (selection: File[]) =>
    selection.reduce((total, file) => total + file.size, 0);
  const supplied = useDemo
    ? matter.documents.filter((document) => document.bucket === "supporting")
    : [];
  const demoMarkup = matter.documents.find(
    (document) => document.role === "markup" || document.bucket === "redlines",
  );
  const chooseMarkup = (selection: File[]) => {
    if (busy || !selection.length) return;
    const [file] = selection;
    if (selection.length !== 1 || !/\.docx$/i.test(file.name)) {
      setError(
        "Choose one DOCX with tracked changes for the markup.",
      );
    } else if (!file.size || file.size > maxFileBytes) {
      setError("The markup file must contain data and be 10 MB or less.");
    } else if (file.size + supportingBytes(files) > maxUploadBytes) {
      setError("Choose files totalling 30 MB or less.");
    } else {
      setError("");
      setMarkup(file);
    }
  };
  const addFiles = (selection: File[]) => {
    if (busy || !selection.length) return;
    const next = [...files, ...selection];
    if (next.length > maxFiles) {
      setError("Choose up to five supporting files.");
    } else if (
      selection.some((file) => !/\.(pdf|docx|png|jpe?g)$/i.test(file.name))
    ) {
      setError("Choose PDF, DOCX, PNG or JPEG files.");
    } else if (
      selection.some((file) => !file.size || file.size > maxFileBytes)
    ) {
      setError("Each file must contain data and be 10 MB or less.");
    } else if (
      supportingBytes(next) + (markupFile?.size ?? 0) >
      maxUploadBytes
    ) {
      setError("Choose files totalling 30 MB or less.");
    } else {
      setError("");
      setFiles(next);
    }
  };
  const submit = async () => {
    if (busy || !markup) return;
    setError("");
    try {
      await start();
    } catch (failure) {
      setError((failure as Error).message);
    }
  };

  return (
    <div className="new-run-page">
      <button className="back-link" onClick={back} disabled={busy}>
        <Icon name="back" size={13} />
        Back
      </button>
      <div className="page-heading">
        <h1>{useDemo ? "Demo documents" : "Upload documents"}</h1>
        <p>{field(matter.merchant.legal_name)}</p>
      </div>
      {error && <ErrorBanner message={error} />}
      <section className="upload-section" aria-labelledby="markup">
        <h2 id="markup">Markup</h2>
        {useDemo ? (
          <p>
            {demoMarkup
              ? demoMarkup.filename.split(/[\\/]/).pop()
              : "Redlines from deal registry"}
          </p>
        ) : (
          <>
            <DocumentDropzone
              label="Markup file"
              buttonLabel={markupFile ? "Replace file" : "Choose file"}
              description="Required. One DOCX with tracked changes, up to 10 MB."
              accept=".docx"
              busy={busy}
              onFiles={chooseMarkup}
            />
            {markupFile && (
              <ul className="input-files">
                <li>
                  <strong>{markupFile.name}</strong>
                  <button
                    className="button secondary small"
                    aria-label={`Remove ${markupFile.name}`}
                    onClick={() => {
                      setMarkup(null);
                      setError("");
                    }}
                    disabled={busy}
                  >
                    Remove
                  </button>
                </li>
              </ul>
            )}
          </>
        )}
      </section>
      <section
        className="upload-section"
        aria-labelledby="supporting-documents"
      >
        <h2 id="supporting-documents">Supporting documents</h2>
        <DocumentDropzone
          label="Supporting files"
          buttonLabel="Choose files"
          description="Optional. PDF, DOCX, PNG or JPEG, up to 10 MB per file."
          accept={acceptedFiles}
          multiple
          busy={busy}
          onFiles={addFiles}
        />
        {supplied.length || files.length ? (
          <ul className="input-files">
            {supplied.map((document) => (
              <li key={document.document_id}>
                <strong>{document.filename.split(/[\\/]/).pop()}</strong>
              </li>
            ))}
            {files.map((file, index) => (
              <li key={index}>
                <strong>{file.name}</strong>
                <button
                  className="button secondary small"
                  aria-label={`Remove ${file.name}`}
                  disabled={busy}
                  onClick={() => {
                    setFiles(files.filter((_, position) => index !== position));
                    setError("");
                  }}
                >
                  Remove
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="input-empty">
            No supporting documents have been added.
          </p>
        )}
      </section>
      <div className="new-run-actions">
        <button
          className="button primary"
          onClick={() => void submit()}
          disabled={busy || !markup}
        >
          {busy ? (
            <span className="spinner" />
          ) : (
            <Icon name="arrow" size={14} />
          )}
          {busy ? "Starting review…" : "Start review"}
        </button>
      </div>
    </div>
  );
}
