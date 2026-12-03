export type PhotoSubmission = {
  photo_id: number; venue_id: number; venue_name: string | null; submitted_at: string;
  status: "PENDING" | "APPROVED" | "REJECTED" | "REMOVED";
  upload_state: "ready" | "incomplete"; is_public: boolean;
};
export type PhotoSubmissionsPage = { photos: PhotoSubmission[]; next_before_id: number | null };
export function submissionStatus(photo: PhotoSubmission): string {
  if (photo.status === "REMOVED") return "Removed";
  if (photo.status === "REJECTED") return "Not approved";
  if (photo.status === "APPROVED") return photo.is_public ? "Approved" : "Approved · Not currently shared";
  if (photo.status === "PENDING") return photo.upload_state === "ready" ? "Pending review" : "Processing";
  return "Status unavailable";
}
