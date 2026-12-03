import assert from "node:assert/strict";
import test from "node:test";
import { submissionStatus, type PhotoSubmission } from "./photo-submissions.ts";
const photo: PhotoSubmission = { photo_id: 1, venue_id: 1, venue_name: "Ground", submitted_at: "2026-12-01T12:00:00Z", status: "PENDING", upload_state: "ready", is_public: false };
for (const [status, ready, published, label] of [
  ["PENDING", "ready", false, "Pending review"], ["PENDING", "incomplete", false, "Processing"],
  ["APPROVED", "ready", true, "Approved"], ["APPROVED", "ready", false, "Approved · Not currently shared"],
  ["REJECTED", "ready", false, "Not approved"], ["REMOVED", "ready", false, "Removed"],
] as const) test(`${status}/${ready}/${published} describes existing lifecycle accurately`, () => {
  assert.equal(submissionStatus({ ...photo, status, upload_state: ready, is_public: published }), label);
});
