/** Personalized, time-aware greeting built from the signed-in user's own profile. */

const IST = "Asia/Kolkata";

/** Current hour in India Standard Time, independent of the browser's timezone. */
export function indiaHour(now = new Date()) {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: IST,
    hour: "2-digit",
    hourCycle: "h23",
  }).formatToParts(now);
  const hour = parts.find((p) => p.type === "hour")?.value;
  return Number.isFinite(Number(hour)) ? Number(hour) : now.getHours();
}

export function greetingPhrase(now = new Date()) {
  const hour = indiaHour(now);
  if (hour >= 21 || hour < 5) return "Good night";
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

export function greetingForUser(user, now = new Date()) {
  const name = String(user?.name || "").trim();
  const username = String(user?.username || "").trim();
  const displayName = name || username || "investor";
  return `${greetingPhrase(now)}, ${displayName}!`;
}
