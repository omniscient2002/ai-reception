const IST_OFFSET_MS = (5 * 60 + 30) * 60 * 1000;

export function minutesAgo(mins: number): string {
  return new Date(Date.now() - mins * 60_000).toISOString();
}

export function hoursAgo(hours: number): string {
  return new Date(Date.now() - hours * 3_600_000).toISOString();
}

export function daysAgo(days: number): string {
  return new Date(Date.now() - days * 86_400_000).toISOString();
}

export function istIso(dayOffset: number, hour: number, minute: number): string {
  const istWall = new Date(Date.now() + IST_OFFSET_MS);
  istWall.setUTCDate(istWall.getUTCDate() + dayOffset);
  istWall.setUTCHours(hour, minute, 0, 0);
  return new Date(istWall.getTime() - IST_OFFSET_MS).toISOString();
}
