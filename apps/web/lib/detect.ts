/**
 * Client-side mirror of apps/api/scrapfather/crew/detect.py
 * Used for instant UI feedback (badge swap) before the API round-trip.
 */

const KNOWN_TLDS = new Set([
  "com","org","net","edu","gov","io","ai","co","uk","de","fr","jp","cn",
  "ru","br","in","au","ca","it","es","nl","se","no","fi","pl","ch","be",
  "at","nz","sg","hk","info","biz","tech","dev","app","wiki",
]);

export function isUrl(text: string): boolean {
  const t = text.trim();
  if (t.includes(" ")) return false;
  if (/^https?:\/\//i.test(t)) return true;
  try {
    const withScheme = t.includes("://") ? t : `https://${t}`;
    const url = new URL(withScheme);
    const parts = url.hostname.split(".");
    const tld = parts[parts.length - 1]?.toLowerCase();
    return !!tld && KNOWN_TLDS.has(tld) && parts.length >= 2;
  } catch {
    return false;
  }
}

export type InputType = "url" | "query";

export function detectInputType(text: string): InputType {
  return isUrl(text.trim()) ? "url" : "query";
}
