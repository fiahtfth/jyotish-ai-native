"use client";
import { useEffect, useRef, useState } from "react";
import { apiExtra, errMsg } from "@/lib/api";
import type { PalmCompatResult, PalmResult, ProfileItem } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

// Palm photo capture for a palmistry reading. "Camera" mode shows a live
// viewfinder with a hand-placement guide and crops the capture to it; the
// file picker stays as fallback and for devices without camera access.
const GUIDE_RATIO = 0.78; // width/height of the palm guide frame

export default function PalmScan({ profileId, profiles, disabled, onDone, onCompatDone, onError }: {
  profileId: number;
  profiles?: ProfileItem[];
  disabled?: boolean;
  onDone: (result: PalmResult) => void;
  onCompatDone?: (result: PalmCompatResult) => void;
  onError: (message: string) => void;
}) {
  const { t, lang } = useI18n();
  const dialog = useRef<HTMLDialogElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const [mode, setMode] = useState<"scan" | "compat">("scan");
  const [camera, setCamera] = useState<"off" | "starting" | "live" | "denied">("off");
  const [photo, setPhoto] = useState<Blob | null>(null);
  const [preview, setPreview] = useState("");
  const [hand, setHand] = useState<"right" | "left">("right");
  const [focus, setFocus] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [compatA, setCompatA] = useState<number>(profileId);
  const [compatB, setCompatB] = useState<number>(0);

  function stopCamera() {
    stream.current?.getTracks().forEach(track => track.stop());
    stream.current = null;
    setCamera("off");
  }

  // the stream must never outlive the dialog
  useEffect(() => () => stopCamera(), []);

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
    if (!navigator.mediaDevices?.getUserMedia) { setCamera("denied"); return; }
    setCamera("starting");
    try {
      const media = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment", width: { ideal: 1920 }, height: { ideal: 1080 } },
        audio: false,
      });
      stream.current = media;
      setCamera("live");
    } catch {
      setCamera("denied");
    }
  }

  function pick(file: File | null) {
    if (!file) return;
    if (!/^image\/(jpeg|png|webp)$/.test(file.type)) {
      setError(t("palmBadType"));
      return;
    }
    setError("");
    setPhoto(file);
    if (preview) URL.revokeObjectURL(preview);
    setPreview(URL.createObjectURL(file));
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
    // the viewfinder is mirrored for the user; unmirror the capture
    ctx.translate(canvas.width, 0);
    ctx.scale(-1, 1);
    ctx.drawImage(v, (vw - cw) / 2, (vh - ch) / 2, cw, ch, 0, 0, canvas.width, canvas.height);
    canvas.toBlob(blob => {
      if (!blob) return;
      stopCamera();
      setError("");
      setPhoto(blob);
      if (preview) URL.revokeObjectURL(preview);
      setPreview(URL.createObjectURL(blob));
    }, "image/jpeg", 0.92);
  }

  function reset() {
    stopCamera();
    setPhoto(null);
    if (preview) URL.revokeObjectURL(preview);
    setPreview("");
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

  const scanned = (profiles ?? []).filter(p => p.has_palm);
  const profileLabel = (p: ProfileItem) =>
    (p.display_name.trim() || (p.relation === "self" ? t("selfLabel") : p.relation)) + (p.has_palm ? "" : " — " + t("palmNeedScan"));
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
    <dialog ref={dialog} aria-label={t("palmScan")} onClick={e => {
      if (e.target === e.currentTarget) { dialog.current?.close(); reset(); }
    }} className="m-auto w-[calc(100%_-_2rem)] max-w-sm rounded-3xl bg-card text-fg shadow-xl backdrop:bg-black/30">
      <div className="p-4">
        <div className="flex items-center justify-between gap-2 pb-2">
          <h2 className="font-serif-astro text-xl">{t("palmScan")}</h2>
          <button className="size-10 text-xl" aria-label={t("dismiss")} disabled={busy}
            onClick={() => { dialog.current?.close(); reset(); }}>×</button>
        </div>
        {(profiles ?? []).length > 1 && (
          <div className="flex gap-2 pb-3 text-sm" role="tablist">
            <button role="tab" aria-selected={mode === "scan"} onClick={() => setMode("scan")}
              className={"flex-1 rounded-lg border px-2 py-1.5 " + (mode === "scan" ? "border-accent bg-accentsoft text-accent" : "border-bord text-muted")}>
              {t("palmScanTab")}</button>
            <button role="tab" aria-selected={mode === "compat"} onClick={() => setMode("compat")}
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
                    {(profiles ?? []).map(p => (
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
            <button onClick={submitCompat} disabled={!compatReady || busy}
              className="mt-2 w-full rounded-xl bg-[#a5551b] px-4 py-3 font-medium text-white disabled:opacity-40 dark:bg-[#e5a45b] dark:text-[#2b1809]">
              {busy ? t("palmCompatReading") : t("palmCompatRead")}
            </button>
          </div>
        ) : <>
        <p className="text-sm text-muted pb-3">{t("palmGuide")}</p>

        {camera === "live" ? (
          <div className={frame}>
            <video ref={video} playsInline muted className="w-full -scale-x-100" />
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
              {camera !== "denied" && (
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
            {camera === "denied" && <span className="px-4 text-center text-xs">{t("palmNoCamera")}</span>}
          </div>
        )}
        <input ref={fileInput} type="file" accept="image/jpeg,image/png,image/webp"
          className="hidden" onChange={e => { pick(e.target.files?.[0] ?? null); e.target.value = ""; }} />
        {photo && !busy && camera !== "live" && (
          <div className="mt-2 flex gap-4 text-sm">
            {camera !== "denied" && (
              <button onClick={() => { setPhoto(null); setPreview(""); startCamera(); }}
                className="text-accent underline">{t("palmRetakeCamera")}</button>
            )}
            <button onClick={() => fileInput.current?.click()}
              className="text-accent underline">{t("palmRetakeFile")}</button>
          </div>
        )}

        <div className="mt-3">
          <div className="pb-1.5 text-sm text-muted">{t("palmWhichHand")}</div>
          <div className="flex gap-2">
            <button aria-pressed={hand === "right"} disabled={busy} onClick={() => setHand("right")}
              className={choice + (hand === "right" ? "border-accent bg-accentsoft text-accent" : "border-bord")}>
              {lang === "hi" ? "दायाँ (प्रधान)" : "Right (dominant)"}</button>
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
        <button onClick={submit} disabled={!photo || busy}
          className="mt-3 w-full rounded-xl bg-[#a5551b] px-4 py-3 font-medium text-white disabled:opacity-40 dark:bg-[#e5a45b] dark:text-[#2b1809]">
          {busy ? t("palmReading") : t("palmRead")}
        </button>
        <p className="pt-2 text-xs text-muted">{t("palmPhotoNote")}</p>
        </>}
      </div>
    </dialog>
  </>);
}
