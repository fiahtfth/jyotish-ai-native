"use client";
import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";

// New links keep tokens out of HTTP access logs. Honour previously issued links.
export default function useEmailToken() {
  const legacy = useSearchParams().get("token");
  const [token] = useState(() => {
    const fragment = typeof window === "undefined" ? "" : window.location.hash.slice(1);
    return new URLSearchParams(fragment).get("token") || legacy || "";
  });
  useEffect(() => {
    if (token) window.history.replaceState(window.history.state, "", window.location.pathname);
  }, [token]);
  return token;
}
