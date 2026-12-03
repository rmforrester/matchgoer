// Public, reviewed build-time destinations only. Never populated from query strings or user content.
export type OfficialTicket = { label: string; url: string; source_label: string };
export type TicketSource = { source: "official" | "ticombo"; label: string; url: string; description: string };
export type AffiliateConfig = {
  enabled: boolean;
  campaigns: Record<string, {
    approved: boolean;
    region?: "Europe" | "Germany" | "Spain" | "UK" | "US";
    trackingOrigins: string[];
    eventOrigins: string[];
  }>;
  fixtures: Record<string, {
    campaign: string;
    eventUrl: string;
    trackingUrl: string;
    evidenceReference: string;
    validUntil: string;
  }>;
};

// Partnerize approval is pending. No guessed domains, IDs, links or regional routing.
export const ticomboConfig: AffiliateConfig = { enabled: false, campaigns: {}, fixtures: {} };

function approvedUrl(value: string, origins: string[]): boolean {
  if (!value || /[\s\x00-\x1f\x7f\\]/.test(value)) return false;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password && !url.hash
      && url.port === "" && url.pathname !== "/"
      && !/^(localhost|127\.|\[|0\.)/.test(url.hostname)
      && !url.hostname.endsWith(".local") && !url.hostname.endsWith(".internal")
      && origins.includes(url.origin);
  } catch { return false; }
}

export function ticketSources(official: OfficialTicket | null | undefined, fixtureId?: number,
  config: AffiliateConfig = ticomboConfig, now = new Date()): TicketSource[] {
  // The existing API remains the authority for official URLs, including approved HTTP exceptions.
  const sources: TicketSource[] = official ? [{ source: "official", label: official.label,
    url: official.url, description: "Official club or competition source" }] : [];
  if (!config.enabled || !Number.isSafeInteger(fixtureId) || Number(fixtureId) <= 0) return sources;
  const mapping = config.fixtures[String(fixtureId)];
  const campaign = mapping && config.campaigns[mapping.campaign];
  if (!mapping || !campaign?.approved || !mapping.evidenceReference.trim()
      || !(Date.parse(mapping.validUntil) > now.getTime())
      || !approvedUrl(mapping.eventUrl, campaign.eventOrigins)
      || !approvedUrl(mapping.trackingUrl, campaign.trackingOrigins)) return sources;
  return [...sources, { source: "ticombo", label: "Ticombo", url: mapping.trackingUrl,
    description: "Ticket marketplace · Partner link" }];
}

// Reuse ticket_click rather than recording two equivalent click events.
// Existing analytics deliberately excludes fixture IDs, URLs and free-text identifiers.
export function ticketClickParameters(source: TicketSource) {
  return { surface: "fixture", source: source.source,
    ticket_type: source.source === "ticombo" || source.label === "Buy tickets" ? "online"
      : source.label === "Ticket info" ? "information" : "unspecified" };
}
