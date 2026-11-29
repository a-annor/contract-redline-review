import { isOlderSnapshot } from "./runSnapshot";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, request, send } from "./api";
import type { Actor, Config, MatterInput, Run, RunDetail } from "./types";
import { ErrorBanner, Loading } from "./ui";
import { NewRunDialog, UploadDocumentsPage } from "./NewRun";
import type { CurrentMarkup, NewRunDraft } from "./NewRun";
import { MatterReview } from "./MatterReview";
import { Overview } from "./Overview";
import { RunList } from "./RunList";
import { ReviewerWorklist } from "./ReviewerWorklist";

const activeStatuses = [
  "queued",
  "extracting",
  "assessing",
  "validating",
  "summarizing",
];

const sessionKey = "redline-session";
interface Session {
  actorId: string;
  name: string;
  email: string;
}
const defaultAccount: Session = {
  actorId: "counsel-demo",
  name: "Jane Doe",
  email: "jane.doe@checkout.com",
};
const generalCounselAccount: Session = {
  actorId: "gc-demo",
  name: "Alex Morgan",
  email: "alex.morgan@checkout.com",
};
function selectedId() {
  const parts = window.location.hash.split("/");
  try {
    return parts[0] === "#runs" && parts[1]
      ? decodeURIComponent(parts[1])
      : null;
  } catch {
    return null;
  }
}
function selectedEscalationId() {
  const parts = window.location.hash.split("/");
  try {
    return parts[0] === "#runs" && parts[2] === "escalations" && parts[3]
      ? decodeURIComponent(parts[3])
      : null;
  } catch {
    return null;
  }
}
function newRunStep() {
  if (window.location.hash === "#new") return "setup";
  if (window.location.hash === "#new/documents") return "documents";
  return null;
}
function savedSession(): Session | null {
  try {
    const value = JSON.parse(localStorage.getItem(sessionKey) ?? "null");
    if (!value?.actorId) return null;
    return value.actorId === generalCounselAccount.actorId
      ? generalCounselAccount
      : defaultAccount;
  } catch {
    return null;
  }
}

