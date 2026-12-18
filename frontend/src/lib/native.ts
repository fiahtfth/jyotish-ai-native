// The Android app is a Capacitor shell around this site. Its WebView cannot
// save blob downloads, so files go through the native share sheet instead.
type CapacitorBridge = {
  isNativePlatform?: () => boolean;
  nativePromise?: (plugin: string, method: string, options: Record<string, unknown>) => Promise<Record<string, unknown>>;
};

function bridge(): CapacitorBridge | undefined {
  return typeof window === "undefined" ? undefined : (window as unknown as { Capacitor?: CapacitorBridge }).Capacitor;
}

export function isNativeShell(): boolean {
  return !!bridge()?.isNativePlatform?.();
}

function toBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] ?? "");
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

export async function saveFile(blob: Blob, filename: string): Promise<void> {
  const cap = bridge();
  if (isNativeShell() && cap?.nativePromise) {
    const { uri } = await cap.nativePromise("Filesystem", "writeFile",
      { path: filename, data: await toBase64(blob), directory: "CACHE" });
    await cap.nativePromise("Share", "share", { title: filename, files: [uri] });
    return;
  }
  const href = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = href; a.download = filename; a.click();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

export function playAvailable() {
  const cap = bridge() as (CapacitorBridge & { isPluginAvailable?: (name: string) => boolean }) | undefined;
  return !!(cap?.isNativePlatform?.() && cap.nativePromise && cap.isPluginAvailable?.("PlayCredits"));
}

export async function playCall<T>(method: "products" | "buy" | "restore", data: Record<string, unknown>): Promise<T> {
  const cap = bridge();
  if (!playAvailable() || !cap?.nativePromise) throw new Error("Google Play unavailable.");
  return await cap.nativePromise("PlayCredits", method, data) as T;
}
