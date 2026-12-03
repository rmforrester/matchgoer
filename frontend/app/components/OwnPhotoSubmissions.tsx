"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "./AuthProvider";
import api from "@/lib/api";
import { submissionStatus, type PhotoSubmissionsPage } from "@/lib/photo-submissions";

export default function OwnPhotoSubmissions() {
  const { authenticated, accountKey } = useAuth();
  const [result, setResult] = useState<{ owner: string; page?: PhotoSubmissionsPage; error?: boolean }>({ owner: "" });
  const [busy, setBusy] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const load = useCallback((before?: number) => {
    controller.current?.abort();
    const request = new AbortController(); controller.current = request;
    setBusy(true);
    void api.get<PhotoSubmissionsPage>("/terraces/my/photos", { params: { limit: 20, before_id: before }, signal: request.signal }).then(({ data }) => {
      if (request.signal.aborted) return;
      setResult(previous => ({ owner: accountKey, page: { ...data, photos: before && previous.owner === accountKey ? [...(previous.page?.photos ?? []), ...data.photos] : data.photos } }));
    }).catch(() => { if (!request.signal.aborted) setResult({ owner: accountKey, error: true }); }).finally(() => { if (!request.signal.aborted) setBusy(false); });
  }, [accountKey]);
  useEffect(() => {
    if (!authenticated) return;
    const timer = window.setTimeout(() => load(), 0);
    const refresh = () => { if (document.visibilityState === "visible") load(); };
    window.addEventListener("focus", refresh); document.addEventListener("visibilitychange", refresh);
    return () => { window.clearTimeout(timer); controller.current?.abort(); window.removeEventListener("focus", refresh); document.removeEventListener("visibilitychange", refresh); };
  }, [authenticated, load]);
  if (!authenticated) return null;
  const current = result.owner === accountKey ? result : undefined;
  return <section aria-labelledby="your-photos" className="border-t border-[var(--tt-rule)] py-5">
    <h2 id="your-photos" className="tt-display text-2xl uppercase text-[var(--brand-interactive)]">Your Photos</h2>
    {!current && <p role="status" className="mt-3 text-sm">Loading your photo submissions…</p>}
    {current?.error && <p role="alert" className="mt-3 text-sm">Couldn&apos;t load your photo submissions. Please try again.</p>}
    {current?.page && (current.page.photos.length ? <ul className="mt-3 divide-y divide-[var(--tt-rule)]">{current.page.photos.map(photo => <li key={photo.photo_id} className="min-w-0 py-3 text-sm">
      <p className="break-words font-bold">{photo.venue_name || "Ground not recorded"}</p>
      <p className="mt-1 break-words">{submissionStatus(photo)}</p>
      <p className="mt-1 text-xs text-[var(--tt-muted)]">Submitted {new Date(photo.submitted_at).toLocaleDateString()}</p>
    </li>)}</ul> : <p className="mt-3 text-sm">No photo submissions yet.</p>)}
    <button type="button" disabled={busy} onClick={() => load()} className="mt-2 block min-h-11 font-bold underline underline-offset-4">{busy ? "Refreshing…" : "Refresh photo status"}</button>
    {current?.page?.next_before_id && <button type="button" disabled={busy} onClick={() => load(current.page!.next_before_id!)} className="block min-h-11 font-bold underline">Show more submissions</button>}
  </section>;
}
