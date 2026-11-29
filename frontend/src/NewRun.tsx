import { useEffect, useId, useRef, useState } from "react";
import { MerchantSearch } from "./MerchantSearch";
import type { MatterInput } from "./types";
import { Dialog, ErrorBanner, Icon, field } from "./ui";

export interface NewRunDraft {
  matter: MatterInput;
  title: string;
  titleEdited: boolean;
}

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
  next: (draft: NewRunDraft) => void;
}) {
  const formId = useId();
  const [matterId, setMatterId] = useState(draft?.matter.matter_id ?? "");
  const [title, setTitle] = useState(draft?.title ?? "");
  const [titleEdited, setTitleEdited] = useState(draft?.titleEdited ?? false);
  const matter = matters.find((item) => item.matter_id === matterId);

  return (
    <Dialog
      title="New run"
      close={close}
      footer={
        <>
          <button className="button secondary" onClick={close}>
            Cancel
          </button>
          <button
            className="button primary"
            type="submit"
            form={formId}
            disabled={!matter || !title.trim()}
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
          if (matter && title.trim())
            next({ matter, title: title.trim(), titleEdited });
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

export function SupportingDocumentsPage({
  matter,
  files,
  setFiles,
  busy,
  back,
  start,
}: {
  matter: MatterInput;
  files: File[];
  setFiles: (files: File[]) => void;
  busy: boolean;
  back: () => void;
  start: () => Promise<void>;
}) {
  const picker = useRef<HTMLInputElement>(null);
  const dragDepth = useRef(0);
  const [dragging, setDragging] = useState(false);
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
  const supplied = matter.documents.filter(
    (document) => document.bucket === "supporting",
  );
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
      next.reduce((total, file) => total + file.size, 0) > maxUploadBytes
    ) {
      setError("Choose supporting files totalling 30 MB or less.");
    } else {
      setError("");
      setFiles(next);
    }
  };
  const submit = async () => {
    if (busy) return;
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
        <h1>Supporting documents</h1>
        <p>{field(matter.merchant.legal_name)}</p>
      </div>
      {error && <ErrorBanner message={error} />}
      <div
        className={`supporting-dropzone${dragging && !busy ? " is-dragging" : ""}`}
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
          event.preventDefault();
          dragDepth.current = 0;
          setDragging(false);
          addFiles(Array.from(event.dataTransfer.files));
        }}
      >
        <p>Drag and drop files here</p>
        <button
          className="button secondary"
          onClick={() => picker.current?.click()}
          disabled={busy}
        >
          Add files
        </button>
        <input
          ref={picker}
          type="file"
          accept={acceptedFiles}
          multiple
          hidden
          disabled={busy}
          aria-label="Supporting files"
          onChange={(event) => {
            addFiles(Array.from(event.currentTarget.files ?? []));
            event.currentTarget.value = "";
          }}
        />
        <p className="source-note">
          PDF, DOCX, PNG or JPEG. Up to 10 MB per file.
        </p>
      </div>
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
        <p className="input-empty">No supporting documents have been added.</p>
      )}
      <div className="new-run-actions">
        <button
          className="button primary"
          onClick={() => void submit()}
          disabled={busy}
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
