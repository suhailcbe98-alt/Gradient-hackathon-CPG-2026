const inrFmt = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });

export const inr = (v: number): string => "₹" + inrFmt.format(Math.round(v || 0));

/** Indian short form: crore and lakh. */
export function big(v: number): string {
  if (v >= 1e7) return `₹${(v / 1e7).toFixed(2)} Cr`;
  if (v >= 1e5) return `₹${(v / 1e5).toFixed(1)} L`;
  return inr(v);
}

export function daysLeft(d: number | null): string {
  if (d == null) return "–";
  return d < 0 ? `${-d}d overdue` : `${d}d left`;
}

export const when = (iso: string | null | undefined): string => (iso ? iso.replace("T", " ") : "");

export const sum = <T,>(xs: T[], f: (x: T) => number): number => xs.reduce((s, x) => s + f(x), 0);

/** "1 dispute", "3 disputes" (plural adds s unless given). */
export const plural = (n: number, one: string, many = one + "s"): string => `${n} ${n === 1 ? one : many}`;
