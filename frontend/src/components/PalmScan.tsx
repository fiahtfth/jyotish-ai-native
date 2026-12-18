"use client";
import { useEffect, useRef, useState, type Ref } from "react";
import { apiExtra, errMsg } from "@/lib/api";
import type { PalmCompatResult, PalmResult, ProfileItem } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

const views = ["full", "centre", "edge"] as const;
type View = typeof views[number];
type Photo = { image: Blob; url: string };
type Photos = Partial<Record<View, Photo>>;

// Resize gallery selections one at a time before uploading, including on low-memory phones.
async function prepare(file: File): Promise<Blob> {
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const scale = Math.min(1, 1600 / Math.max(img.naturalWidth, img.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
    const ctx = canvas.getContext("2d");
    if (!ctx) throw Error();
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const jpeg = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, "image/jpeg", 0.93));
    if (!jpeg) throw Error();
    return jpeg;
  } finally {
    URL.revokeObjectURL(url);
  }
}

function ViewGuide({ view, left }: { view: View; left: boolean }) {
  const [x, y, w, h] = view === "centre" ? [14, 30, 35, 27]
    : view === "edge" ? [40, 27, 13, 16] : [4, 3, 50, 57];
  return <svg aria-hidden="true" width="54" height="58" viewBox="0 0 58 64" fill="none"
    stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round">
    <g transform={left ? "translate(58 0) scale(-1 1)" : undefined}>
      <path d="M22 57Q22 53 17 48L7 33Q6 29 10 29Q13 29 19 37L16 13Q16 8 21 10L26 28L25 8Q26 3 31 7L33 27L35 11Q37 7 41 11L40 30L45 20Q49 17 50 22L47 35Q48 45 41 53L41 57" />
      <path d="M20 35Q29 39 28 51M23 36L40 43M28 34Q37 36 46 32" opacity=".7"/>
      <rect x={x} y={y} width={w} height={h} rx="4" fill="currentColor" fillOpacity=".12" strokeDasharray="3 3"/>
    </g>
  </svg>;
}

function PalmIcon({ size }: { size: number }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
      <path d="M7 13V5a1.5 1.5 0 0 1 3 0v5-7a1.5 1.5 0 0 1 3 0v7-6a1.5 1.5 0 0 1 3 0v7-4a1.5 1.5 0 0 1 3 0v8a7 7 0 0 1-13 4l-3-6a1.6 1.6 0 0 1 3-1l2 3m1 2q1-4 6-4"/>
    </svg>
  );
}

