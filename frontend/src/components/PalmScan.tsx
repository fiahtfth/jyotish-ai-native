"use client";
import { useEffect, useRef, useState } from "react";
import { apiExtra, errMsg } from "@/lib/api";
import type { PalmCompatResult, PalmResult, ProfileItem } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

// Palm photo capture for a palmistry reading. "Camera" mode shows a live
// viewfinder with a hand-placement guide and crops the capture to it; the
// file picker stays as fallback and for devices without camera access.
const GUIDE_RATIO = 0.78; // width/height of the palm guide frame

export default function PalmScan({ profileId, profiles, disabled, openRequest, price, onDone, onCompatDone, onError }: {
  profileId: number;
  profiles?: ProfileItem[];
  disabled?: boolean;
  openRequest?: number;
  price?: number;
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
  const lastOpen = useRef(0);
  const previewUrl = useRef("");
  const stream = useRef<MediaStream | null>(null);
  const [mode, setMode] = useState<"scan" | "compat">("scan");
  const [camera, setCamera] = useState<"off" | "starting" | "live">("off");
  const [cameraIssue, setCameraIssue] = useState<"permission" | "missing" | "busy" | "unsupported" | "other" | null>(null);
  const [photo, setPhoto] = useState<Blob | null>(null);
  const [preview, setPreview] = useState("");
  const [hand, setHand] = useState<"right" | "left">("right");
  const [focus, setFocus] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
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
    if (previewUrl.current) URL.revokeObjectURL(previewUrl.current);
  }, []);

  useEffect(() => {
    if (!openRequest || openRequest === lastOpen.current) return;
    lastOpen.current = openRequest;
    if (!disabled && !dialog.current?.open) dialog.current?.showModal();
  }, [openRequest, disabled]);

  // the video element only exists once camera === "live", so the stream is
  // attached here after it mounts — attaching in startCamera races the render
  // and leaves the viewfinder black
  useEffect(() => {
    if (camera === "live" && video.current && stream.current) {
      video.current.srcObject = stream.current;
      video.current.play().catch(() => {});
    }
  }, [camera]);

  async function startCamera() {
    if (!navigator.mediaDevices?.getUserMedia) { setCameraIssue("unsupported"); return; }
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

  function displayPhoto(file: Blob | null) {
    if (previewUrl.current) URL.revokeObjectURL(previewUrl.current);
    previewUrl.current = file ? URL.createObjectURL(file) : "";
    setPreview(previewUrl.current);
    setPhoto(file);
  }

  function pick(file: File | null) {
    if (!file) return;
    if (!/^image\/(jpeg|png|webp)$/.test(file.type)) {
      setError(t("palmBadType"));
      return;
    }
    stopCamera();
    setError("");
    setCameraIssue(null);
    displayPhoto(file);
  }

  function capture() {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    // crop the center guide region (same proportions as the overlay frame)
    const vw = v.videoWidth, vh = v.videoHeight;
    let cw = vw * 0.72, ch = cw / GUIDE_RATIO;
    if (ch > vh * 0.9) { ch = vh * 0.9; cw = ch * GUIDE_RATIO; }
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(cw); canvas.height = Math.round(ch);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    // Copy the sensor image directly. The rear viewfinder uses the same orientation.
    ctx.drawImage(v, (vw - cw) / 2, (vh - ch) / 2, cw, ch, 0, 0, canvas.width, canvas.height);
    const attempt = request.current;
    canvas.toBlob(blob => {
      if (!blob || attempt !== request.current || !dialog.current?.open) return;
      stopCamera();
      setError("");
      displayPhoto(blob);
    }, "image/jpeg", 0.92);
  }

  function reset() {
    stopCamera();
    displayPhoto(null);
    setCameraIssue(null);
    setFocus("");
    setError("");
  }

  async function submit() {
    if (!photo || busy) return;
    setBusy(true); setError("");
    try {
      const result = await apiExtra.palmistry(photo, profileId, hand, focus.trim());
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
      const result = await apiExtra.palmCompatibility(compatA, compatB);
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

  const choice = "flex-1 rounded-xl border px-3 py-2.5 text-sm ";
  const frame = "relative w-full overflow-hidden rounded-2xl border border-bord bg-black";
  return (<>
    <button aria-label={t("palmScan")} title={t("palmScan")} disabled={disabled}
      onClick={() => dialog.current?.showModal()}
      className="size-11 shrink-0 rounded-full border border-bord grid place-items-center text-accent disabled:opacity-40">
      <svg aria-hidden="true" viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
        <path d="M7 13V5a1.5 1.5 0 0 1 3 0v5-7a1.5 1.5 0 0 1 3 0v7-6a1.5 1.5 0 0 1 3 0v7-4a1.5 1.5 0 0 1 3 0v8a7 7 0 0 1-13 4l-3-6a1.6 1.6 0 0 1 3-1l2 3m1 2q1-4 6-4"/>
      </svg>
    </button>
    <dialog ref={dialog} aria-label={t("palmScan")} onClose={reset} onCancel={e => { if (busy) e.preventDefault(); }}
      onClick={e => {
        if (!busy && e.target === e.currentTarget) dialog.current?.close();
      }} className="m-auto w-[calc(100%_-_2rem)] max-w-sm max-h-[85dvh] overflow-y-auto rounded-3xl bg-card text-fg shadow-xl backdrop:bg-black/30">
      <div className="p-4">
        <div className="sticky -top-4 z-10 flex items-center justify-between gap-2 bg-card pb-2">
          <h2 className="font-serif-astro text-xl">{t("palmScan")}</h2>
          <button className="size-10 text-xl" aria-label={t("dismiss")} disabled={busy}
            onClick={() => dialog.current?.close()}>×</button>
        </div>
        {permitted.length > 1 && (
          <div className="flex gap-2 pb-3 text-sm" role="group" aria-label={t("palmScan")}>
            <button aria-pressed={mode === "scan"} onClick={() => setMode("scan")}
              className={"flex-1 rounded-lg border px-2 py-1.5 " + (mode === "scan" ? "border-accent bg-accentsoft text-accent" : "border-bord text-muted")}>
              {t("palmScanTab")}</button>
            <button aria-pressed={mode === "compat"} onClick={() => { stopCamera(); setMode("compat"); }}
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
            {price != null && <p className="text-sm text-muted">{t("readingCost", { count: String(price) })}</p>}
            <button onClick={submitCompat} disabled={!compatReady || busy}
              className="mt-2 w-full rounded-xl bg-[#a5551b] px-4 py-3 font-medium text-white disabled:opacity-40 dark:bg-[#e5a45b] dark:text-[#2b1809]">
              {busy ? t("palmCompatReading") : t("palmCompatRead")}
            </button>
          </div>
        ) : <>
        <p className="text-sm text-muted pb-3">{t("palmGuide")}</p>

        {camera === "live" ? (
          <div className={frame}>
            <video ref={video} playsInline muted className="w-full" />
            {/* hand-placement guide: palm-shaped frame the user fits their hand into */}
            <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
              <div className="flex items-center justify-center rounded-[45%] border-2 border-dashed border-white/80 bg-white/5"
                style={{ width: "72%", aspectRatio: String(GUIDE_RATIO) }}>
                <span className="text-6xl opacity-40">✋</span>
              </div>
            </div>
            <button onClick={capture}
              aria-label={t("palmCapture")}
              className="absolute bottom-3 left-1/2 -translate-x-1/2 size-14 rounded-full border-4 border-white bg-white/30" />
          </div>
        ) : preview ? (
          <img src={preview} alt={t("palmPreview")} className="w-full rounded-2xl border border-bord object-cover max-h-64" />
        ) : (
          <div className="flex h-40 w-full flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed border-bord text-muted">
            <span className="text-3xl">✋</span>
            <div className="flex gap-2">
              {cameraIssue !== "unsupported" && (
                <button onClick={startCamera} disabled={busy || camera === "starting"}
                  className="rounded-xl border border-bord px-3 py-2 text-sm text-accent hover:border-accent disabled:opacity-50">
                  {camera === "starting" ? "…" : t("palmUseCamera")}
                </button>
              )}
              <button onClick={() => fileInput.current?.click()} disabled={busy}
                className="rounded-xl border border-bord px-3 py-2 text-sm text-accent hover:border-accent">
                {t("palmTakePhoto")}
              </button>
            </div>
            {cameraIssue && <span role="status" className="px-4 text-center text-xs">{cameraMessages[cameraIssue]}</span>}
          </div>
        )}
        <input ref={fileInput} type="file" accept="image/jpeg,image/png,image/webp"
          className="hidden" onChange={e => { pick(e.target.files?.[0] ?? null); e.target.value = ""; }} />
        {photo && !busy && camera !== "live" && (
          <div className="mt-2 flex gap-4 text-sm">
            {cameraIssue !== "unsupported" && (
              <button onClick={startCamera} disabled={camera === "starting"}
                className="text-accent underline">{t("palmRetakeCamera")}</button>
            )}
            <button onClick={() => fileInput.current?.click()}
              className="text-accent underline">{t("palmRetakeFile")}</button>
          </div>
        )}

        {cameraIssue && <button onClick={() => captureInput.current?.click()} className="mt-2 min-h-11 text-sm text-accent underline">{t("cameraDevice")}</button>}
        <input ref={captureInput} type="file" accept="image/jpeg,image/png,image/webp" capture="environment"
          className="hidden" onChange={e => { pick(e.target.files?.[0] ?? null); e.target.value = ""; }} />
        {preview && cameraIssue && <p role="status" className="mt-2 text-sm">{cameraMessages[cameraIssue]}</p>}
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
        <input value={focus} onChange={e => setFocus(e.target.value)} maxLength={500} disabled={busy}
          placeholder={t("palmFocusPh")} aria-label={t("palmFocusPh")}
          className="mt-3 w-full rounded-xl border border-bord bg-transparent px-3 py-2.5 text-sm outline-none focus:border-accent" />
        {error && <p role="alert" className="pt-2 text-sm text-red-500">{error}</p>}
        <p className="pt-3 text-sm text-muted">{firstScan ? t("palmFirstFree") : price != null ? t("readingCost", { count: String(price) }) : ""}</p>
        <button onClick={submit} disabled={!photo || busy || camera !== "off"}
          className="mt-3 w-full rounded-xl bg-[#a5551b] px-4 py-3 font-medium text-white disabled:opacity-40 dark:bg-[#e5a45b] dark:text-[#2b1809]">
          {busy ? t("palmReading") : profile?.has_palm ? t("palmReplace") : t("palmRead")}
        </button>
        <p className="pt-2 text-xs text-muted">{t("palmPhotoNote")}</p>
        </>}
      </div>
    </dialog>
  </>);
}
