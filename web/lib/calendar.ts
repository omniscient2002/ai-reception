const IST = "Asia/Kolkata";

function istParts(date: Date): { year: number; month: number; day: number } {
  const parts = new Intl.DateTimeFormat("en-IN", {
    timeZone: IST,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);
  const map: Record<string, string> = {};
  for (const p of parts) map[p.type] = p.value;
  return { year: Number(map.year), month: Number(map.month), day: Number(map.day) };
}

function utcDate(year: number, month: number, day: number): Date {
  return new Date(Date.UTC(year, month - 1, day));
}

function dateKey(d: Date): string {
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}-${String(d.getUTCDate()).padStart(2, "0")}`;
}

export interface Day {
  key: string;
  weekday: string;
  dayNum: number;
  month: number;
  isToday: boolean;
}

export function getWeek(offsetWeeks = 0): Day[] {
  const { year, month, day } = istParts(new Date());
  const today = utcDate(year, month, day);
  const todayKey = dateKey(today);
  const dow = today.getUTCDay();
  const mondayOffset = (dow + 6) % 7;
  const monday = new Date(
    today.getTime() - mondayOffset * 86_400_000 + offsetWeeks * 7 * 86_400_000,
  );
  const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  return weekdays.map((wd, i) => {
    const d = new Date(monday.getTime() + i * 86_400_000);
    const key = dateKey(d);
    return {
      key,
      weekday: wd,
      dayNum: d.getUTCDate(),
      month: d.getUTCMonth(),
      isToday: key === todayKey,
    };
  });
}

export function getMonth(offsetMonths = 0): { days: (Day | null)[]; title: string } {
  const { year, month, day } = istParts(new Date());
  const first = new Date(Date.UTC(year, month - 1 + offsetMonths, 1));
  const yearM = first.getUTCFullYear();
  const monthM = first.getUTCMonth();
  const startDow = first.getUTCDay();
  const startOffset = (startDow + 6) % 7;
  const daysInMonth = new Date(Date.UTC(yearM, monthM + 1, 0)).getUTCDate();

  const cells: (Day | null)[] = [];
  for (let i = 0; i < startOffset; i++) cells.push(null);
  for (let d = 1; d <= daysInMonth; d++) {
    const date = utcDate(yearM, monthM + 1, d);
    cells.push({
      key: dateKey(date),
      weekday: "",
      dayNum: d,
      month: monthM,
      isToday: dateKey(date) === `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`,
    });
  }
  while (cells.length % 7 !== 0) cells.push(null);

  const title = new Intl.DateTimeFormat("en-IN", {
    timeZone: IST,
    month: "long",
    year: "numeric",
  }).format(new Date(Date.UTC(yearM, monthM, 1)));

  return { days: cells, title };
}

export function istHourMinute(iso: string): { hour: number; minute: number } {
  const parts = new Intl.DateTimeFormat("en-IN", {
    timeZone: IST,
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).formatToParts(new Date(iso));
  const map: Record<string, string> = {};
  for (const p of parts) map[p.type] = p.value;
  return { hour: Number(map.hour), minute: Number(map.minute) };
}

export function istDateKey(iso: string): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: IST,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date(iso));
}

export function istDateLabel(date: Date): string {
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: IST,
    weekday: "long",
    day: "numeric",
    month: "long",
  }).format(date);
}