export default function App() {
  const [session, setSession] = useState<Session | null>(savedSession);
  const sessionToken = useRef<object | null>(session ? {} : null);
  const [config, setConfig] = useState<Config | null>(null);
  const [matters, setMatters] = useState<MatterInput[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [runId, setRunId] = useState<string | null>(selectedId);
  const [failedRunId, setFailedRunId] = useState<string | null>(null);
  const [detailAttempt, setDetailAttempt] = useState(0);
  const [focusedEscalationId, setFocusedEscalationId] = useState<string | null>(
    selectedEscalationId,
  );
  const [newRun, setNewRun] = useState(newRunStep);
  const [draft, setDraft] = useState<NewRunDraft | null>(null);
  const activeDraft = useRef<NewRunDraft | null>(null);
  const [markup, setMarkup] = useState<CurrentMarkup>(null);
  const [supportingFiles, setSupportingFiles] = useState<File[]>([]);
  const startingReview = useRef(false);
  const [reviewStarting, setReviewStarting] = useState(false);
  const [overview, setOverview] = useState(
    window.location.hash === "#overview",
  );
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [bootstrapError, setBootstrapError] = useState("");
  const [bootstrapAttempt, setBootstrapAttempt] = useState(0);
  const refresh = useCallback(
    async () => setRuns(await request<Run[]>("/runs?include_archived=true")),
    [],
  );
  useEffect(() => {
    let current = true;
    const controller = new AbortController();
    setLoading(true);
    setBootstrapError("");
    // A failed source must not discard the other successfully loaded inputs.
    void Promise.allSettled([
      request<Config>("/config", { signal: controller.signal }).then(
        (value) => {
          if (current) setConfig(value);
        },
      ),
      request<MatterInput[]>("/matters", { signal: controller.signal }).then(
        (value) => {
          if (current) setMatters(value);
        },
      ),
      request<Run[]>("/runs?include_archived=true", {
        signal: controller.signal,
      }).then((value) => {
        if (current) setRuns(value);
      }),
    ]).then((results) => {
      if (!current) return;
      setBootstrapError(
        results.some((result) => result.status === "rejected")
          ? "We couldn’t load some information. Please try again."
          : "",
      );
      setLoading(false);
    });
    return () => {
      current = false;
      controller.abort();
    };
  }, [bootstrapAttempt]);
  useEffect(() => {
    const onHash = () => {
      setRunId(selectedId());
      setFocusedEscalationId(selectedEscalationId());
      setNewRun(newRunStep());
      setOverview(window.location.hash === "#overview");
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  useEffect(() => {
    setFailedRunId(null);
    if (!runId || !session) {
      setDetail(null);
      return;
    }
    let current = true;
    const controller = new AbortController();
    request<RunDetail>(`/runs/${encodeURIComponent(runId)}`, {
      signal: controller.signal,
    })
      .then((value) => {
        if (current)
          setDetail((previous) =>
            previous?.id === value.id && isOlderSnapshot(value, previous)
              ? previous
              : value,
          );
      })
      .catch((e: Error) => {
        if (!current) return;
        if (e instanceof ApiError && e.status === 404) {
          window.location.hash = "";
          setRunId(null);
          setFocusedEscalationId(null);
          setDetail(null);
          setError(e.message);
        } else {
          setFailedRunId(runId);
        }
      });
    return () => {
      current = false;
      controller.abort();
    };
  }, [runId, session, detailAttempt]);
  const selectedDetail = detail?.id === runId ? detail : null;
  const hasActiveRuns =
    runs.some((run) => activeStatuses.includes(run.status)) ||
    Boolean(selectedDetail && activeStatuses.includes(selectedDetail.status));
  useEffect(() => {
    if (!session || !hasActiveRuns) return;
    let current = true;
    let timer: number | undefined;
    const controller = new AbortController();
    const poll = async () => {
      try {
        const nextRuns = await request<Run[]>("/runs?include_archived=true", {
          signal: controller.signal,
        });
        if (!current) return;
        setRuns((previous) =>
          nextRuns.map((next) => {
            const existing = previous.find((run) => run.id === next.id);
            return existing && isOlderSnapshot(next, existing)
              ? existing
              : next;
          }),
        );
        if (runId) {
          const nextDetail = await request<RunDetail>(
            `/runs/${encodeURIComponent(runId)}`,
            { signal: controller.signal },
          );
          if (current)
            setDetail((previous) =>
              previous?.id === nextDetail.id &&
              isOlderSnapshot(nextDetail, previous)
                ? previous
                : nextDetail,
            );
        }
      } catch (failure) {
        if (current) setError((failure as Error).message);
      } finally {
        // Schedule only after completion; slow requests cannot overlap.
        if (current) timer = window.setTimeout(() => void poll(), 2500);
      }
    };
    timer = window.setTimeout(() => void poll(), 2500);
    return () => {
      current = false;
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [hasActiveRuns, runId, session]);
  const actors = config?.actors ?? [
    { id: "counsel-demo", name: "Commercial Counsel", role: "CC" },
    { id: "gc-demo", name: "General Counsel", role: "GC" },
  ];
  const actor: Actor =
    actors.find((item) => item.id === session?.actorId) ?? actors[0];
  useEffect(() => {
    if (
      config &&
      ((newRun && actor.role !== "CC") || (overview && actor.role !== "GC"))
    ) {
      setNewRun(null);
      setOverview(false);
      window.location.hash = "";
    }
  }, [config, newRun, overview, actor.role]);
  const resetDraft = useCallback(() => {
    activeDraft.current = null;
    setDraft(null);
    setMarkup(null);
    setSupportingFiles([]);
  }, []);
  const closeNewRun = useCallback(() => {
    resetDraft();
    setNewRun(null);
    window.location.hash = "";
  }, [resetDraft]);
  const archiveRun = async (run: Run) => {
    setError("");
    try {
      const next = await send<RunDetail>(
        `/runs/${encodeURIComponent(run.id)}/${run.archived ? "restore" : "archive"}`,
        {
          expected_version: run.version,
          actor_id: actor.id,
        },
      );
      setRuns((previous) =>
        previous.map((item) => (item.id === next.id ? next : item)),
      );
    } catch (e) {
      setError((e as Error).message);
      throw e;
    }
  };
  const openRun = (id: string, submissionId?: string) => {
    setFocusedEscalationId(submissionId ?? null);
    setOverview(false);
    setNewRun(null);
    resetDraft();
    if (id !== runId) setDetail(null);
    window.location.hash = `runs/${encodeURIComponent(id)}${submissionId ? `/escalations/${encodeURIComponent(submissionId)}` : ""}`;
    setRunId(id);
    setError("");
  };
  const openOverview = () => {
    setOverview(true);
    setNewRun(null);
    window.location.hash = "overview";
  };
  const startNewRun = () => {
    resetDraft();
    setOverview(false);
    window.location.hash = "new";
    setNewRun("setup");
  };
  const openUploadDocuments = (next: NewRunDraft, useDemo: boolean) => {
    const previous = activeDraft.current;
    const sameMatter = previous?.matter.matter_id === next.matter.matter_id;
    if (!sameMatter) setSupportingFiles([]);
    setMarkup((previousMarkup) => {
      if (useDemo) return "demo";
      return sameMatter && previousMarkup !== "demo" ? previousMarkup : null;
    });
    const selected =
      sameMatter &&
      previous.title === next.title &&
      previous.titleEdited === next.titleEdited
        ? previous
        : next;
    activeDraft.current = selected;
    setDraft(selected);
    window.location.hash = "new/documents";
    setNewRun("documents");
  };
  const startReview = async (selected: NewRunDraft) => {
    if (startingReview.current || !markup) return;
    startingReview.current = true;
    setReviewStarting(true);
    const initiatingSession = sessionToken.current;
    try {
      const fields = {
        title: selected.title,
        matter_id: selected.matter.matter_id,
        actor_id: actor.id,
      };
      let created: RunDetail;
      if (markup !== "demo" || supportingFiles.length) {
        const form = new FormData();
        for (const [key, value] of Object.entries(fields)) form.set(key, value);
        if (markup !== "demo") form.set("markup", markup);
        for (const file of supportingFiles) form.append("files", file);
        const path = markup === "demo"
          ? "/runs/with-supporting-documents"
          : "/runs/with-documents";
        created = await request<RunDetail>(path, {
          method: "POST",
          headers: { "X-Verity-Upload": "1" },
          body: form,
        });
      } else {
        created = await send<RunDetail>("/runs", fields);
      }
      if (sessionToken.current !== initiatingSession) return;
      setRuns((previous) => [
        created,
        ...previous.filter((run) => run.id !== created.id),
      ]);
      if (
        activeDraft.current !== selected ||
        window.location.hash !== "#new/documents"
      ) {
        return;
      }
      openRun(created.id);
      setDetail(created);
    } finally {
      startingReview.current = false;
      setReviewStarting(false);
    }
  };
  const home = () => {
    setOverview(false);
    setNewRun(null);
    resetDraft();
    window.location.hash = "";
    setRunId(null);
    setFocusedEscalationId(null);
    setDetail(null);
    setError("");
    void refresh().catch((e: Error) => setError(e.message));
  };
  const signIn = (account: Session) => {
    sessionToken.current = {};
    localStorage.setItem(sessionKey, JSON.stringify(account));
    setSession(account);
  };
  const signOut = () => {
    sessionToken.current = null;
    window.location.hash = "";
    setRunId(null);
    setFocusedEscalationId(null);
    setOverview(false);
    localStorage.removeItem(sessionKey);
    setSession(null);
    setNewRun(null);
    resetDraft();
    setDetail(null);
    setError("");
  };
  const updateDetail = useCallback((next: RunDetail) => {
    setDetail((current) =>
      current?.id === next.id && !isOlderSnapshot(next, current)
        ? next
        : current,
    );
    setRuns((previous) =>
      previous.map((run) =>
        run.id === next.id && !isOlderSnapshot(next, run) ? next : run,
      ),
    );
  }, []);

  if (!session)
    return (
      <Login
        signIn={signIn}
        error={bootstrapError || error}
        retry={
          bootstrapError
            ? () => setBootstrapAttempt((value) => value + 1)
            : undefined
        }
        loading={loading}
      />
    );
  return (
    <div className="app">
      <header className="topbar app-header">
        <div className="header-navigation">
          <button className="brand" onClick={home} aria-label="Verity home">
            <img className="verity-icon" src="/favicon.svg" alt="" />
            <span className="brand-copy">
              <span className="brand-name">Verity</span>
              <span className="brand-tagline">
                Intelligent contract review and negotiation support.
              </span>
            </span>
          </button>
        </div>
        <div className="identity">
          <div className="avatar">{actor.role === "GC" ? "AM" : "JD"}</div>
          <div className="identity-text">
            <strong>{session.email ? session.name : actor.name}</strong>
            {session.email && <span title={actor.name}>{session.email}</span>}
          </div>
          <button className="button sign-out" onClick={signOut}>
            Sign out
          </button>
        </div>
      </header>
      <main className="content">
        {bootstrapError && (
          <div className="form-field">
            <ErrorBanner message={bootstrapError} />
            <div className="button-row">
              <button
                className="button secondary"
                disabled={loading}
                onClick={() => setBootstrapAttempt((value) => value + 1)}
              >
                Try again
              </button>
            </div>
          </div>
        )}
        {error && <ErrorBanner message={error} close={() => setError("")} />}
        {overview && actor.role === "GC" ? (
          <Overview actorId={actor.id} back={home} />
        ) : newRun === "documents" && draft && actor.role === "CC" ? (
          <UploadDocumentsPage
            matter={draft.matter}
            markup={markup}
            setMarkup={setMarkup}
            files={supportingFiles}
            setFiles={setSupportingFiles}
            busy={reviewStarting}
            back={() => {
              window.location.hash = "new";
              setNewRun("setup");
            }}
            start={() => startReview(draft)}
          />
        ) : runId ? (
          selectedDetail ? (
            <MatterReview
              key={runId}
              run={selectedDetail}
              focusedEscalationId={focusedEscalationId}
              actor={actor}
              actors={actors}
              update={updateDetail}
              back={home}
              config={config}
            />
          ) : failedRunId === runId ? (
            <div className="form-field">
              <ErrorBanner message="We couldn’t open this matter." />
              <div className="button-row">
                <button
                  className="button primary"
                  onClick={() => setDetailAttempt((attempt) => attempt + 1)}
                >
                  Try again
                </button>
                <button className="button secondary" onClick={home}>
                  All matters
                </button>
              </div>
            </div>
          ) : (
            <Loading>Opening matter…</Loading>
          )
        ) : actor.role !== "CC" ? (
          <ReviewerWorklist
            actorId={actor.id}
            open={openRun}
            showOverview={actor.role === "GC" ? openOverview : undefined}
          />
        ) : (
          <RunList
            runs={runs}
            loading={loading}
            open={openRun}
            create={startNewRun}
            archive={archiveRun}
          />
        )}
        {newRun && (newRun === "setup" || !draft) && actor.role === "CC" && (
          <NewRunDialog
            matters={matters}
            draft={draft}
            close={closeNewRun}
            next={openUploadDocuments}
          />
        )}
      </main>
    </div>
  );
}

function Login({
  signIn,
  error,
  retry,
  loading,
}: {
  signIn: (account: Session) => void;
  error: string;
  retry?: () => void;
  loading: boolean;
}) {
  const [account, setAccount] = useState(defaultAccount);
  const isGeneralCounsel = account.actorId === generalCounselAccount.actorId;
  return (
    <main className="login-page">
      <div className="login-card">
        <div className="brand">
          <div className="brand-title">
            <img className="verity-icon" src="/favicon.svg" alt="" />
            <h1 className="brand-name">Verity</h1>
          </div>
          <span className="brand-tagline">
            Intelligent contract review and negotiation support.
          </span>
        </div>
        {error && <ErrorBanner message={error} />}
        {retry && (
          <button
            className="button secondary"
            disabled={loading}
            onClick={retry}
          >
            Try again
          </button>
        )}
        <div className="login-account">
          <div className="avatar">{isGeneralCounsel ? "AM" : "JD"}</div>
          <div>
            <strong>{account.name}</strong>
            <p>{account.email}</p>
            <small>
              {isGeneralCounsel ? "General Counsel" : "Commercial Counsel"}
            </small>
          </div>
        </div>
        <button
          className="button primary login-submit"
          onClick={() => signIn(account)}
        >
          Sign in
        </button>
        <button
          className="button text login-profile-switch"
          onClick={() =>
            setAccount(
              isGeneralCounsel ? defaultAccount : generalCounselAccount,
            )
          }
        >
          Switch to{" "}
          {isGeneralCounsel
            ? "Jane Doe, Commercial Counsel"
            : "Alex Morgan, General Counsel"}
        </button>
      </div>
    </main>
  );
}