export default function PalmScan({ profileId, profiles, disabled, price, compatibilityPrice, version, triggerRef, onDone, onCompatDone, onError }: {
  profileId: number;
  profiles?: ProfileItem[];
  disabled?: boolean;
  price?: number;
  compatibilityPrice?: number;
  version?: number;
  triggerRef?: Ref<HTMLButtonElement>;
  onDone: (result: PalmResult) => void;
  onCompatDone?: (result: PalmCompatResult) => void;
  onError: (message: string) => void;
}) {
  const { t, lang } = useI18n();
  const dialog = useRef<HTMLDialogElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const captureInput = useRef<HTMLInputElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const request = useRef(0);
  const previews = useRef<Photos>({});
  const stream = useRef<MediaStream | null>(null);
  const [mode, setMode] = useState<"scan" | "compat">("scan");
  const [camera, setCamera] = useState<"off" | "starting" | "live">("off");
  const [cameraIssue, setCameraIssue] = useState<"permission" | "missing" | "busy" | "unsupported" | "other" | null>(null);
  const [photos, setPhotos] = useState<Photos>({});
  const [view, setView] = useState<View>("full");
  const [preparing, setPreparing] = useState(false);
  const photo = photos[view];
  const nextView = views.find(v => !photos[v]);
  const labels = { full: t("palmFull"), centre: t("palmCentre"), edge: t("palmEdge") };
  const hints = { full: t("palmFullHint"), centre: t("palmCentreHint"), edge: t("palmEdgeHint") };
  const targets = photo ? [view] : views.slice(views.indexOf(view)).filter(v => !photos[v]);
  const [hand, setHand] = useState<"right" | "left">("right");
  const [focus, setFocus] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (error) dialog.current?.querySelector('[role="alert"]')?.scrollIntoView({ block: "center" });
  }, [error]);

  const [compatA, setCompatA] = useState<number>(profileId);
  const [compatB, setCompatB] = useState<number>(0);

  function stopCamera() {
    request.current++;
    stream.current?.getTracks().forEach(track => track.stop());
    stream.current = null;
    setCamera("off");
  }

  // the stream must never outlive the dialog
  useEffect(() => () => {
    request.current++;
    stream.current?.getTracks().forEach(track => track.stop());
    Object.values(previews.current).forEach(p => URL.revokeObjectURL(p.url));
  }, []);

  // the video element only exists once camera === "live", so the stream is
  // attached here after it mounts — attaching in startCamera races the render
  // and leaves the viewfinder black
  useEffect(() => {
    if (camera === "live" && video.current && stream.current) {
      if (dialog.current) dialog.current.scrollTop = 0;
      video.current.srcObject = stream.current;
      video.current.play().catch(() => {});
    }
  }, [camera]);

  async function startCamera() {
    if (!navigator.mediaDevices?.getUserMedia) { setCameraIssue("unsupported"); return; }
    setError("");
    const attempt = ++request.current;
    setCameraIssue(null);
    setCamera("starting");
    try {
      const media = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment", width: { ideal: 1920 }, height: { ideal: 1080 } },
        audio: false,
      });
      if (attempt !== request.current || !dialog.current?.open) {
        media.getTracks().forEach(track => track.stop());
        return;
      }
      stream.current = media;
      setCamera("live");
    } catch (err) {
      if (attempt !== request.current) return;
      const name = err instanceof DOMException ? err.name : "";
      setCamera("off");
      setCameraIssue(name === "NotAllowedError" || name === "SecurityError" ? "permission"
        : name === "NotFoundError" || name === "OverconstrainedError" ? "missing"
        : name === "NotReadableError" || name === "AbortError" ? "busy" : "other");
    }
  }

  function updatePhotos(next: Photos) {
    for (const v of views) {
      const old = previews.current[v];
      if (old && old !== next[v]) URL.revokeObjectURL(old.url);
    }
    previews.current = next;
    setPhotos(next);
  }

  function selectView(v: View) {
    stopCamera();
    setCameraIssue(null);
    setError("");
    setView(v);
  }

  async function pick(files: File[]) {
    if (!files.length || preparing || busy) return;
    if (files.length > targets.length) {
      setError(t("palmTooMany", { count: String(targets.length) }));
      return;
    }
    if (files.some(file => !/^image\/(jpeg|png|webp)$/.test(file.type))) {
      setError(t("palmBadType"));
      return;
    }
    stopCamera();
    const attempt = request.current;
    setPreparing(true);
    setError("");
    setCameraIssue(null);
    try {
      const ready: Blob[] = [];
      for (const file of files) {
        ready.push(await prepare(file));
        if (attempt !== request.current || !dialog.current?.open) return;
      }
      const next = { ...photos };
      ready.forEach((image, i) => { next[targets[i]] = { image, url: URL.createObjectURL(image) }; });
      updatePhotos(next);
    } catch {
      if (attempt === request.current) setError(t("palmPhotoError"));
    } finally {
      if (attempt === request.current) setPreparing(false);
    }
  }

  function capture() {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    // Keep the whole visible frame so the wrist and outer edge are never clipped.
    const scale = Math.min(1, 1600 / Math.max(v.videoWidth, v.videoHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(v.videoWidth * scale);
    canvas.height = Math.round(v.videoHeight * scale);
    const ctx = canvas.getContext("2d");
    if (!ctx) { setError(t("palmPhotoError")); return; }
    ctx.drawImage(v, 0, 0, canvas.width, canvas.height);
    const attempt = request.current;
    canvas.toBlob(blob => {
      if (attempt !== request.current || !dialog.current?.open) return;
      if (!blob) { setError(t("palmPhotoError")); return; }
      stopCamera();
      setError("");
      updatePhotos({ ...photos, [view]: { image: blob, url: URL.createObjectURL(blob) } });
    }, "image/jpeg", 0.92);
  }

  function reset() {
    stopCamera();
    updatePhotos({});
    setPreparing(false);
    setView("full");
    setCameraIssue(null);
    setFocus("");
    setError("");
  }

  async function submit() {
    if (!photos.full || busy || preparing) return;
    const images = views.flatMap(v => {
      const item = photos[v];
      return item ? [{ view: v, image: item.image }] : [];
    });
    setBusy(true); setError("");
    try {
      const result = await apiExtra.palmistry(images, profileId, hand, focus.trim(), version);
      dialog.current?.close();
      reset();
      onDone(result);
    } catch (e) {
      const message = errMsg(e);
      // quota and consent failures close the dialog so the notice is visible in chat
      if (/credits|consent|privacy|midnight/i.test(message)) {
        dialog.current?.close();
        reset();
        onError(message);
      } else {
        setError(message);
      }
    } finally { setBusy(false); }
  }

  async function submitCompat() {
    if (busy || !compatA || !compatB || compatA === compatB) return;
    setBusy(true); setError("");
    try {
      const result = await apiExtra.palmCompatibility(compatA, compatB, version);
      dialog.current?.close();
      reset();
      onCompatDone?.(result);
    } catch (e) {
      const message = errMsg(e);
      if (/credits|consent|privacy|midnight/i.test(message)) {
        dialog.current?.close();
        reset();
        onError(message);
      } else {
        setError(message);
      }
    } finally { setBusy(false); }
  }

  const permitted = (profiles ?? []).filter(p => p.relation === "self" || p.permission_confirmed);
  const scanned = permitted.filter(p => p.has_palm && p.palm_enabled !== false);
  const profile = permitted.find(p => p.id === profileId);
  const firstScan = !(profile?.palm_scan_used ?? profile?.has_palm);
  const cameraMessages = {
    permission: t("cameraPermission"),
    missing: t("cameraMissing"),
    busy: t("cameraBusy"),
    unsupported: t("cameraUnsupported"),
    other: t("palmNoCamera"),
  };
  const profileLabel = (p: ProfileItem) =>
    (p.display_name.trim() || (p.relation === "self" ? t("selfLabel") : p.relation)) + (p.palm_enabled === false ? " · " + t("palmPaused") : p.has_palm ? "" : " · " + t("palmNeedScan"));
  const compatReady = compatA && compatB && compatA !== compatB
    && scanned.some(p => p.id === compatA) && scanned.some(p => p.id === compatB);

  const choice = "min-h-11 flex-1 rounded-xl border px-3 py-2.5 text-sm ";

  return (<>
    <button ref={triggerRef} aria-label={t("palmScan")} title={t("palmScan")} disabled={disabled}
      onClick={() => {
        setMode("scan");
        dialog.current?.showModal();
      }}
      className="composer-tool">
      <PalmIcon size={22} />
    </button>
    <dialog ref={dialog} aria-label={t("palmScan")} onClose={reset} onCancel={e => { if (busy) e.preventDefault(); }}
      onClick={e => {
        if (!busy && e.target === e.currentTarget) dialog.current?.close();
      }} className="consultation-dialog">
      <div className="dialog-heading">
        <h2 className="font-serif-astro">{t("palmScan")}</h2>
        <button type="button" className="dialog-close disabled:opacity-50" aria-label={t("dismiss")} disabled={busy}
          onClick={() => dialog.current?.close()}>×</button>
      </div>
      <div className="p-4">
        {permitted.length > 1 && (
          <div className="flex gap-2 pb-3 text-sm" role="group" aria-label={t("palmScan")}>
            <button disabled={busy || preparing} aria-pressed={mode === "scan"} onClick={() => setMode("scan")}
              className={"flex-1 rounded-lg border px-2 py-1.5 " + (mode === "scan" ? "border-accent bg-accentsoft text-accent" : "border-bord text-muted")}>
              {t("palmScanTab")}</button>
            <button disabled={busy || preparing} aria-pressed={mode === "compat"} onClick={() => { stopCamera(); setMode("compat"); }}
              className={"flex-1 rounded-lg border px-2 py-1.5 " + (mode === "compat" ? "border-accent bg-accentsoft text-accent" : "border-bord text-muted")}>
              {t("palmCompatTab")}</button>
          </div>
        )}
        {mode === "compat" ? (
          <div>
            <p className="text-sm text-muted pb-3">{t("palmCompatGuide")}</p>
            {([["a", compatA, setCompatA, t("palmFirstPerson")], ["b", compatB, setCompatB, t("palmSecondPerson")]] as const)
              .map(([key, value, setter, label]) => (
                <div key={key} className="pb-2">
                  <div className="pb-1 text-sm text-muted">{label}</div>
                  <div className="flex flex-wrap gap-1.5">
                    {permitted.map(p => (
                      <button key={p.id} aria-pressed={value === p.id} disabled={busy}
                        onClick={() => setter(value === p.id ? 0 : p.id)}
                        className={"rounded-lg border px-2.5 py-1.5 text-sm disabled:opacity-50 "
                          + (value === p.id ? "border-accent bg-accentsoft text-accent" : "border-bord")
                          + (p.has_palm ? "" : " opacity-60")}>
                        {profileLabel(p)}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            {compatA > 0 && compatA === compatB && <p className="pb-1 text-sm text-red-500">{t("palmTwoPeople")}</p>}
            {error && <p role="alert" className="pt-1 text-sm text-red-500">{error}</p>}
            {price != null && <p className="text-sm text-muted">{t("readingCost", { count: String(compatibilityPrice ?? price) })}</p>}
            <button onClick={submitCompat} disabled={!compatReady || busy}
              className="mt-2 w-full rounded-xl bg-accent px-4 py-3 font-medium text-white disabled:opacity-50">
              {busy ? t("palmCompatReading") : t("palmCompatRead")}
            </button>
          </div>
        ) : <>
        <div hidden={camera === "live"}>
          <p className="pb-3 text-sm text-muted">{t("palmGuide")}</p>
          <div className="grid grid-cols-3 gap-2" role="group" aria-label={t("palmScan")}>
            {views.map(v => (
              <button key={v} aria-pressed={view === v} disabled={busy || preparing}
                onClick={() => selectView(v)}
                className={"flex min-w-0 flex-col items-center rounded-2xl border p-1.5 " +
                  (view === v ? "border-accent bg-accentsoft text-accent" : "border-bord text-muted")}>
                {photos[v] ? <img src={photos[v].url} alt="" className="h-[58px] w-full rounded-xl object-contain" />
                  : <ViewGuide view={v} left={hand === "left"} />}
                <span className="mt-1 text-sm font-medium leading-tight">{labels[v]}</span>
                <span className="mt-0.5 text-xs">{photos[v] ? "✓ " + t("palmAdded")
                  : v === "full" ? t("palmRequired") : t("palmOptional")}</span>
              </button>
            ))}
          </div>
        </div>
        <p aria-live="polite" className="mt-3 text-sm">{preparing ? t("palmPreparing") : hints[view]}</p>
        <details hidden={camera === "live"} className="mb-2 text-sm">
          <summary className="cursor-pointer py-2 font-medium text-accent">{t("palmHow")}</summary>
          <p className="pb-2 text-muted">{t("palmLight")}</p>
          <p className="pb-2 text-muted">{t("palmUploadHint")}</p>
        </details>

        {camera === "live" ? (
          <>
            <div className="mt-3 overflow-hidden rounded-2xl bg-black">
              <video ref={video} playsInline muted className="max-h-[42dvh] w-full object-contain" />
            </div>
            <div className="mt-2 grid grid-cols-3 items-center">
              <button className="min-h-11 text-sm text-accent" onClick={() => selectView(view)}>{t("back")}</button>
              <button onClick={capture} aria-label={t("palmCapture")}
                className="size-14 justify-self-center rounded-full border-4 border-accent bg-accentsoft p-1">
                <span className="block size-full rounded-full bg-accent" />
              </button>
              <span className="justify-self-center text-accent"><ViewGuide view={view} left={hand === "left"} /></span>
            </div>
          </>
        ) : <>
          {photo && <img src={photo.url} alt={t("palmPreview")}
            className="mb-2 max-h-44 w-full rounded-2xl bg-bgsoft object-contain" />}
          <div className="flex w-full gap-2">
            {cameraIssue !== "unsupported" && (
              <button onClick={startCamera} disabled={busy || preparing || camera === "starting"}
                className="min-h-11 min-w-0 flex-1 rounded-xl bg-accentsoft px-2 py-2 text-sm font-medium text-accent disabled:opacity-50">
                {camera === "starting" ? "…" : photo ? t("palmRetakeCamera") : t("palmUseCamera")}
              </button>
            )}
            <button onClick={() => fileInput.current?.click()} disabled={busy || preparing}
              className="min-h-11 min-w-0 flex-1 rounded-xl border border-bord bg-card px-2 py-2 text-sm font-medium text-accent hover:border-accent">
              {photo ? t("palmRetakeFile") : t("palmTakePhoto")}
            </button>
          </div>
          {photo && <div className="mt-1 flex flex-wrap items-center justify-between gap-x-2 text-sm">
            <button disabled={busy || preparing} className="min-h-11 text-muted underline"
              onClick={() => { const next = { ...photos }; delete next[view]; updatePhotos(next); selectView(view); }}>
              {t("palmRemovePhoto")}
            </button>
            {nextView && <button disabled={busy || preparing} className="min-h-11 font-medium text-accent"
              onClick={() => selectView(nextView)}>+ {nextView === "full" ? t("palmFull") : t("palmNext")}</button>}
          </div>}
          {cameraIssue && <>
            <p role="status" className="mt-2 text-sm text-muted">{cameraMessages[cameraIssue]}</p>
            <button disabled={busy || preparing} onClick={() => captureInput.current?.click()}
              className="min-h-11 text-sm text-accent underline">{t("cameraDevice")}</button>
          </>}
        </>}
        <input ref={fileInput} type="file" accept="image/jpeg,image/png,image/webp" multiple={targets.length > 1}
          className="hidden" onChange={e => { void pick(Array.from(e.target.files ?? [])); e.target.value = ""; }} />
        <input ref={captureInput} type="file" accept="image/jpeg,image/png,image/webp" capture="environment"
          className="hidden" onChange={e => { void pick(Array.from(e.target.files ?? [])); e.target.value = ""; }} />
        {error && <p role="alert" className="pt-2 text-sm text-red-500">{error}</p>}
        <div hidden={camera === "live"}>
          <div className="mt-3">
            <div className="pb-1.5 text-sm text-muted">{t("palmWhichHand")}</div>
            <div className="flex gap-2">
              <button aria-pressed={hand === "right"} disabled={busy} onClick={() => setHand("right")}
                className={choice + (hand === "right" ? "border-accent bg-accentsoft text-accent" : "border-bord")}>
                {lang === "hi" ? "दायाँ" : "Right"}</button>
              <button aria-pressed={hand === "left"} disabled={busy} onClick={() => setHand("left")}
                className={choice + (hand === "left" ? "border-accent bg-accentsoft text-accent" : "border-bord")}>
                {lang === "hi" ? "बायाँ" : "Left"}</button>
            </div>
            <p className="pt-1.5 text-xs text-muted">{t("palmHandNote")}</p>
          </div>
          <label className="mt-3 block text-sm text-muted">
            {t("palmFocusPh")}
            <input value={focus} onChange={e => setFocus(e.target.value)} maxLength={500} disabled={busy}
              className="mt-1 min-h-11 w-full rounded-xl border border-bord bg-transparent px-3 py-2.5 text-base text-fg" />
          </label>
          <p className="pt-3 text-sm text-muted">{firstScan ? t("palmFirstFree") : price != null ? t("readingCost", { count: String(price) }) : ""}</p>
          <p className="pt-2 text-xs text-muted">{t("palmPhotoNote")}</p>
          <button onClick={submit} disabled={!photos.full || busy || preparing || camera !== "off"}
            className="mt-3 w-full rounded-xl bg-accent px-4 py-3 font-medium text-white disabled:opacity-50">
            {busy ? t("palmReading") : profile?.has_palm ? t("palmReplace") : t("palmRead")}
          </button>
        </div>
        </>}
      </div>
    </dialog>
  </>);
}
