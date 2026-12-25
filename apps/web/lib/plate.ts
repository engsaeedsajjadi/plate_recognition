/**
 * Split a normalised plate into the segments as they stand on an Iranian plate, left to right:
 * `12 ب 345 67`. Plain bidirectional text rendering reorders digits around the Persian letter, so
 * each segment must be laid out on its own.
 */
export function plateSegments(text: string): string[] {
  // accepts the normalised form and the display form ("۱۲ ب ۳۴۵ - ۶۷")
  const civilian = /^(\p{Nd}{2}) ?(\P{Nd}+?) ?(\p{Nd}{3})[ -]*(\p{Nd}{2})$/u.exec(text);
  if (civilian) return civilian.slice(1);
  return text.match(/\p{Nd}+|[^\p{Nd} -]+/gu) ?? [];
}
